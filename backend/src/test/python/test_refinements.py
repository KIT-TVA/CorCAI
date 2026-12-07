import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from orchestrator import tree, validation
from orchestrator.storage import Store, WorkflowError
from orchestrator.workflow import Workflows
from test_workflows import condition, formula


def change(operation, node="root", **parameters):
    return dict(targetNodeId=node, operation=operation, parameters=parameters, auxiliaryVariables=[])


def candidate(rank, operation):
    return dict(rank=rank, changes=[operation], explanation="Establish the contract",
                preliminaryChecks=[], invariantHeuristics=[])


class TreeTest(unittest.TestCase):
    def test_composition_repair_updates_descendants_and_preserves_source(self):
        source = formula()
        source["isProven"] = source["statement"]["isProven"] = True
        source["statement"]["preCondition"] = condition("x   == 0")
        revised = tree.apply(source, [
            change("CREATE_COMPOSITION", intermediateCondition="x == 0"),
            change("CREATE_SKIP", "root/first"),
            change("CREATE_ASSIGNMENT", "root/second", expression="x = 1;"),
            change("REPAIR_INTERMEDIATE_CONDITION", intermediateCondition="x >= 0"),
        ])
        slots = tree.slots(revised)
        self.assertEqual(["root", "root/first", "root/second"], list(slots))
        self.assertEqual("x >= 0", slots["root/first"][0]["postCondition"])
        self.assertEqual("x >= 0", slots["root/second"][0]["preCondition"])
        self.assertEqual(source["statement"]["preCondition"]["rawCondition"], slots["root"][0]["preCondition"])
        self.assertTrue(source["isProven"])
        self.assertFalse(any(slot[0]["proven"] for slot in slots.values()))
        self.assertEqual("", source["statement"]["programStatement"])
        self.assertEqual(source["globalConditions"], revised["globalConditions"])

    def test_selection_and_loop_guards_propagate_to_open_slots(self):
        revised = tree.apply(formula(), [
            change("CREATE_SELECTION", guards=["x == 0", "x != 0"]),
            change("REPAIR_BRANCH_GUARD", guard="x > 0", branchIndex=1),
            change("CREATE_REPETITION", "root/branches/0", guard="x > 0", invariant="x >= 0", variant="x"),
            change("REPAIR_LOOP_GUARD", "root/branches/0", guard="x > 1"),
            change("REPAIR_INVARIANT", "root/branches/0", invariant="x >= 1"),
            change("REPAIR_VARIANT", "root/branches/0", variant="x - 1"),
        ])
        loop = revised["statement"]["commands"][0]
        self.assertEqual("x - 1", loop["variant"]["condition"])
        slots = tree.slots(revised)
        self.assertEqual("(x == 0) & (x > 0)", slots["root/branches/1"][0]["preCondition"])
        self.assertEqual("(x >= 1) & (x > 1)", slots["root/branches/0/body"][0]["preCondition"])
        self.assertFalse(slots["root/branches/0/body"][0]["refined"])
        loop["preProven"] = loop["postProven"] = loop["variantProven"] = True
        self.assertFalse(any(tree.prepare(revised)["statement"]["commands"][0][k]
                             for k in ("preProven", "postProven", "variantProven")))

    def test_rejects_conflicting_import_and_malformed_changes_atomically(self):
        source = tree.apply(formula(), [change("CREATE_COMPOSITION", intermediateCondition="x == 0"),
                                        change("CREATE_SKIP", "root/first")])
        source["statement"]["firstStatement"]["postCondition"] = condition("x == 42")
        with self.assertRaises(WorkflowError):
            tree.prepare(source)
        source = formula()
        original = deepcopy(source)
        for invalid in (change("CREATE_ASSIGNMENT", expression="missing = 1;"),
                        change("CREATE_SKIP", guard="true"), change("REPAIR_VARIANT", variant="x"),
                        dict(change("CREATE_SKIP"), auxiliaryVariables=[dict(kind="LOCAL", name="int x")]),
                        dict(change("CREATE_SKIP"), auxiliaryVariables={})):
            with self.subTest(invalid=invalid), self.assertRaises(WorkflowError):
                tree.apply(source, [invalid])
            self.assertEqual(original, source)

    def test_bubblesort_loop_accepts_editor_conjunction(self):
        source = formula()
        source["javaVariables"] = [dict(kind="LOCAL", name=v) for v in ("int[] A", "int i")]
        source["globalConditions"] = []
        source["statement"].update(preCondition=condition("true"), postCondition=condition("true"))
        source = tree.apply(source, [
            change("CREATE_COMPOSITION", intermediateCondition="i == 0"),
            change("CREATE_REPETITION", "root/second", guard="i < A.length", invariant="partSort(A,i)",
                   variant="A.length - i"),
            change("CREATE_SKIP", "root/second/body"),
        ])
        body = source["statement"]["secondStatement"]["loopStatement"]
        body["preCondition"] = condition("partSort(A,i) && i < A.length")
        tree.prepare(source)
        body["preCondition"] = condition("partSort(A,i) || i < A.length")
        with self.assertRaisesRegex(WorkflowError, "root/second/body"):
            tree.prepare(source)

    def test_auxiliary_declarations_are_detached(self):
        operation = change("CREATE_ASSIGNMENT", expression="y = x;")
        operation["auxiliaryVariables"] = [dict(name="int y", kind="LOCAL")]
        revised = tree.apply(formula(), [operation])
        operation["auxiliaryVariables"][0]["name"] = "int other"
        self.assertEqual("int y", revised["javaVariables"][-1]["name"])


