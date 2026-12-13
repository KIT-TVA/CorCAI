"""The workflow state machine. All persisted values use the public JSON schema."""

import asyncio
import hashlib
import time
from copy import deepcopy
from uuid import UUID, uuid4

from . import agents, chat, model, tree, validation
from .formula import check_ancestors, evidence, proof_flags, unverified, walk
from .storage import WorkflowError, encode, require


PHASE = {"STRATEGIST": "STRATEGY", "PROPOSER": "REFINEMENT", "EXPLAINER": "EXPLANATION",
         "DIAGNOSER": "DIAGNOSIS", "REPAIRER": "REPAIR"}


def now():
    return time.time_ns() // 1_000_000


def identifier():
    return str(uuid4())


def timeout(seconds):
    require(type(seconds) is int and 1 <= seconds <= 3600, "Timeout must be between 1 and 3600 seconds")
    return seconds


def record(state, node, kind, value):
    events = state["history"]
    events.append(dict(sequence=len(events) + 1, timestamp=now(), formulaVersion=state["version"],
                       targetNodeId=node, kind=kind, payload=encode(value)))


def progress(state, phase, message, status="RUNNING"):
    state["phase"] = phase
    state["operation"].update(phase=phase, status=status, message=message, updatedAt=now())


def invalidate(state):
    state["verification"] = unverified(state["formula"])
    state["diagnosis"] = state["diagnosisNodeId"] = ""
    for proposal in state["proposals"]:
        if proposal["status"] == "PENDING":
            proposal["status"] = "SUPERSEDED"


def find(items, item_id, message):
    for item in items:
        if item["id"] == item_id:
            return item
    raise WorkflowError(message, 404)


def pending(state, proposal_id, revision):
    proposal = find(state["proposals"], proposal_id, "Proposal not found")
    require(proposal["status"] == "PENDING" and proposal["formulaVersion"] == state["version"]
            and proposal["revision"] == revision, "Proposal is stale or no longer pending", 409)
    return proposal


