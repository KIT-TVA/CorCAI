"""Version-bound refinement slots, inherited contracts, and detached tree edits."""

import re

from . import model
from .storage import WorkflowError


PARAMETERS = {
    "CREATE_ASSIGNMENT": {"expression"}, "CREATE_COMPOSITION": {"intermediateCondition"},
    "CREATE_SELECTION": {"guards"}, "CREATE_REPETITION": {"guard", "invariant", "variant"}, "CREATE_SKIP": set(),
    "REPAIR_EXPRESSION": {"expression"}, "REPAIR_INTERMEDIATE_CONDITION": {"intermediateCondition"},
    "REPAIR_BRANCH_GUARD": {"guard", "branchIndex"}, "REPAIR_LOOP_GUARD": {"guard"},
    "REPAIR_INVARIANT": {"invariant"}, "REPAIR_VARIANT": {"variant"},
}
PARAMETER_NAMES = set().union(*PARAMETERS.values())
KINDS = {"CREATE_ASSIGNMENT": "STATEMENT", "CREATE_COMPOSITION": "COMPOSITION", "CREATE_SELECTION": "SELECTION",
         "CREATE_REPETITION": "REPETITION", "CREATE_SKIP": "SKIP", "REPAIR_EXPRESSION": "STATEMENT",
         "REPAIR_INTERMEDIATE_CONDITION": "COMPOSITION", "REPAIR_BRANCH_GUARD": "SELECTION",
         "REPAIR_LOOP_GUARD": "REPETITION", "REPAIR_INVARIANT": "REPETITION", "REPAIR_VARIANT": "REPETITION"}


def valid(test, message):
    if not test:
        raise WorkflowError(message, invalid_argument=True)


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def array(value, name):
    valid(isinstance(value, list), name + " must be a list")
    return value


def optional_array(obj, key):
    value = obj.get(key)
    return [] if value is None else array(value, key)


def contract(value):
    valid(isinstance(value, dict), "A condition is required")
    return model.condition(value.get("rawCondition") or value.get("condition"))


def clean_node(source):
    if source is None:
        return None
    valid(isinstance(source, dict), "A statement is required")
    kind = source.get("type")
    valid(isinstance(kind, str) and kind in KINDS.values(), f"Unsupported statement type: {kind}")
    result = dict(name=source.get("name"), type=kind, isProven=False,
                  preCondition=contract(source.get("preCondition")), postCondition=contract(source.get("postCondition")))
    if kind == "STATEMENT":
        text = source.get("programStatement")
        valid(text is None or isinstance(text, str), "Statement expression must be text")
        result["programStatement"] = text or ""
    elif kind == "COMPOSITION":
        result["intermediateCondition"] = contract(source.get("intermediateCondition"))
        for key in ("firstStatement", "secondStatement"):
            result[key] = clean_node(source.get(key))
    elif kind == "SELECTION":
        result["guards"] = [contract(g) for g in array(source.get("guards"), "guards")]
        result["commands"] = [clean_node(c) for c in array(source.get("commands"), "commands")]
        valid(result["guards"] and len(result["commands"]) == len(result["guards"]),
              "A selection requires one command slot for each guard")
        result["preProven"] = False
    elif kind == "REPETITION":
        for key in ("guard", "invariant", "variant"):
            result[key] = contract(source.get(key))
        result.update(loopStatement=clean_node(source.get("loopStatement")), preProven=False,
                      postProven=False, variantProven=False)
    return result


def prepare(source):
    valid(isinstance(source, dict) and source.get("statement") is not None, "A root statement is required")
    variables = []
    for v in optional_array(source, "javaVariables"):
        valid(isinstance(v, dict) and nonblank(v.get("name")) and v.get("kind") in ("LOCAL", "GLOBAL", "RETURN"),
              "Variable declarations require a name and kind")
        variables.append({"name": v["name"], "kind": v["kind"]})
    renamings = []
    for r in optional_array(source, "renamings"):
        valid(isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("type", "function", "newName")),
              "Renamings require a type, function, and replacement name")
        renamings.append({k: r[k] for k in ("type", "function", "newName")})
    formula = dict(name=source.get("name"), statement=clean_node(source["statement"]), javaVariables=variables,
                   globalConditions=[contract(c) for c in optional_array(source, "globalConditions")],
                   renamings=renamings, isProven=False)
    slots(formula)
    model.check(formula)
    return formula


def conjunction(a, b):
    return model.condition(f"({a['rawCondition']}) & ({b['rawCondition']})")


def same_contract(left, right):
    if left["condition"] == right["condition"]:
        return True
    condition = model.java(model.CBC + "cbcmodel.Condition")
    return condition.fromString(left["condition"]).hasSameConjuncts(condition.fromString(right["condition"]))


