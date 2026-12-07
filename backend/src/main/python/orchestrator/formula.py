"""Tree paths and proof evidence in a persisted workflow."""

from .storage import require


def children(statement, path):
    if not statement:
        return
    match statement["type"]:
        case "COMPOSITION":
            yield path + "/first", statement.get("firstStatement")
            yield path + "/second", statement.get("secondStatement")
        case "SELECTION":
            for index, branch in enumerate(statement["commands"]):
                yield f"{path}/branches/{index}", branch
        case "REPETITION":
            yield path + "/body", statement.get("loopStatement")


def walk(statement, path="root"):
    yield path, statement
    for child_path, child in children(statement, path):
        yield from walk(child, child_path)


def in_subtree(path, root):
    return path == root or path.startswith(root + "/")


def unverified(formula):
    return {"obligations": [
        dict(nodePath=path, obligation="verification-pending", status="UNVERIFIED", requiredForRefinement=True,
             detail="No KeY proof is available for the current formula revision", openGoals=[])
        for path, _ in walk(formula["statement"])
    ]}


def proof_flags(formula, obligations):
    local = {}
    for item in obligations:
        local.setdefault(item["nodePath"], {})[item["obligation"]] = item["status"]
    complete = {}
    for path, statement in reversed(list(walk(formula["statement"]))):
        checks = local.get(path, {})
        proven = bool(statement and checks) and all(status == "VERIFIED" for status in checks.values())
        complete[path] = proven and all(complete[child_path] for child_path, _ in children(statement, path))
        if statement is not None:
            statement["isProven"] = complete[path]
            if statement["type"] == "SELECTION":
                statement["preProven"] = checks.get("guard-coverage") == "VERIFIED"
            elif statement["type"] == "REPETITION":
                statement["preProven"] = checks.get("invariant-entry") == "VERIFIED"
                statement["postProven"] = checks.get("invariant-exit") == "VERIFIED"
                statement["variantProven"] = all(checks.get(name) == "VERIFIED"
                                                 for name in ("variant-lower-bound", "variant-decrease"))
    formula["isProven"] = complete["root"]


def diagram_proof(state):
    """Small polling response for the editor. Node order matches the diagram's preorder traversal."""
    operation = state["operation"] or {}
    pending = operation.get("status") == "RUNNING" and operation.get("phase") == "VERIFYING"
    result = dict(version=state["version"], operationId=operation.get("id"), pending=pending, nodeStates=[])
    obligations = state["verification"]["obligations"]
    if pending or not any(o["obligation"] != "verification-pending" for o in obligations):
        return result
    failed = {o["nodePath"] for o in obligations if o["status"] == "OPEN"}
    for path, node in walk(state["formula"]["statement"]):
        if node is not None:
            status = "verified" if node["isProven"] else "unverified"
            if any(in_subtree(child, path) for child in failed):
                status = "failed"
            result["nodeStates"].append(status)
    return result


def check_ancestors(state, node):
    paths = dict(walk(state["formula"]["statement"]))
    require(node in paths, f"Unknown node: {node}")
    for path in paths:
        if node.startswith(path + "/"):
            local = [o for o in state["verification"]["obligations"]
                     if o["nodePath"] == path and o["requiredForRefinement"]]
            require(local and all(o["status"] == "VERIFIED" for o in local),
                    f"KeY must prove the local obligations of {path} before refinement continues", 409)


def evidence(state, node):
    return [dict(obligationId=o["nodePath"] + ":" + o["obligation"], status=o["status"],
                 detail=o["detail"] + "\n" + "\n".join(o["openGoals"]))
            for o in state["verification"]["obligations"] if in_subtree(o["nodePath"], node)]
