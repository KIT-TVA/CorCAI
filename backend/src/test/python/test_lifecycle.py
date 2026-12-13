import asyncio
import json
import tempfile
import unittest
from copy import deepcopy

from orchestrator import api
from orchestrator.prover import obligation
from orchestrator.storage import Store, WorkflowError
from orchestrator.workflow import Workflows
from test_refinements import candidate, change
from test_workflows import formula


class LifecycleTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(directory.name)
        self.service = Workflows(self.store, self.verify, self.agent)
        _, self.initial = await self.call("POST", "", {"formulaId": "increment", "formula": formula()}, 201)
        self.path = "/" + self.initial["id"]
        self.proof_status = "VERIFIED"
        self.output = dict(agentType="PROPOSER", candidates=[
            candidate(1, change("CREATE_ASSIGNMENT", expression="x = 1;")),
            candidate(2, change("CREATE_ASSIGNMENT", expression="x = x + 1;"))])
        self.proof_count = 0

    async def call(self, method, tail, body=None, expected=200):
        status, result = await api.route(self.service, True, method, api.BASE + tail, json.dumps(body or {}))
        self.assertEqual(expected, status)
        return status, result

    async def post(self, tail, body, expected=200):
        return (await self.call("POST", self.path + tail, body, expected))[1]

    async def wait_done(self):
        task = self.service.running.get(self.initial["id"])
        if task is not None:
            await asyncio.wait_for(task, 3)
        return self.service.get(self.initial["id"])

    async def verify(self, formula, project, options, on_progress):
        self.proof_count += 1
        on_progress("Checking the contract")
        return dict(obligations=[obligation("root", "contract", self.proof_status, "KeY evidence")])

    async def agent(self, context):
        role = context["agentType"]
        if role == "PROPOSER":
            return deepcopy(self.output)
        if role == "DIAGNOSER":
            self.assertEqual("OPEN", context["evidence"][0]["status"])
            return dict(agentType=role, explanation="One obligation is open",
                        findings=[dict(category="EXPRESSION", explanation="Review the assignment")])
        if role == "REPAIRER":
            self.assertIn("Review the assignment", context["diagnosis"])
            return dict(agentType=role, changes=[change("REPAIR_EXPRESSION", expression="x = x + 1;")],
                        explanation="Increment x")
        self.fail("Unexpected role " + role)

    async def propose(self, node="root"):
        await self.post("/requests", dict(role="PROPOSER", expectedVersion=0, targetNodeId=node,
                                          message="Propose an implementation"), 202)
        return await self.wait_done()

    async def test_edit_exact_approval_and_rejection(self):
        first, second = (await self.propose())["proposals"]
        pid = "/proposals/" + first["id"]
        rejected = await self.post("/proposals/" + second["id"] + "/reject", {"expectedVersion": 0})
        self.assertEqual("REJECTED", rejected["proposals"][-1]["status"])
        edit = dict(expectedVersion=0, proposalRevision=1, changes=first["changes"], explanation="Reviewed again")
        _, edited = await self.call("PUT", self.path + pid, edit)
        self.assertEqual((2, "PENDING"), (edited["proposals"][0]["revision"], edited["proposals"][0]["status"]))
        with self.assertRaises(WorkflowError) as stale:
            await self.post(pid + "/approve", dict(expectedVersion=0, proposalRevision=1), 202)
        self.assertEqual(409, stale.exception.status)
        approval = dict(expectedVersion=0, proposalRevision=2)
        applied = await self.post(pid + "/approve", approval, 202)
        self.assertEqual("x = 1;", applied["formula"]["statement"]["programStatement"])
        completed = await self.wait_done()
        self.assertTrue(completed["formula"]["isProven"])
        again = await self.post(pid + "/approve", approval, 202)
        self.assertEqual(completed["operation"]["id"], again["operation"]["id"])
        self.assertEqual(1, self.proof_count)
        _, events = await self.call("GET", self.path + "/history?nodeId=root")
        self.assertIn("KEY_RESULT", [event["kind"] for event in events])
        self.assertEqual([], (await self.call("GET", self.path + "/history?nodeId=root%2Ffirst"))[1])

    async def test_open_goal_diagnosis_repair_and_checkpoint_undo(self):
        first, second = (await self.propose())["proposals"]
        self.proof_status = "OPEN"
        await self.post(f"/proposals/{first['id']}/approve", dict(expectedVersion=0, proposalRevision=1), 202)
        state = await self.wait_done()
        self.assertEqual("BLOCKED", state["phase"])
        await self.post("/verify", dict(expectedVersion=1), 202)
        state = await self.wait_done()
        self.assertEqual("BLOCKED", state["phase"])
        self.assertEqual(2, len(state["proposals"]))
        await self.service.chat(f"/orchestrator {state['id']} verify 1", None)
        state = await self.wait_done()
        self.assertEqual("AWAITING_APPROVAL", state["phase"])
        self.assertEqual(["APPLIED", "SUPERSEDED", "PENDING"], [p["status"] for p in state["proposals"]])
        self.assertEqual("OPEN", state["verification"]["obligations"][0]["status"])
        repair = state["proposals"][-1]
        self.proof_status = "VERIFIED"
        await self.post(f"/proposals/{repair['id']}/approve", dict(expectedVersion=1, proposalRevision=1), 202)
        state = await self.wait_done()
        self.assertTrue(state["formula"]["isProven"])
        first_change, repair_change = state["changes"]
        undone = await self.post(f"/changes/{repair_change['id']}/undo", {"expectedVersion": 2})
        self.assertEqual("OPEN", undone["verification"]["obligations"][0]["status"])
        self.assertEqual("x = 1;", undone["formula"]["statement"]["programStatement"])
        restored = await self.post(f"/changes/{first_change['id']}/undo", {"expectedVersion": 3})
        self.assertEqual(4, restored["version"])
        self.assertEqual(self.initial["formula"], restored["formula"])
        self.assertTrue(all(c["undone"] for c in restored["changes"]))

    async def test_invalid_later_candidate_rejects_entire_response(self):
        self.output["candidates"][1]["changes"][0]["parameters"]["expression"] = "y = 7;"
        state = await self.propose()
        self.assertEqual("FAILED", state["operation"]["status"])
        self.assertEqual([], state["proposals"])
        self.assertEqual(self.initial["formula"], state["formula"])

    async def test_child_gate_and_verification_retry(self):
        self.output["candidates"][0] = candidate(1, change("CREATE_COMPOSITION", intermediateCondition="x == 0"))
        first = (await self.propose())["proposals"][0]
        self.proof_status = "TIMEOUT"
        await self.post(f"/proposals/{first['id']}/approve", dict(expectedVersion=0, proposalRevision=1), 202)
        self.assertEqual("TIMEOUT", (await self.wait_done())["operation"]["status"])
        args = dict(role="PROPOSER", expectedVersion=1, targetNodeId="root/first", message="Implement step")
        with self.assertRaises(WorkflowError) as blocked:
            await self.post("/requests", args, 202)
        self.assertEqual(409, blocked.exception.status)
        self.proof_status = "VERIFIED"
        await self.post("/verify", dict(expectedVersion=1, options=dict(inlining=True, timeoutSeconds=60)), 202)
        await self.wait_done()
        self.output = dict(agentType="PROPOSER", candidates=[], fewerCandidatesReason="No candidate")
        await self.post("/requests", args, 202)
        self.assertEqual("COMPLETED", (await self.wait_done())["operation"]["status"])

    async def test_cancel_discards_late_agent_output_and_timeout_is_retryable(self):
        entered = asyncio.Event()

        async def late(context):
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return self.output

        self.service.agent = late
        args = dict(role="PROPOSER", expectedVersion=0, targetNodeId="root", message="Create proposals")
        state = await self.post("/requests", args, 202)
        await entered.wait()
        task = self.service.running[self.initial["id"]]
        await self.post("/operations/" + state["operation"]["id"] + "/cancel", {})
        await task
        cancelled = self.service.get(self.initial["id"])
        self.assertEqual("CANCELLED", cancelled["operation"]["status"])
        self.assertFalse(cancelled["proposals"])

        # This agent returns a result even after the deadline cancels its call.
        await self.post("/requests", dict(args, timeoutSeconds=1), 202)
        self.assertEqual("TIMEOUT", (await self.wait_done())["operation"]["status"])
        self.service.agent = self.agent
        self.assertEqual("AWAITING_APPROVAL", (await self.propose())["phase"])

    async def test_restart_and_project_visibility(self):
        await self.propose()
        restored = Workflows(self.store, self.verify).get(self.initial["id"])
        self.assertEqual(2, len(restored["proposals"]))
        self.assertEqual([], self.service.list("project", False))
        _, other = await self.call("POST", "", dict(formulaId="p", formula=formula(), projectId="project"), 201)
        self.assertEqual([other["id"]], [w["id"] for w in self.service.list("project", False)])
        self.assertEqual(2, len((await self.call("GET", "?projectId=project"))[1]))
        restored["operation"]["status"] = "RUNNING"
        self.store.save(restored)
        interrupted = Workflows(self.store, self.verify).get(self.initial["id"])
        self.assertEqual("FAILED", interrupted["operation"]["status"])
        self.assertEqual("OPERATION_INTERRUPTED", interrupted["history"][-1]["kind"])
