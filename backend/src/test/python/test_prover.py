import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from orchestrator import model, prover, tree
from orchestrator.formula import diagram_proof, proof_flags, walk
from test_refinements import change
from test_workflows import condition, formula


class ProverTest(unittest.IsolatedAsyncioTestCase):
    async def prove(self, source, timeout=120):
        messages = []
        result = await prover.verify(source, None, dict(timeoutSeconds=timeout, inlining=False), messages.append, {})
        return result["obligations"]

    async def test_assignment_closed_and_open_goals(self):
        source = tree.apply(formula(), [change("CREATE_ASSIGNMENT", expression="x = 1;")])
        closed, = await self.prove(source)
        self.assertEqual(("root", "statement-contract", "VERIFIED"),
                         (closed["nodePath"], closed["obligation"], closed["status"]), closed["detail"])
        self.assertFalse(closed["openGoals"])
        source["statement"]["postCondition"] = condition("x == 2")
        opened, = await self.prove(source)
        self.assertEqual("OPEN", opened["status"], opened["detail"])
        self.assertTrue(opened["openGoals"])

    async def test_open_composition_slots_and_broken_link(self):
        source = tree.apply(formula(), [change("CREATE_COMPOSITION", intermediateCondition="x == 0")])
        # Exercise the verifier independently of import validation, as with a pre-existing snapshot.
        source["statement"]["firstStatement"] = dict(type="SKIP", name="broken", isProven=True,
                                                    preCondition=condition("x == 9"), postCondition=condition("x == 0"))
        results = await self.prove(source)
        proofs = {(item["nodePath"], item["obligation"]): item for item in results}
        self.assertEqual("OPEN", proofs["root", "first-entry"]["status"])
        self.assertEqual("VERIFIED", proofs["root", "second-exit"]["status"])
        self.assertEqual("UNVERIFIED", proofs["root/second", "implementation"]["status"])

    def test_local_loop_obligations_require_an_executable_body_to_check_decrease(self):
        source = tree.apply(formula(), [change("CREATE_REPETITION", guard="x > 0", invariant="x >= 0", variant="x")])
        with tempfile.TemporaryDirectory() as directory:
            def obligations(formula):
                native = model.as_model(formula)
                context = (model.java(model.CBC + "proof.ProofContext").builder().cbCFormula(native)
                           .proofFolder(model.java("java.nio.file.Path").of(directory))
                           .includeFiles(model.jlist()).javaSrcFiles(model.jlist()).existingProofFiles(model.jlist()).build())
                generator = model.java(model.CBC + "proof.KeYProofGenerator")(context)
                return {name: (proof, gate) for name, proof, gate, _ in
                        prover.local_proofs(formula["statement"], native.getStatement(), generator)}

            local = obligations(source)
            self.assertEqual({"invariant-entry", "invariant-exit", "variant-lower-bound", "body-entry",
                              "body-exit", "variant-decrease"}, set(local))
            self.assertEqual((None, False), local["variant-decrease"])
            revised = tree.apply(source, [change("CREATE_ASSIGNMENT", "root/body", expression="x = x - 1;")])
            proof, gate = obligations(revised)["variant-decrease"]
            self.assertTrue(gate)
            self.assertIn("orchestratorPreviousVariant", str(proof))

    async def test_nested_selection_preserves_old_in_child_contracts(self):
        fixture = Path(__file__).parents[1] / "resources/fixtures/composition_with_selection.json"
        source = tree.prepare(json.loads(fixture.read_text()))
        results = await self.prove(source)
        self.assertTrue(all(r["status"] == "VERIFIED" for r in results), results)
        proof_flags(source, results)
        self.assertTrue(all(node["isProven"] for _, node in walk(source["statement"])))
        self.assertTrue(source["statement"]["secondStatement"]["preProven"])
        state = dict(formula=source, version=4, operation=dict(id="run", phase="VERIFYING", status="RUNNING"),
                     verification=dict(obligations=results))
        self.assertEqual([], diagram_proof(state)["nodeStates"])
        state["operation"].update(phase="READY", status="COMPLETED")
        self.assertEqual(["verified"] * 5, diagram_proof(state)["nodeStates"])

        # A partial result cannot certify a parent whose branch has no proof.
        proof_flags(source, [r for r in results if r["nodePath"] != "root/second/branches/0"])
        self.assertFalse(source["isProven"])
        self.assertFalse(source["statement"]["secondStatement"]["isProven"])

    async def test_nested_loop_that_changes_outer_variant_cannot_be_ignored(self):
        source = formula()
        source["statement"].update(preCondition=condition("x >= 0"), postCondition=condition("x == 0"))
        source["javaVariables"].append(dict(name="int y", kind="LOCAL"))
        source = tree.apply(source, [
            change("CREATE_REPETITION", guard="x > 0", invariant="x >= 0", variant="x"),
            change("CREATE_COMPOSITION", "root/body", intermediateCondition="x > 0"),
            change("CREATE_COMPOSITION", "root/body/first", intermediateCondition="x > 0 && y == 1"),
            change("CREATE_ASSIGNMENT", "root/body/first/first", expression="y = 1;"),
            change("CREATE_REPETITION", "root/body/first/second", guard="y > 0",
                   invariant="x > 0 && y >= 0", variant="y"),
            change("CREATE_ASSIGNMENT", "root/body/first/second/body", expression="y = y - 1;"),
            change("CREATE_ASSIGNMENT", "root/body/second", expression="x = x - 1;"),
        ])
        results = await self.prove(source)
        self.assertEqual({p for p, _ in walk(source["statement"])}, {r["nodePath"] for r in results})
        self.assertTrue(all(r["status"] == "VERIFIED" for r in results), results)
        proof_flags(source, results)
        self.assertTrue(source["statement"]["variantProven"])

        source["statement"]["loopStatement"]["firstStatement"]["secondStatement"]["loopStatement"][
            "programStatement"] = "x = x + 1; y = y - 1;"
        results = await self.prove(source)
        decrease = next(r for r in results if r["nodePath"] == "root" and r["obligation"] == "variant-decrease")
        self.assertEqual("OPEN", decrease["status"], decrease)
        proof_flags(source, results)
        self.assertFalse(source["statement"]["variantProven"])
        self.assertFalse(source["isProven"])

    async def test_unsupported_inputs_report_tool_errors(self):
        source = formula()
        source["renamings"] = [dict(type="int", function="x", newName="y")]
        result, = await self.prove(source)
        self.assertEqual("TOOL_ERROR", result["status"])
        self.assertIn("renamings", result["detail"])

    async def test_worker_is_reaped_on_cancellation_and_deadline(self):
        spawn = asyncio.create_subprocess_exec
        for action in ("cancel", "timeout"):
            created = asyncio.get_running_loop().create_future()

            async def capture(*args, **kwargs):
                worker = await spawn(*args, **kwargs)
                created.set_result(worker)
                return worker

            with self.subTest(action=action), patch.object(asyncio, "create_subprocess_exec", side_effect=capture):
                task = asyncio.create_task(self.prove(formula(), 0.01 if action == "timeout" else 120))
                worker = await created
                if action == "cancel":
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    result, = await task
                    self.assertEqual("TIMEOUT", result["status"])
                self.assertIsNotNone(worker.returncode)
