"""Run a repair's local KeY obligations in a time-bounded, isolated JVM."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .model import CBC, as_model, java, jlist, mapper

DEFERRED = {
    "VARIANT": "The variant can only be checked together with the loop body. Verify after accepting.",
    "INTERMEDIATE_CONDITION": "An intermediate condition only affects the child steps. Verify after accepting.",
}
ERROR = "KeY could not check this proposal."


def check(request, proposal, directory):
    field, new = proposal["field"], proposal["newValue"]
    condition = java(CBC + "cbcmodel.Condition")
    parse = condition.fromString
    formula = as_model(dict(name="repair_precheck", statement=None, javaVariables=request.get("javaVariables") or [],
                            renamings=[], globalConditions=[]))
    formula.setGlobalConditions(jlist(parse(c) for c in request.get("globalConditions") or [] if c and c.strip()))
    context = (java(CBC + "proof.ProofContext").builder().cbCFormula(formula)
               .proofFolder(java("java.nio.file.Path").of(directory)).includeFiles(jlist()).javaSrcFiles(jlist())
               .existingProofFiles(jlist()).logger(lambda message: None).build())
    generator = java(CBC + "proof.KeYProofGenerator")(context)
    obligation = java(CBC + "proof.ProofObligation")
    kind = {"STATEMENT": "Statement", "SELECTION": "SelectionStatement", "REPETITION": "SmallRepetitionStatement"}
    node = java(CBC + "cbcmodel.statements." + kind[request["statementType"]])()
    node.setName(re.sub("[^A-Za-z0-9_]", "_", request.get("statementName") or "step"))
    pre, post = parse(request["preCondition"]), parse(request["postCondition"])
    node.setPreCondition(pre)
    node.setPostCondition(post)

    def implication(left, right, name):
        return generator.generateImplicationProof(left, right, node).execute(name)

    note = "KeY checked this step's own conditions. Child steps are verified when you verify after accepting."
    if field == "PROGRAM_STATEMENT":
        node.setProgramStatement(new)
        results = [generator.generateStatement(node).execute(obligation.STATEMENT_CORRECTNESS)]
        note = "KeY proved this step with the proposal. It is verified again after you accept."
    elif field == "GUARD":
        guards = list(request["guards"])
        guards[proposal["index"]] = new
        results = [implication(pre, condition.fromListToConditionOr(jlist(map(parse, guards))), obligation.PRE_IMPLIES_GUARDS)]
    else:
        invariant = parse(new if field == "INVARIANT" else request["invariant"])
        guard = parse(new if field == "LOOP_GUARD" else request["loopGuard"])
        exit_condition = condition.fromListToConditionAnd(jlist([invariant, condition.not_(guard)]))
        results = [implication(pre, invariant, obligation.PRE_IMPLIES_INVARIANT),
                   implication(exit_condition, post, obligation.INVARIANT_AND_NOT_GUARD_IMPLIES_POST)]
    results = [json.loads(mapper().writeValueAsString(r)) for r in results]
    statuses = {r["status"] for r in results}
    if "FAILED" in statuses:
        return dict(status="FAILED", results=results, note="KeY could not prove this step with the proposal.")
    if "ERROR" in statuses:
        return dict(status="ERROR", results=results, note=ERROR)
    return dict(status="PROVEN", results=results, note=note)


def precheck(request, proposal, timeout):
    if proposal["field"] in DEFERRED:
        return dict(status="NOT_CHECKED", results=[], note=DEFERRED[proposal["field"]])
    launcher = ("import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                "runpy.run_module('orchestrator.precheck',run_name='__main__')")
    with tempfile.TemporaryDirectory(prefix="repair-precheck-") as directory:
        try:
            proc = subprocess.run([sys.executable, "-I", "-B", "-c", launcher, str(Path(__file__).parent.parent)],
                                  input=json.dumps([request, proposal, directory]), text=True,
                                  stdout=subprocess.PIPE, timeout=timeout, check=True)
            return json.loads(proc.stdout)
        except subprocess.TimeoutExpired:
            return dict(status="ERROR", results=[], note=f"KeY did not finish within {timeout} seconds.")
        except (ValueError, subprocess.SubprocessError, OSError):
            return dict(status="ERROR", results=[], note=ERROR)


if __name__ == "__main__":
    pipe = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    print(json.dumps(check(*json.load(sys.stdin))), file=pipe)
