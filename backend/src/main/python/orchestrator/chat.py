"""Deterministic commands and status text for the existing editor chat."""

import json
import re
from uuid import UUID

from .storage import WorkflowError, require

HELP = """Orchestrator commands:
/orchestrator status
/orchestrator verify [timeoutSeconds]
/orchestrator agent strategist|proposer|explainer|diagnoser|repairer [root/path] [message]
/orchestrator strategy|refine|alternatives|explain|diagnose|repair [root/path] [message]
Verify runs KeY and requests AI repair suggestions if a proof remains open.
Commands use the diagram currently open in the editor. The default target is root.
"""
ACTIONS = {
    "strategy": ("STRATEGIST", "Suggest an algorithm and refinement outline for this specification"),
    "refine": ("PROPOSER", "Suggest ranked refinement candidates for this node"),
    "alternatives": ("PROPOSER", "Suggest alternative refinements for this node"),
    "explain": ("EXPLAINER", "Explain this node and distinguish proposed reasoning from KeY proofs"),
    "diagnose": ("DIAGNOSER", "Diagnose the failed proof attempts for this node"),
    "repair": ("REPAIRER", "Suggest a minimal repair based on the diagnosis"),
}
AGENTS = {role.lower(): action for action, (role, _) in ACTIONS.items() if action != "alternatives"}


def number(value, bits=64):
    if re.fullmatch(r"[+-]?\d+", value):
        parsed = int(value)
        if -(1 << (bits - 1)) <= parsed < 1 << (bits - 1):
            return parsed
    raise WorkflowError(f'For input string: "{value}"')


def version(value):
    parsed = number(value)
    require(parsed >= 0, "Formula version must be nonnegative")
    return parsed


def options(args):
    if not args:
        return None
    seconds = number(args[0])
    require(1 <= seconds <= 3600, "Verification timeout must be between 1 and 3600 seconds")
    return dict(timeoutSeconds=seconds, inlining=False)


def agent_request(action, node, version, words):
    role, default = ACTIONS[action]
    return dict(role=role, targetNodeId=node, expectedVersion=version, message=" ".join(words) or default,
                timeoutSeconds=None)


async def handle(workflows, content, diagram, selection=None):
    words = content.split()[1:]
    if not words or words == ["help"]:
        return {"text": HELP}
    try:
        if re.fullmatch(r"[0-9a-fA-F-]{36}", words[0]):
            require(len(words) >= 2, "A workflow action is required")
            state = await stored_command(workflows, str(UUID(words[0])), words[1], words[2:], selection)
            bound = None
            if diagram and words[1] in ("verify", "status"):
                bound = await workflows.for_diagram(diagram, False)
            return reply(state, False, bool(bound and bound["id"] == state["id"]))
        action, args = words[0], words[1:]
        if action == "agent":
            require(args, "Choose an agent: strategist, proposer, explainer, diagnoser, or repairer")
            name = args.pop(0)
            require(name.lower() in AGENTS, "Unknown agent: " + name)
            action = AGENTS[name.lower()]
        if action == "status":
            require(not args, "Status does not accept extra arguments")
            state = await workflows.for_diagram(diagram, False)
            if state is None:
                return {"text": "No workflow started for this diagram version. Use /orchestrator verify or choose an agent."}
        elif action == "verify":
            require(len(args) <= 1, "Use /orchestrator verify [timeoutSeconds]")
            settings = options(args)
            state = await workflows.for_diagram(diagram, True)
            state = workflows.verify(state["id"], dict(expectedVersion=state["version"], options=settings),
                                     repair_open=True, selection=selection)
        else:
            require(action in ACTIONS, "Unknown agent action")
            node = args.pop(0) if args and (args[0] == "root" or args[0].startswith("root/")) else "root"
            state = await workflows.for_diagram(diagram, True)
            state = workflows.request(state["id"], agent_request(action, node, state["version"], args) | (selection or {}))
        return reply(state, True, action in ("verify", "status"))
    except (WorkflowError, ValueError) as error:
        if getattr(error, "status", 400) >= 500:
            raise
        return {"text": f"Orchestrator: {error}\n\n{HELP}"}


def reply(state, diagram, sync_proof):
    response = {"text": render(state, diagram)}
    operation = state["operation"]
    if sync_proof and operation:
        response["verification"] = dict(workflowId=state["id"], version=state["version"], operationId=operation["id"])
    return response


async def stored_command(workflows, id, action, args, selection=None):
    if action == "status":
        require(not args, "Status does not accept extra arguments")
        return workflows.get(id)
    if action in ACTIONS:
        require(len(args) >= 2, "An agent request needs a node ID and formula version")
        return workflows.request(id, agent_request(action, args[0], version(args[1]), args[2:]) | (selection or {}))
    if action == "verify":
        require(len(args) in (1, 2), "Verification needs a formula version and an optional timeout in seconds")
        return workflows.verify(id, dict(expectedVersion=version(args[0]), options=options(args[1:])),
                                repair_open=True, selection=selection)
    if action == "approve":
        require(len(args) == 3, "Approval needs a proposal ID, formula version, and proposal revision")
        return await workflows.approve(id, str(UUID(args[0])),
                                       dict(expectedVersion=version(args[1]), proposalRevision=number(args[2], 32)))
    if action == "reject":
        require(len(args) == 2, "Rejection needs a proposal ID and formula version")
        return workflows.reject(id, str(UUID(args[0])), version(args[1]))
    if action == "undo":
        require(len(args) == 2, "Undo needs a change ID and formula version")
        return workflows.undo(id, str(UUID(args[0])), version(args[1]))
    if action == "cancel":
        require(len(args) == 1, "Cancellation needs the exact running operation ID")
        return workflows.cancel(id, str(UUID(args[0])))
    raise WorkflowError("Unknown orchestrator action: " + action)


