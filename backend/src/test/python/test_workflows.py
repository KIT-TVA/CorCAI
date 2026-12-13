import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from orchestrator import agents, chat
from orchestrator.storage import Store, WorkflowError
from orchestrator.workflow import Workflows


def condition(text):
    return dict(condition=text, rawCondition=text)


def formula():
    return dict(name="Increment", statement=dict(type="STATEMENT", name="root", programStatement="",
                preCondition=condition("x == 0"), postCondition=condition("x == 1"), isProven=False),
                javaVariables=[dict(name="int x", kind="LOCAL")], globalConditions=[condition("x >= 0")],
                renamings=[], isProven=False)


class AtomicWorkflowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.store = Store(self.directory.name)
        self.workflows = Workflows(self.store, self.verifier)
        self.state = self.workflows.import_formula(str(uuid4()), None, "diagram", formula())
        self.id = self.state["id"]
        self.proposal = dict(id=str(uuid4()), revision=1, formulaVersion=0, rank=1, targetNodeId="root",
                             status="PENDING", preview=formula(), explanation="Increment x",
                             changes=[dict(operation="CREATE_ASSIGNMENT", targetNodeId="root",
                                           parameters=dict(expression="x = 1;"), auxiliaryVariables=[])])
        self.state["proposals"].append(self.proposal)
        self.store.save(self.state)

    async def verifier(self, formula, project, options, on_progress):
        self.entered.set()
        await self.release.wait()
        self.fail("This test cancels the verification before completion")

    async def approve(self):
        return await self.workflows.command("approve", dict(id=self.id, proposalId=self.proposal["id"],
                                            request=dict(expectedVersion=0, proposalRevision=1)))

    async def test_failed_approval_commit_leaves_original_checkpoint_and_proposal(self):
        with patch("orchestrator.storage.os.replace", side_effect=OSError("Disk full")):
            with self.assertRaisesRegex(OSError, "Disk full"):
                await self.approve()
        self.assertEqual(self.state, self.workflows.get(self.id))
        self.assertFalse(self.workflows.running)
        self.assertEqual([self.store.path(self.id)], list(Path(self.directory.name).iterdir()))

    async def test_failed_cancel_commit_recovers_on_next_read(self):
        state = await self.approve()
        await asyncio.wait_for(self.entered.wait(), 1)
        with patch("orchestrator.storage.os.replace", side_effect=OSError("Disk full")):
            with self.assertRaisesRegex(OSError, "Disk full"):
                self.workflows.cancel(self.id, state["operation"]["id"])
        restored = self.workflows.get(self.id)
        self.assertEqual("FAILED", restored["operation"]["status"])
        self.assertEqual("OPERATION_INTERRUPTED", restored["history"][-1]["kind"])

    async def test_concurrent_approval_retry_is_idempotent(self):
        first, retry = await asyncio.gather(self.approve(), self.approve())
        self.assertEqual(first["operation"]["id"], retry["operation"]["id"])
        self.assertEqual(1, len(self.workflows.get(self.id)["changes"]))
        self.workflows.cancel(self.id, first["operation"]["id"])

    async def test_list_loads_existing_snapshot_and_ignores_temporary_files(self):
        with (Path(self.directory.name) / ".workflow-example.tmp").open("w") as file:
            file.write("{")
        snapshot = self.store.path(self.id)
        original = self.state.copy()
        del original["projectId"], original["operation"]
        snapshot.write_text(json.dumps(original))
        self.assertEqual([self.id], [w["id"] for w in self.workflows.list(None, True)])
        with self.assertRaises(WorkflowError) as caught:
            self.workflows.get(str(uuid4()))
        self.assertEqual(404, caught.exception.status)


class ChatTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.id, self.pid = str(uuid4()), str(uuid4())
        self.service = Mock()
        self.state = dict(id=self.id, formulaId="local.diagram", version=3, phase="READY", history=[],
                          proposals=[], operation=None, changes=[], verification={"obligations": []})
        self.service.get.return_value = self.service.request.return_value = self.state
        self.service.approve = AsyncMock(return_value=self.state)
        self.service.for_diagram = AsyncMock(return_value=self.state)

    async def stored(self, command):
        return (await chat.handle(self.service, f"/orchestrator {self.id} {command}", None))["text"]

    async def test_verification_reference_is_bound_to_the_open_diagram(self):
        self.state["operation"] = dict(id=self.pid, status="RUNNING", phase="VERIFYING", message="Checking")
        self.service.verify.return_value = self.state
        diagram = {"path": "local.diagram"}
        selection = {"provider": "OPENAI", "model": "selected"}
        reply = await chat.handle(self.service, "/orchestrator verify", diagram, selection)
        self.service.verify.assert_called_once_with(self.id, dict(expectedVersion=3, options=None),
                                                    repair_open=True, selection=selection)
        self.assertEqual(dict(workflowId=self.id, operationId=self.pid, version=3), reply["verification"])
        self.service.for_diagram.return_value = dict(id=str(uuid4()))
        other = await chat.handle(self.service, f"/orchestrator {self.id} status", diagram)
        self.assertNotIn("verification", other)

    async def test_only_exact_approval_is_routed(self):
        for suffix in ("", " 3", " 3 2 please"):
            self.assertIn("Approval needs", await self.stored(f"approve {self.pid}{suffix}"))
        self.service.approve.assert_not_called()
        await self.stored(f"approve {self.pid} 3 2")
        self.service.approve.assert_awaited_once_with(self.id, self.pid, dict(expectedVersion=3, proposalRevision=2))

    async def test_named_agent_and_explicit_alternatives_requests(self):
        await self.stored("alternatives root/first 3 Try a sequence")
        expected = dict(role="PROPOSER", targetNodeId="root/first", expectedVersion=3,
                        message="Try a sequence", timeoutSeconds=None)
        self.service.request.assert_called_once_with(self.id, expected)
        response = await chat.handle(self.service, "/orchestrator agent proposer root/first Try a sequence", {})
        self.service.request.assert_called_with(self.id, expected)
        self.assertIn("/orchestrator status", response["text"])
        self.assertNotIn(self.id, response["text"])

    async def test_malformed_commands_get_help_without_actions(self):
        for command in ("unknown", "verify 1 0", "status please", "strategy root -1"):
            self.assertIn("Orchestrator commands:", await self.stored(command))
        self.assertEqual([], self.service.mock_calls)

    async def test_status_renders_reviewed_parameters_and_approval_command(self):
        self.state["proposals"] = [dict(id=self.pid, revision=2, formulaVersion=3, status="PENDING", rank=1,
                                        explanation="Loop", changes=[dict(targetNodeId="root", operation="CREATE_REPETITION",
                                        parameters=dict(guard="i < n", invariant="i <= n", variant="n - i"))])]
        response = await self.stored("status")
        for text in ("Guard: i < n", "Invariant: i <= n", "Variant: n - i",
                     f"/orchestrator {self.id} approve {self.pid} 3 2", "Verification: UNVERIFIED"):
            self.assertIn(text, response)


class AgentContextTest(unittest.IsolatedAsyncioTestCase):
    async def test_role_contexts_exclude_siblings_and_unrelated_evidence(self):
        model = formula()
        root = model["statement"]
        root.update(type="COMPOSITION", intermediateCondition=condition("x == 0"), firstStatement=None,
                    secondStatement=dict(type="STATEMENT", programStatement="unrelated sibling",
                                         preCondition=condition("x == 0"), postCondition=condition("x == 1")))
        state = dict(formula=model, strategy="plan", diagnosis="diagnosis", verification={"obligations": [
            dict(nodePath="root/first", obligation="contract", status="OPEN", detail="detail", openGoals=["goal"]),
            dict(nodePath="root/second", obligation="contract", status="OPEN", detail="sibling proof", openGoals=[])]})
        roles = {"STRATEGIST": {"specification"}, "PROPOSER": {"specification", "node", "ancestors", "strategySummary"},
                 "DIAGNOSER": {"node", "evidence"}, "REPAIRER": {"node", "ancestors", "diagnosis", "javaVariables", "globalConditions", "proofResults"},
                 "EXPLAINER": {"node", "ancestors", "evidence"}}
        for role, fields in roles.items():
            with self.subTest(role=role):
                context = agents.context(state, role, "root/first", "Please help")
                self.assertEqual(fields | {"agentType", "userRequest"}, context.keys())
                self.assertNotIn("sibling", json.dumps(context))
                if "node" in context:
                    self.assertEqual("UNREFINED", context["node"]["rule"])
                if "evidence" in context:
                    self.assertEqual(["root/first:contract"], [e["obligationId"] for e in context["evidence"]])
        context = agents.context(state, "STRATEGIST", "root", "Plan")
        model["javaVariables"].clear()
        model["globalConditions"].clear()
        self.assertEqual("int x", context["specification"]["variables"][0]["declaration"])
        self.assertEqual(["x >= 0"], context["specification"]["globalConditions"])