class ValidatorTest(unittest.TestCase):
    context = {"agentType": "PROPOSER", "node": {"nodeId": "root"}}

    def setUp(self):
        self.output = dict(agentType="PROPOSER", candidates=[
            candidate(1, change("CREATE_ASSIGNMENT", expression="x = 1;")),
            candidate(2, change("CREATE_ASSIGNMENT", expression="x = x + 1;"))])

    def test_accepts_distinct_alternatives_and_rejects_formatting_only_difference(self):
        self.assertEqual(self.output, validation.parse(self.context, json.dumps(self.output)))
        self.output["candidates"][1]["changes"][0]["parameters"]["expression"] = "x=1 ;"
        with self.assertRaisesRegex(WorkflowError, "distinct"):
            validation.validate(self.context, self.output)

    def test_role_schema_rejects_invalid_raw_and_nested_data(self):
        for raw in ("{}", json.dumps(self.output) + " trailing", "```json\n{}\n```",
                    json.dumps(dict(self.output, approved=True))):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                validation.parse(self.context, raw)
        for key, value in (("operation", "REPAIR_EXPRESSION"), ("targetNodeId", "root/first"),
                           ("parameters", {"expression": "x = 1;", "bogus": None})):
            out = deepcopy(self.output)
            out["candidates"][0]["changes"][0][key] = value
            with self.subTest(key=key), self.assertRaises(WorkflowError):
                validation.validate(self.context, out)
        self.output["candidates"][1]["rank"] = 3
        with self.assertRaisesRegex(WorkflowError, "rank"):
            validation.validate(self.context, self.output)

    def test_loop_and_selection_require_preliminary_checks(self):
        for rule, params, subjects in (
                ("CREATE_SELECTION", dict(guards=["x >= 0"]), ["GUARD_COVERAGE"]),
                ("CREATE_REPETITION", dict(guard="x > 0", invariant="x >= 0", variant="x"),
                 ["VARIANT_LOWER_BOUND", "VARIANT_DECREASE"])):
            entry = candidate(1, change(rule, **params))
            out = dict(agentType="PROPOSER", candidates=[entry])
            with self.assertRaises(WorkflowError):
                validation.validate(self.context, out)
            out["fewerCandidatesReason"] = "Only one candidate fits"
            with self.assertRaises(WorkflowError):
                validation.validate(self.context, out)
            entry["preliminaryChecks"] = [dict(subject=s, status="UNRESOLVED", explanation="Awaiting proof") for s in subjects]
            entry["invariantHeuristics"] = ["Preserve the lower bound"]
            validation.validate(self.context, out)

    def test_explainer_can_only_claim_verified_evidence(self):
        context = dict(agentType="EXPLAINER", evidence=[dict(obligationId="root:contract", status="OPEN")])
        output = dict(agentType="EXPLAINER", proposedReasoning="Inspect the guard",
                      provenFindings=[dict(obligationId="root:contract", explanation="It closed")], unresolvedFindings=[])
        with self.assertRaises(WorkflowError):
            validation.validate(context, output)
        context["evidence"][0]["status"] = "VERIFIED"
        validation.validate(context, output)


class DiagramBindingTest(unittest.IsolatedAsyncioTestCase):
    async def test_reopens_existing_java_snapshot_after_restart(self):
        source = json.loads((Path(__file__).parents[1] / "resources/fixtures/simple_assignment.json").read_text())
        # Identity recorded by the former Java implementation for this fixture, scope and path.
        expected = "5dabcd62-29a1-342b-83a0-249ccf31d8b8"
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            workflows = Workflows(store, None)
            workflows.import_formula(expected, "demo", "a", tree.prepare(source))
            diagram = dict(projectId="demo", path="a", formula=source)
            reopened = await Workflows(store, None).for_diagram(diagram, False)
            self.assertEqual(expected, reopened["id"])
            source["statement"].update(isProven=True, x=50, y=75)
            self.assertEqual(expected, (await workflows.for_diagram(diagram, True))["id"])
            source["statement"]["programStatement"] = "i = 2;"
            self.assertIsNone(await workflows.for_diagram(diagram, False))
