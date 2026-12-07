"""Adapt the editor's KeY-checked repair suggestions to independent workflow proposals."""

import asyncio
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .agents import unavailable
from .storage import WorkflowError

FIELDS = {
    "PROGRAM_STATEMENT": ("REPAIR_EXPRESSION", "expression"),
    "INTERMEDIATE_CONDITION": ("REPAIR_INTERMEDIATE_CONDITION", "intermediateCondition"),
    "GUARD": ("REPAIR_BRANCH_GUARD", "guard"),
    "LOOP_GUARD": ("REPAIR_LOOP_GUARD", "guard"),
    "INVARIANT": ("REPAIR_INVARIANT", "invariant"),
    "VARIANT": ("REPAIR_VARIANT", "variant"),
}

def post_repair(port, payload, timeout):
    request = Request(f"http://127.0.0.1:{port}/agents/repair", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        raise WorkflowError(f"Repair service returned HTTP {error.code}. Check the selected model and backend logs.",
                            operation_status="AGENT_UNAVAILABLE" if error.code >= 500 else "FAILED") from error
    except URLError as error:
        raise WorkflowError("Cannot reach the editor repair service.", operation_status="AGENT_UNAVAILABLE") from error


async def gateway(context, *, port, provider, model, timeout):
    role = context["agentType"]
    if role == "DIAGNOSER":
        findings = [dict(category="UNKNOWN", explanation=f"{e['obligationId']}: {e['status']}")
                    for e in context["evidence"] if e["status"] in ("OPEN", "TIMEOUT", "TOOL_ERROR")]
        return dict(agentType=role, explanation="KeY reported unsuccessful proof obligations.", findings=findings)
    if role != "REPAIRER":
        return await unavailable(context)

    node = context["node"]
    if node["rule"] not in ("STATEMENT", "COMPOSITION", "SELECTION", "REPETITION"):
        raise WorkflowError("The selected step has no repairable field.")
    params = node["parameters"]
    payload = dict(statementName=node["name"], statementType=node["rule"], preCondition=node["preCondition"],
                   postCondition=node["postCondition"], programStatement=params["expression"], guards=params["guards"],
                   loopGuard=params["guard"], invariant=params["invariant"], variant=params["variant"],
                   intermediateCondition=params["intermediateCondition"], javaVariables=context["javaVariables"],
                   globalConditions=context["globalConditions"], proofResults=context["proofResults"],
                   guidance=(context["userRequest"] + "\n" + context["diagnosis"])[:2000],
                   provider=provider, model=model)
    payload.update(context.get("modelSelection", {}))
    response = await asyncio.to_thread(post_repair, port, payload, timeout)
    candidates = []
    for rank, proposal in enumerate(response["proposals"], 1):
        field = proposal["field"]
        operation, key = FIELDS[field]
        parameters = {key: proposal["newValue"]}
        if field == "GUARD":
            parameters["branchIndex"] = proposal["index"]
        change = dict(targetNodeId=node["nodeId"], operation=operation, parameters=parameters)
        explanation = proposal["reason"]
        check = proposal.get("keyPreCheck")
        if check:
            explanation += f" KeY pre-check ({check['status']}): {check['note']}"
        candidates.append(dict(rank=rank, explanation=explanation, changes=[change]))
    return dict(agentType=role, candidates=candidates,
                explanation=response.get("message") or "Review the ranked repair proposals.")
