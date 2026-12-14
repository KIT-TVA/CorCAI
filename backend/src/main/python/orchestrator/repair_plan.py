"""Plan the editor's opt-in search using the completed KeY verification tree."""

import json

from .formula import children, walk
from .repair_agent import ALLOWED


def context(value):
    if isinstance(value, dict):
        return {k: context(v) for k, v in value.items() if k not in ("position", "proofResults", "id", "nodeState")}
    if isinstance(value, list):
        return [context(v) for v in value]
    return value


def targets(node, path=()):
    if not node or node.get("isProven"):
        return
    for i, (_, child) in enumerate(children(node, "")):
        yield from targets(child, (*path, i))
    if node["type"] not in ALLOWED:
        return
    summary = json.dumps(context(node), ensure_ascii=False, separators=(",", ":"))
    guidance = ("Compare each intermediate conjunct with the entry contract and the first child's effects, including predicate arguments."
                if node["type"] == "COMPOSITION" else "Consider the failed step's implementation and contracts.")
    failures = [r for _, step in walk(node) if step for r in step.get("proofResults") or [] if r["status"] == "FAILED"]
    yield dict(path=list(path), type=node["type"], guidance=(guidance + " " + summary)[:2000], proofResults=failures[:10])