class Workflows:
    def __init__(self, store, verifier, agent=agents.unavailable, agent_timeout=120, verification_timeout=300):
        self.store = store
        self.verifier = verifier
        self.agent = agent
        self.agent_timeout = timeout(agent_timeout)
        self.verification_timeout = timeout(verification_timeout)
        self.lock = asyncio.Lock()
        self.running = {}
        self.agent_calls = set()

    async def command(self, method, args):
        # A single writer serializes version checks with their atomic commits.
        commands = {"create": self.create, "forDiagram": self.for_diagram, "list": self.list,
                    "get": self.get, "request": self.request, "edit": self.edit, "approve": self.approve,
                    "reject": self.reject, "undo": self.undo, "verify": self.verify, "cancel": self.cancel,
                    "chat": self.chat}
        async with self.lock:
            result = commands[method](**args)
            return await result if asyncio.iscoroutine(result) else result

    async def chat(self, content, diagram, selection=None):
        return await chat.handle(self, content, diagram, selection)

    def get(self, id):
        return self.recover(self.store.load(id))

    def recover(self, state):
        id = state["id"]
        op = state["operation"]
        if op and op["status"] == "RUNNING" and id not in self.running:
            progress(state, "ERROR", "Operation interrupted by server restart; retry explicitly", "FAILED")
            record(state, op["targetNodeId"], "OPERATION_INTERRUPTED", op)
            self.store.save(state)
        return state

    def editable(self, id, version):
        state = self.get(id)
        require(state["version"] == version and id not in self.running,
                "Workflow changed or an operation is running; reload its state", 409)
        return state

    def import_formula(self, id, project, label, formula):
        state = dict(id=id, projectId=project, formulaId=label, version=0, phase="SPECIFICATION",
                     formula=formula, verification=unverified(formula), strategy="", diagnosis="",
                     diagnosisNodeId="", proposals=[], changes=[], history=[], operation=None)
        record(state, "root", "SPECIFICATION_IMPORTED", formula)
        return self.store.save(state)

    async def create(self, request):
        require(request and request.get("formula"), "A formula is required")
        require((request.get("formulaId") or "").strip(), "A formula ID is required")
        formula = tree.prepare(request["formula"])
        return self.import_formula(identifier(), request.get("projectId"), request["formulaId"], formula)

    async def for_diagram(self, diagram, create):
        require(diagram and (diagram.get("path") or "").strip() and diagram.get("formula"),
                "Open a diagram in the editor before using this command")
        project = diagram.get("projectId")
        require(project is not None or diagram.get("localWorkspace") is not None, "Missing diagram workspace")
        scope = "local:" + diagram["localWorkspace"] if project is None else "project:" + project
        formula = tree.prepare(diagram["formula"])
        id = model.diagram_id(formula, scope, diagram["path"])
        while self.store.path(id).exists():
            saved = self.get(id)
            if saved["version"] == 0 or tree.prepare(saved["formula"]) == formula:
                return saved
            digest = hashlib.md5(f"{id}/{saved['version']}".encode(), usedforsecurity=False).digest()
            id = str(UUID(bytes=digest, version=3))
        if create:
            return self.import_formula(id, project, diagram["path"], formula)
        return None

    def list(self, project, includeUnassigned):
        summaries = []
        for id in self.store.ids():
            state = self.store.load(id)
            owner = state["projectId"]
            if (owner is None and not includeUnassigned) or (owner is not None and owner != project):
                continue
            state = self.recover(state)
            root = state["formula"]["statement"]
            statuses = [o["status"] for o in state["verification"]["obligations"]]
            summaries.append(dict(id=id, name=state["formula"].get("name"), formulaId=state["formulaId"],
                                  version=state["version"], phase=state["phase"], updatedAt=state["history"][-1]["timestamp"],
                                  preCondition=root["preCondition"]["rawCondition"], postCondition=root["postCondition"]["rawCondition"],
                                  operationStatus=state["operation"] and state["operation"]["status"],
                                  proofStatuses=list(dict.fromkeys(statuses))))
        # UUID.compareTo compares its most significant long as a signed number.
        return sorted(summaries, key=lambda s: (-s["updatedAt"], UUID(s["id"]).int ^ (1 << 127) ^ (1 << 63)))

    def start(self, state, phase, node, message, work, *args):
        stamp = now()
        state["phase"] = phase
        state["operation"] = dict(id=identifier(), status="RUNNING", phase=phase, targetNodeId=node,
                                  message=message, startedAt=stamp, updatedAt=stamp)
        self.store.save(state)
        id = state["id"]
        self.running[id] = asyncio.create_task(self.run(id, work, args))
        return state

    async def run(self, id, work, args):
        try:
            await work(id, *args)
        except asyncio.CancelledError:
            # Explicit cancellation has already persisted the outcome and removed this task.
            if self.running.get(id) is asyncio.current_task():
                raise
        except Exception as error:
            async with self.lock:
                if self.running.get(id) is asyncio.current_task():
                    state = self.store.load(id)
                    status = getattr(error, "operation_status", "FAILED")
                    if isinstance(error, asyncio.TimeoutError):
                        status, error = "TIMEOUT", "Agent timed out; retry with a longer limit"
                    progress(state, "BLOCKED", str(error) or "Operation failed", status)
                    record(state, state["operation"]["targetNodeId"], "OPERATION_FAILED", state["operation"])
                    self.store.save(state)
        finally:
            if self.running.get(id) is asyncio.current_task():
                del self.running[id]

    def request(self, id, request):
        require(request is not None, "An agent role is required")
        role, node = request.get("role"), request.get("targetNodeId")
        require(role in PHASE, "An agent role is required")
        require((request.get("message") or "").strip(), "A request message is required")
        state = self.editable(id, request["expectedVersion"])
        if node not in dict(walk(state["formula"]["statement"])):
            raise WorkflowError(f"Unknown node: {node}", invalid_argument=True)
        if role == "PROPOSER":
            check_ancestors(state, node)
        elif role == "DIAGNOSER":
            require(any(o["status"] in ("OPEN", "TIMEOUT", "TOOL_ERROR") for o in evidence(state, node)),
                    "There are no unsuccessful proof attempts to diagnose")
        selection = {key: request[key] for key in ("provider", "model") if request.get(key)}
        require(not selection or set(selection) == {"provider", "model"} and all(isinstance(v, str) for v in selection.values()),
                "Provide both a model and its provider")
        limit = request.get("timeoutSeconds")
        limit = self.agent_timeout if limit is None else timeout(limit)
        record(state, node, "USER_REQUEST", request)
        return self.start(state, PHASE[role], node, "Asking " + role, self.agents, role, node, request["message"], limit, selection)

    def preview(self, state, node, changes):
        require(isinstance(changes, list) and changes, "Concrete changes are required")
        require(all(isinstance(c, dict) and c.get("targetNodeId") == node for c in changes), "Every proposed change must target the selected node")
        return tree.apply(state["formula"], changes)

    async def call_agent(self, context, limit):
        task = asyncio.ensure_future(self.agent(deepcopy(context)))
        self.agent_calls.add(task)

        def finished(call):
            self.agent_calls.discard(call)
            if not call.cancelled():
                call.exception()  # Consume late failures after a timeout or cancellation.

        task.add_done_callback(finished)
        try:
            return await asyncio.wait_for(asyncio.shield(task), limit)
        finally:
            if not task.done():
                task.cancel()

    async def agents(self, id, role, node, message, limit, selection=None):
        while True:
            async with self.lock:
                state = self.store.load(id)
                context = agents.context(state, role, node, message)
                if role == "REPAIRER" and selection:
                    context["modelSelection"] = selection
                progress(state, PHASE[role], "Asking " + role)
                record(state, node, "AGENT_INPUT", context)
                self.store.save(state)
            output = await self.call_agent(context, limit)
            async with self.lock:
                if self.running.get(id) is not asyncio.current_task():
                    return
                state = self.store.load(id)
                record(state, node, "AGENT_OUTPUT", output)
                if role == "REPAIRER" and selection:
                    context["modelSelection"] = selection
                progress(state, PHASE[role], "Validating agent response")
                self.store.save(state)
                validation.validate(context, output)
                self.accept(state, role, node, output)
                record(state, node, "RESPONSE_ACCEPTED", role)
                if role == "DIAGNOSER":
                    role = "REPAIRER"
                    self.store.save(state)
                else:
                    progress(state, state["phase"], "Agent response ready", "COMPLETED")
                    self.store.save(state)
                    return

    def accept(self, state, role, node, output):
        if role == "STRATEGIST":
            state["strategy"] = encode(output)
            state["phase"] = "REFINEMENT"
        elif role == "DIAGNOSER":
            state["diagnosis"], state["diagnosisNodeId"] = encode(output), node
            state["phase"] = "REPAIR"
        elif role == "EXPLAINER":
            state["phase"] = "EXPLANATION"
        else:
            candidates = output.get("candidates", [dict(output, rank=1)])
            for candidate in candidates:
                changes = candidate["changes"]
                preview = self.preview(state, node, changes)
                state["proposals"].append(dict(id=identifier(), revision=1, formulaVersion=state["version"],
                                               targetNodeId=node, changes=changes, explanation=candidate["explanation"],
                                               rank=candidate["rank"], status="PENDING", preview=preview))
            state["phase"] = "AWAITING_APPROVAL" if candidates else "BLOCKED"

    async def edit(self, id, proposalId, request):
        require(request is not None, "An edited proposal is required")
        state = self.editable(id, request["expectedVersion"])
        p = pending(state, proposalId, request["proposalRevision"])
        require((request.get("explanation") or "").strip(), "An explanation is required")
        preview = self.preview(state, p["targetNodeId"], request.get("changes"))
        p.update(revision=p["revision"] + 1, changes=request["changes"], explanation=request["explanation"], preview=preview)
        record(state, p["targetNodeId"], "PROPOSAL_EDITED", p)
        return self.store.save(state)

    async def approve(self, id, proposalId, request):
        require(request is not None, "An approval is required")
        version, revision = request["expectedVersion"], request["proposalRevision"]
        state = self.get(id)
        p = find(state["proposals"], proposalId, "Proposal not found")
        if (p["status"], p["formulaVersion"], p["revision"]) == ("APPLIED", version, revision):
            return state
        state = self.editable(id, version)
        p = pending(state, proposalId, revision)
        node = p["targetNodeId"]
        if any(change["operation"].startswith("CREATE_") for change in p["changes"]):
            check_ancestors(state, node)
        formula = self.preview(state, node, p["changes"])
        record(state, node, "USER_APPROVED", dict(proposalId=proposalId, approval=request))
        change_id = identifier()
        state["changes"].append(dict(id=change_id, proposalId=proposalId, targetNodeId=node, appliedVersion=version + 1,
                                     previousFormula=state["formula"], previousVerification=state["verification"], undone=False))
        state["formula"], state["version"], p["status"] = formula, version + 1, "APPLIED"
        invalidate(state)
        record(state, node, "CHANGE_APPLIED", dict(changeId=change_id, proposalId=proposalId, changes=p["changes"]))
        record(state, "root", "PROOFS_INVALIDATED", "Conservative scope: complete formula")
        return self.start(state, "VERIFYING", node, "Running KeY", self.verification, self.default_options())

    def reject(self, id, proposalId, version):
        state = self.editable(id, version)
        p = find(state["proposals"], proposalId, "Proposal not found")
        require(p["status"] == "PENDING", "Only pending proposals can be rejected")
        p["status"], state["phase"] = "REJECTED", "REFINEMENT"
        record(state, p["targetNodeId"], "USER_REJECTED", proposalId)
        return self.store.save(state)

    def default_options(self):
        return dict(timeoutSeconds=self.verification_timeout, inlining=False)

    def verify(self, id, request, *, repair_open=False, selection=None):
        require(request is not None, "Verification settings are required")
        state = self.editable(id, request["expectedVersion"])
        options = request.get("options") or self.default_options()
        timeout(options["timeoutSeconds"])
        proof_flags(state["formula"], [])
        invalidate(state)
        record(state, "root", "VERIFICATION_REQUESTED", options)
        return self.start(state, "VERIFYING", "root", "Running KeY", self.verification, options, repair_open, selection)

    async def verification(self, id, options, repair_open=False, selection=None):
        state = self.store.load(id)
        operation = asyncio.current_task()

        def notify(message):
            if self.running.get(id) is operation:
                current = self.store.load(id)
                progress(current, "VERIFYING", message)
                self.store.save(current)

        result = await self.verifier(state["formula"], state["projectId"], options, notify)
        obligations = result["obligations"]
        require(obligations, "Verifier returned no proof evidence")
        async with self.lock:
            if self.running.get(id) is not operation:
                return
            state = self.store.load(id)
            state["verification"] = result
            proof_flags(state["formula"], obligations)
            for obligation in obligations:
                record(state, obligation["nodePath"], "KEY_RESULT", obligation)
            statuses = {o["status"] for o in obligations}
            if "CANCELLED" in statuses:
                progress(state, "CANCELLED", "Verification cancelled", "CANCELLED")
            elif "TIMEOUT" in statuses:
                progress(state, "BLOCKED", "KeY timed out; retry with a longer limit", "TIMEOUT")
            elif "TOOL_ERROR" in statuses:
                progress(state, "BLOCKED", "KeY reported a tool error; inspect the proof results", "FAILED")
            elif "OPEN" in statuses and repair_open:
                progress(state, "DIAGNOSIS", "Analyzing open proof obligations")
            elif "OPEN" in statuses:
                progress(state, "BLOCKED", "Verification complete; proof obligations remain open", "COMPLETED")
            else:
                message = "Formula proven by KeY" if state["formula"]["isProven"] else "Local checks complete; unrefined steps remain"
                progress(state, "READY", message, "COMPLETED")
            self.store.save(state)
        if state["phase"] == "DIAGNOSIS":
            node = next(o["nodePath"] for o in obligations if o["status"] == "OPEN")
            await self.agents(id, "DIAGNOSER", node, "Diagnose these open proof obligations and suggest a minimal repair",
                              self.agent_timeout, selection)

    def cancel(self, id, operationId):
        state = self.get(id)
        op = state["operation"]
        require(op and op["id"] == operationId, "Operation does not match")
        task = self.running.pop(id, None)
        if task:
            task.cancel()
            progress(state, "CANCELLED", "Cancelled by user", "CANCELLED")
            record(state, op["targetNodeId"], "USER_CANCELLED", operationId)
            self.store.save(state)
        return state

    def undo(self, id, changeId, version):
        state = self.editable(id, version)
        checkpoint = find((c for c in state["changes"] if not c["undone"]), changeId, "Active change not found")
        state["formula"] = deepcopy(checkpoint["previousFormula"])
        invalidate(state)
        state["verification"] = checkpoint["previousVerification"]
        state["version"] += 1
        state["phase"] = "REFINEMENT"
        for change in state["changes"]:
            if not change["undone"] and change["appliedVersion"] >= checkpoint["appliedVersion"]:
                change["undone"] = True
                find(state["proposals"], change["proposalId"], "Proposal not found")["status"] = "UNDONE"
        record(state, checkpoint["targetNodeId"], "CHANGES_UNDONE", changeId)
        return self.store.save(state)