def slots(formula, propagate=False):
    result = {}

    def visit(path, parent, container, key, pre, post):
        node = container[key]
        kind = node["type"] if node else None
        refined = bool(node) and (kind != "STATEMENT" or bool(node["programStatement"].strip()))
        description = dict(nodeId=path, parentNodeId=parent, name=node.get("name") if node else path,
                           type=kind, preCondition=pre["rawCondition"], postCondition=post["rawCondition"],
                           refined=refined, proven=bool(node and node.get("isProven")))
        result[path] = description, container, key
        if not node:
            return
        if propagate:
            node["preCondition"], node["postCondition"] = pre, post
        else:
            valid(same_contract(node["preCondition"], pre) and same_contract(node["postCondition"], post),
                  "Statement contract does not match its refinement slot: " + path)
        if kind == "COMPOSITION":
            middle = node["intermediateCondition"]
            visit(path + "/first", path, node, "firstStatement", pre, middle)
            visit(path + "/second", path, node, "secondStatement", middle, post)
        elif kind == "SELECTION":
            for i, guard in enumerate(node["guards"]):
                visit(f"{path}/branches/{i}", path, node["commands"], i, conjunction(pre, guard), post)
        elif kind == "REPETITION":
            invariant = node["invariant"]
            visit(path + "/body", path, node, "loopStatement", conjunction(invariant, node["guard"]), invariant)

    root = formula["statement"]
    visit("root", None, formula, "statement", root["preCondition"], root["postCondition"])
    return result


def parameters(change):
    valid(isinstance(change, dict) and isinstance(change.get("targetNodeId"), str),
          "Changes require a target, operation, and parameters")
    op = change.get("operation")
    valid(isinstance(op, str) and op in PARAMETERS, "Unsupported tree operation")
    params = change.get("parameters")
    valid(isinstance(params, dict) and params.keys() <= PARAMETER_NAMES
          and {k for k, v in params.items() if v is not None} == PARAMETERS[op],
          f"Operation {op} requires exactly {sorted(PARAMETERS[op])}")
    for key in PARAMETERS[op]:
        value = params[key]
        if key == "guards":
            valid(isinstance(value, list) and value and all(nonblank(g) for g in value), "A selection needs nonempty guards")
        elif key == "branchIndex":
            valid(type(value) is int and value >= 0, "Selection branch does not exist")
        else:
            valid(nonblank(value), "Operation parameters must not be blank")
    return op, params


def add_variables(formula, variables):
    declarations = formula["javaVariables"]
    names = {v["name"].split()[-1].replace("[]", "") for v in declarations}
    for v in array(variables, "Auxiliary variables"):
        valid(isinstance(v, dict) and v.get("kind") == "LOCAL" and isinstance(v.get("name"), str)
              and re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\[\])*\s+[A-Za-z_$][A-Za-z0-9_$]*", v["name"]),
              "Auxiliary variables require a local type and identifier declaration")
        name = v["name"].split()[-1]
        valid(name not in names, "Auxiliary variable would shadow an existing declaration")
        names.add(name)
        declarations.append(dict(name=v["name"], kind="LOCAL"))


def apply(formula, changes):
    candidate = prepare(formula)
    valid(isinstance(changes, list) and changes, "A proposal must contain at least one change")
    for change in changes:
        op, params = parameters(change)
        path = change["targetNodeId"]
        index = slots(candidate)
        valid(path in index, "Unknown node: " + path)
        desc, parent, key = index[path]
        add_variables(candidate, optional_array(change, "auxiliaryVariables"))
        kind = KINDS[op]
        if op.startswith("CREATE_"):
            valid(not desc["refined"], "Creating a refinement requires an open slot")
            node = dict(name=path.replace("/", "_"), type=kind, preCondition=model.condition(desc["preCondition"]),
                        postCondition=model.condition(desc["postCondition"]), isProven=False)
            parent[key] = node
            if kind == "COMPOSITION":
                node.update(firstStatement=None, secondStatement=None)
            elif kind == "SELECTION":
                node.update(commands=[None] * len(params["guards"]), preProven=False)
            elif kind == "REPETITION":
                node.update(loopStatement=None, preProven=False, postProven=False, variantProven=False)
        else:
            node = parent[key]
            valid(node and node["type"] == kind, f"Repair requires a {kind} statement")
        if op == "REPAIR_BRANCH_GUARD":
            branch = params["branchIndex"]
            valid(branch < len(node["guards"]), "Selection branch does not exist")
            node["guards"][branch] = model.condition(params["guard"])
        else:
            for field in PARAMETERS[op]:
                if field == "guards":
                    node[field] = [model.condition(g) for g in params[field]]
                elif field == "expression":
                    node["programStatement"] = params[field]
                    model.program(params[field])
                else:
                    node[field] = model.condition(params[field])
        slots(candidate, propagate=True)
    model.check(candidate)
    return candidate