def accepted_response(state):
    history = [e for e in reversed(state["history"]) if e["formulaVersion"] == state["version"]]
    accepted = next((e for e in history if e["kind"] == "RESPONSE_ACCEPTED"), None)
    if not accepted:
        return
    response = next((e for e in history if e["kind"] == "AGENT_OUTPUT" and e["sequence"] < accepted["sequence"]
                     and e["targetNodeId"] == accepted["targetNodeId"]), None)
    if not response:
        return
    try:
        output = json.loads(response["payload"])
        role = output["agentType"]
        yield f"\nAccepted {role} response:"
        if role == "STRATEGIST":
            yield output["algorithm"]
            yield output["explanation"]
            for step in output["outline"]:
                yield "{location}: {rule} — {explanation}".format(**step)
            for var in output["requiredVariables"]:
                yield "Required variable: {declaration} ({kind})".format(**var)
        elif role == "PROPOSER":
            if len(output["candidates"]) < 2:
                yield output["fewerCandidatesReason"]
            for candidate in output["candidates"]:
                yield "Candidate {rank}: {explanation}".format(**candidate)
                for check in candidate["preliminaryChecks"]:
                    yield "Preliminary {subject}: {status} — {explanation} (not a KeY proof)".format(**check)
                for heuristic in candidate["invariantHeuristics"]:
                    yield "Invariant heuristic: " + heuristic
        elif role in ("REPAIRER", "DIAGNOSER"):
            yield output["explanation"]
            for finding in output.get("findings", []):
                yield "{category}: {explanation}".format(**finding)
        elif role == "EXPLAINER":
            yield "Proposed reasoning: " + output["proposedReasoning"]
            for finding in output["provenFindings"]:
                yield "Proven by KeY [{obligationId}]: {explanation}".format(**finding)
            for finding in output["unresolvedFindings"]:
                yield "Unresolved: " + finding
    except (ValueError, KeyError, TypeError):
        yield "The accepted response is available in the workflow history."


def change_lines(change):
    yield "Target {targetNodeId}: {operation}".format(**change)
    parameters = change["parameters"]
    for key, label in (("expression", "Expression"), ("intermediateCondition", "Intermediate condition"),
                       ("guards", None), ("guard", "Guard"), ("invariant", "Invariant"),
                       ("variant", "Variant"), ("branchIndex", "Branch index")):
        value = parameters.get(key)
        if value is None:
            continue
        if key == "guards":
            for index, guard in enumerate(value):
                yield f"Branch {index} guard: {guard}"
        else:
            yield f"{label}: {value}"
    for var in change.get("auxiliaryVariables", []):
        yield "Add variable: {name} ({kind})".format(**var)


def render(state, diagram):
    command = "/orchestrator" if diagram else "/orchestrator " + state["id"]
    title = "Diagram " + state["formulaId"] if diagram else "Workflow " + state["id"]
    lines = [title + " | version {version} | phase {phase}".format(**state)]
    op = state["operation"]
    if op:
        label = "Operation" if diagram else "Operation " + op["id"]
        lines.append(label + ": {status} — {message}".format(**op))
    lines.append(f"Refresh: {command} status")
    lines.extend(accepted_response(state))
    for proposal in state["proposals"]:
        if proposal["status"] != "PENDING":
            continue
        label = "Proposal" if diagram else "Proposal " + proposal["id"]
        lines.append("\n" + label + " (rank {rank}, revision {revision})".format(**proposal))
        lines.append(proposal["explanation"])
        for change in proposal["changes"]:
            lines.extend(change_lines(change))
        if not diagram or any(c["operation"].startswith("REPAIR_") for c in proposal["changes"]):
            review_command = "/orchestrator " + state["id"]
            lines.append(f"Approve: {review_command} approve " + "{id} {formulaVersion} {revision}".format(**proposal))
            lines.append(f"Reject: {review_command} reject " + "{id} {formulaVersion}".format(**proposal))
    obligations = state["verification"]["obligations"]
    if obligations:
        lines.append("\nKeY obligations:")
        for obligation in obligations:
            lines.append("{nodePath} / {obligation}: {status} — {detail}".format(**obligation))
            lines.extend("Open goal: " + goal for goal in obligation["openGoals"])
    else:
        lines.append("\nVerification: UNVERIFIED; no proof result for the current formula.")
    if not diagram:
        for change in state["changes"]:
            if not change["undone"]:
                id = change["id"]
                lines.append(f"Undo change {id} and its dependent later changes: {command} undo {id} {state['version']}")
    return "\n".join(lines) + "\n"
