"""Strict role-specific validation of JSON produced by workflow agents."""

import json

from . import model, tree
from .storage import require


def fields(obj, allowed, optional=()):
    allowed = set(allowed.split())
    require(isinstance(obj, dict) and set(obj) <= allowed and allowed - set(optional) <= set(obj),
            "Agent response does not match its output schema")


def text(value):
    require(tree.nonblank(value), "A nonempty explanation or value is required")


def items(value):
    require(isinstance(value, list) and None not in value, "A list is required")
    return value


def changes_signature(changes, target, repair):
    require(items(changes), "A candidate must contain a concrete proposed change")
    signature = []
    for change in changes:
        fields(change, "targetNodeId operation parameters auxiliaryVariables", ("auxiliaryVariables",))
        require(change["targetNodeId"] == target, "Agent changes must target the requested node")
        op, params = tree.parameters(change)
        require(op.startswith("REPAIR_" if repair else "CREATE_"), "Operation is not allowed for this agent role")
        normalized = {}
        for key in sorted(tree.PARAMETERS[op]):
            value = params[key]
            if key == "expression":
                normalized[key] = model.program(value)
            elif key == "guards":
                normalized[key] = [model.condition(g)["condition"] for g in value]
            elif key == "branchIndex":
                normalized[key] = value
            else:
                normalized[key] = model.condition(value)["condition"]
        variables = []
        for var in tree.optional_array(change, "auxiliaryVariables"):
            fields(var, "name kind")
            text(var["name"])
            variables.append((" ".join(var["name"].split()), var["kind"]))
        require(not repair or not variables, "Repairs must not add variable declarations")
        signature.append((op, normalized, variables))
    return json.dumps(signature, sort_keys=True)


def refinement(input, output):
    fields(output, "agentType candidates fewerCandidatesReason", ("fewerCandidatesReason",))
    candidates = items(output["candidates"])
    if len(candidates) < 2:
        text(output.get("fewerCandidatesReason"))
    seen = set()
    for rank, candidate in enumerate(candidates, 1):
        fields(candidate, "rank explanation changes preliminaryChecks invariantHeuristics")
        require(type(candidate["rank"]) is int and candidate["rank"] == rank, "Candidates must have consecutive ranks starting at one")
        text(candidate["explanation"])
        signature = changes_signature(candidate["changes"], input["node"]["nodeId"], False)
        require(signature not in seen, "Refinement candidates must be distinct")
        seen.add(signature)
        subjects = set()
        for check in items(candidate["preliminaryChecks"]):
            fields(check, "subject status explanation")
            require(check["subject"] in ("GUARD_COVERAGE", "VARIANT_LOWER_BOUND", "VARIANT_DECREASE", "OTHER")
                    and check["status"] in ("PASSED", "POSSIBLE_VIOLATION", "UNRESOLVED"), "Invalid preliminary check")
            text(check["explanation"])
            subjects.add(check["subject"])
        for heuristic in items(candidate["invariantHeuristics"]):
            text(heuristic)
        ops = {c["operation"] for c in candidate["changes"]}
        if "CREATE_SELECTION" in ops:
            require("GUARD_COVERAGE" in subjects, "Selection candidates require a guard coverage assessment")
        if "CREATE_REPETITION" in ops:
            require({"VARIANT_LOWER_BOUND", "VARIANT_DECREASE"} <= subjects and candidate["invariantHeuristics"],
                    "Loop candidates require variant assessments and invariant heuristics")


def validate(input, output):
    role = input["agentType"]
    require(isinstance(output, dict) and output.get("agentType") == role, "Agent response has the wrong role")
    if role == "PROPOSER":
        refinement(input, output)
    elif role == "STRATEGIST":
        fields(output, "agentType algorithm explanation outline requiredVariables")
        text(output["algorithm"])
        text(output["explanation"])
        require(items(output["outline"]), "Refinement outline must not be empty")
        for step in output["outline"]:
            fields(step, "location rule explanation")
            text(step["location"])
            text(step["explanation"])
            require(isinstance(step["rule"], str) and step["rule"] in tree.KINDS and step["rule"].startswith("CREATE_"), "Invalid planned refinement rule")
        for var in items(output["requiredVariables"]):
            fields(var, "declaration kind")
            text(var["declaration"])
            require(var["kind"] in ("LOCAL", "RETURN", "GLOBAL"), "Invalid variable kind")
    elif role == "DIAGNOSER":
        fields(output, "agentType explanation findings")
        text(output["explanation"])
        require(items(output["findings"]), "A diagnosis must identify a finding or uncertainty")
        for finding in output["findings"]:
            fields(finding, "category explanation")
            require(finding["category"] in ("EXPRESSION", "CONDITION", "PROVER_LIMITATION", "UNKNOWN"), "Invalid diagnosis category")
            text(finding["explanation"])
    elif role == "REPAIRER":
        text(output["explanation"])
        if "candidates" in output:
            fields(output, "agentType candidates explanation")
            candidates = items(output["candidates"])
            require(len(candidates) <= 3, "At most three repairs may be proposed")
            for rank, candidate in enumerate(candidates, 1):
                fields(candidate, "rank changes explanation")
                text(candidate["explanation"])
                require(candidate["rank"] == rank and len(candidate["changes"]) == 1, "Invalid repair candidate")
                changes_signature(candidate["changes"], input["node"]["nodeId"], True)
        else:
            fields(output, "agentType changes explanation")
            changes_signature(output["changes"], input["node"]["nodeId"], True)
    elif role == "EXPLAINER":
        fields(output, "agentType proposedReasoning provenFindings unresolvedFindings")
        text(output["proposedReasoning"])
        proven = {e["obligationId"] for e in input["evidence"] if e["status"] == "VERIFIED"}
        for finding in items(output["provenFindings"]):
            fields(finding, "obligationId explanation")
            text(finding["explanation"])
            require(isinstance(finding["obligationId"], str) and finding["obligationId"] in proven, "An explanation may cite only obligations proven by KeY")
        for finding in items(output["unresolvedFindings"]):
            text(finding)
    else:
        raise ValueError("Unknown agent role")


def parse(input, response):
    output = json.loads(response)
    validate(input, output)
    return output
