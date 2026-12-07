"""Build the limited JSON context of each role from a detached workflow snapshot."""

from .formula import evidence, walk
from .storage import WorkflowError
from .tree import slots


OBLIGATIONS = {
    "statement-contract": "STATEMENT_CORRECTNESS", "guard-coverage": "PRE_IMPLIES_GUARDS",
    "invariant-entry": "PRE_IMPLIES_INVARIANT", "invariant-exit": "INVARIANT_AND_NOT_GUARD_IMPLIES_POST",
    "variant-decrease": "VARIANT_TERMINATION", "skip-contract": "PRE_IMPLIES_POST",
}


def proof_results(state, node):
    results = []
    for item in state["verification"]["obligations"]:
        if item["nodePath"] != node or item["status"] not in ("OPEN", "TIMEOUT", "TOOL_ERROR"):
            continue
        goals = item["openGoals"]
        results.append(dict(obligation=OBLIGATIONS.get(item["obligation"]),
                            status="FAILED" if item["status"] == "OPEN" else "ERROR",
                            openGoals=[goal[:600] for goal in goals[:3]], totalOpenGoals=len(goals),
                            errorMessage=item["obligation"] + ": " + item["detail"].split("\n")[0][:400]))
    return results[:10]


def specification(formula):
    root = formula["statement"]
    return dict(preCondition=root["preCondition"]["rawCondition"], postCondition=root["postCondition"]["rawCondition"],
                globalConditions=[c["condition"] for c in formula.get("globalConditions", [])],
                variables=[dict(declaration=v["name"], kind=v["kind"]) for v in formula.get("javaVariables", [])])


def node_context(description, statement):
    parameters = dict.fromkeys(("expression", "intermediateCondition", "guards", "guard", "invariant", "variant", "branchIndex"))
    rule = description.get("type") or "UNREFINED"
    if rule == "STATEMENT":
        parameters["expression"] = statement.get("programStatement")
    elif rule == "COMPOSITION":
        parameters["intermediateCondition"] = statement["intermediateCondition"]["condition"]
    elif rule == "SELECTION":
        parameters["guards"] = [guard["condition"] for guard in statement["guards"]]
    elif rule == "REPETITION":
        for key in ("guard", "invariant", "variant"):
            parameters[key] = statement[key]["condition"]
    return dict(nodeId=description["nodeId"], name=description["name"], rule=rule, parameters=parameters,
                preCondition=description["preCondition"], postCondition=description["postCondition"])


def context(state, role, node, message):
    formula = state["formula"]
    context = dict(agentType=role, userRequest=message)
    if role in ("STRATEGIST", "PROPOSER"):
        context["specification"] = specification(formula)
    if role == "STRATEGIST":
        return context

    lineage = [desc for path, (desc, _, _) in slots(formula).items()
               if path == node or node.startswith(path + "/")]
    statements = dict(walk(formula["statement"]))
    projected = [node_context(d, statements[d["nodeId"]]) for d in lineage]
    context["node"] = projected.pop()
    if role != "DIAGNOSER":
        context["ancestors"] = projected
    if role in ("DIAGNOSER", "EXPLAINER"):
        context["evidence"] = evidence(state, node)
    elif role == "PROPOSER":
        context["strategySummary"] = state["strategy"]
    elif role == "REPAIRER":
        context.update(diagnosis=state["diagnosis"] if state.get("diagnosisNodeId", node) == node else "",
                       javaVariables=[dict(name=v["name"], kind=v["kind"]) for v in formula.get("javaVariables", [])],
                       globalConditions=[c["condition"] for c in formula.get("globalConditions", [])],
                       proofResults=proof_results(state, node))
    return context


async def unavailable(context):
    role = context["agentType"]
    raise WorkflowError(f"No implementation is configured for {role}. Install an AgentGateway to enable this request.",
                        operation_status="AGENT_UNAVAILABLE")
