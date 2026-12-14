"""Dispatch the public editor workflow API and validate its request envelopes."""

import json
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from . import tree
from .formula import diagram_proof
from .repair_plan import targets
from .storage import WorkflowError, require

BASE = "/editor/orchestrator/workflows"


def uid(value):
    try:
        return str(UUID(value))
    except ValueError as error:
        raise WorkflowError("Invalid UUID: " + value) from error


def integer(body, key):
    require(type(body.get(key)) is int, key + " must be an integer")
    return body[key]


async def route(service, development, method, uri, raw):
    target = urlsplit(uri)
    path = target.path.rstrip("/")
    query = parse_qs(target.query, keep_blank_values=True)
    try:
        body = json.loads(raw) if raw else {}
    except ValueError as error:
        raise WorkflowError("Invalid JSON request body") from error
    require(isinstance(body, dict), "Expected a JSON object")
    if path == "/editor/askquestion" and method == "POST":
        result = await service.command("chat", {"content": body["content"], "diagram": body.get("diagram"),
                                                "selection": {k: body[k] for k in ("provider", "model") if k in body}})
        return 200, result
    if path == "/editor/orchestrator/repair-plan" and method == "POST":
        require(isinstance(body.get("statement"), dict), "A verified statement is required")
        try:
            return 200, list(targets(body["statement"]))
        except (KeyError, AttributeError, TypeError) as error:
            raise WorkflowError("Invalid verification tree") from error
    if path == BASE:
        if method == "GET":
            return 200, await service.command("list", dict(project=query.get("projectId", [None])[0], includeUnassigned=development))
        if method == "POST":
            require(tree.nonblank(body.get("formulaId")), "A formula ID is required")
            require(body.get("projectId") is None or isinstance(body["projectId"], str), "Invalid project ID")
            return 201, await service.command("create", dict(request=body))
    require(path.startswith(BASE + "/"), "Route not found", 404)
    workflow_id, *tail = path[len(BASE)+1:].split("/")
    args = {"id": uid(workflow_id)}
    match method, tail:
        case "GET", [] | ["nodes"] | ["history"] | ["verification"]:
            state = await service.command("get", args)
            if tail == ["verification"]:
                return 200, diagram_proof(state)
            if tail == ["nodes"]:
                return 200, [slot[0] for slot in tree.slots(state["formula"]).values()]
            if tail == ["history"]:
                node = query.get("nodeId", [None])[0]
                return 200, [e for e in state["history"] if node is None or e["targetNodeId"] == node]
            return 200, state
        case "POST", ["operations", op, "cancel"]:
            return 200, await service.command("cancel", dict(args, operationId=uid(op)))
        case "POST", ["requests"]:
            integer(body, "expectedVersion")
            require(isinstance(body.get("message"), str) and isinstance(body.get("role"), str)
                    and isinstance(body.get("targetNodeId"), str), "Role, message and target node are required")
            return 202, await service.command("request", dict(args, request=body))
        case "POST", ["verify"]:
            integer(body, "expectedVersion")
            if body.get("options") is not None:
                options = body["options"]
                require(isinstance(options, dict), "Invalid verification options")
                integer(options, "timeoutSeconds")
                require(type(options.setdefault("inlining", False)) is bool, "inlining must be a boolean")
            return 202, await service.command("verify", dict(args, request=body))
        case "POST", ["proposals", proposal, "reject"]:
            return 200, await service.command("reject", dict(args, proposalId=uid(proposal), version=integer(body, "expectedVersion")))
        case "POST", ["changes", change, "undo"]:
            return 200, await service.command("undo", dict(args, changeId=uid(change), version=integer(body, "expectedVersion")))
        case ("POST", ["proposals", proposal, "approve"]) | ("PUT", ["proposals", proposal]):
            integer(body, "expectedVersion")
            integer(body, "proposalRevision")
            action, status = ("approve", 202) if method == "POST" else ("edit", 200)
            if action == "edit":
                require(tree.nonblank(body.get("explanation")) and isinstance(body.get("changes"), list),
                        "Changes and an explanation are required")
            return status, await service.command(action, dict(args, proposalId=uid(proposal), request=body))
        case _:
            raise WorkflowError("Route not found", 404)
