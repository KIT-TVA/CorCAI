"""Build local proof obligations and run KeY in a disposable Python/JVM process."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from .formula import walk
from .model import CBC, as_model, java, jlist, statements
from .storage import encode


def obligation(path, name, status, detail, required=True, goals=()):
    return dict(nodePath=path, obligation=name, status=status, requiredForRefinement=required,
                detail=detail, openGoals=list(goals))


def executable(root):
    return all(node is not None and (node["type"] != "STATEMENT" or node["programStatement"].strip())
               for _, node in walk(root))


def local_proofs(node, native, generator):
    """Yield (name, proof, required-for-refinement, deferred reason) in tree order."""
    if node is None or (node["type"] == "STATEMENT" and not node["programStatement"].strip()):
        yield "implementation", None, True, "The refinement slot is not implemented"
        return
    kind = node["type"]
    pre, post = native.getPreCondition(), native.getPostCondition()
    condition = java(CBC + "cbcmodel.Condition")

    def implies(name, left, right):
        return name, generator.generateContractLink(left, right, native), True, None

    def entry(child, inherited):
        return inherited if child is None else child.getPreCondition()

    def exit_condition(child, inherited):
        return inherited if child is None else child.getPostCondition()

    def both(left, right):
        return condition.fromListToConditionAnd(jlist([left, right]))

    if kind == "STATEMENT":
        yield "statement-contract", generator.generateStatement(native), True, None
    elif kind == "SKIP":
        yield "skip-contract", generator.generateImplicationProof(pre, post, native), True, None
    elif kind == "COMPOSITION":
        first, second, middle = native.getFirstStatement(), native.getSecondStatement(), native.getIntermediateCondition()
        yield implies("first-entry", pre, entry(first, pre))
        yield implies("first-exit", exit_condition(first, middle), middle)
        yield implies("second-entry", middle, entry(second, middle))
        yield implies("second-exit", exit_condition(second, post), post)
    elif kind == "SELECTION":
        yield implies("guard-coverage", pre, condition.fromListToConditionOr(native.getGuards()))
        for i, (guard, child) in enumerate(zip(native.getGuards(), native.getCommands(), strict=True)):
            inherited = both(pre, guard)
            yield implies(f"branch-{i}-entry", inherited, entry(child, inherited))
            yield implies(f"branch-{i}-exit", exit_condition(child, post), post)
    elif kind == "REPETITION":
        invariant, guard, body = native.getInvariant(), native.getGuard(), native.getLoopStatement()
        inherited = both(invariant, guard)
        yield implies("invariant-entry", pre, invariant)
        yield implies("invariant-exit", both(invariant, condition.not_(guard)), post)
        yield implies("variant-lower-bound", inherited, condition.fromString(f"({native.getVariant().getCondition()}) >= 0"))
        yield implies("body-entry", inherited, entry(body, inherited))
        yield implies("body-exit", exit_condition(body, invariant), invariant)
        if executable(node.get("loopStatement")):
            yield "variant-decrease", generator.generateVariantProof(native.getVariant(), invariant, guard, native), True, None
        else:
            yield "variant-decrease", None, False, "Termination depends on the unfinished loop body"
    else:
        raise ValueError("Unsupported statement type: " + str(kind))


def includes_for(project, directory, settings):
    if not project or not project.strip():
        return []
    provider = java("edu.kit.cbc.projects.files.S3ClientProvider")(
        settings["user"], settings["secret"], settings["region"], settings["endpoint"], settings["bucket"])
    client = provider.getClient()
    bucket = provider.getBucketName()
    sdk = "software.amazon.awssdk.services.s3.model."
    includes = []
    try:
        for folder, extension in (("include", ".key"), ("javaSrc", ".java")):
            prefix = f"{project}/files/{folder}/"
            request = java(sdk + "ListObjectsV2Request").builder().bucket(bucket).prefix(prefix).build()
            for obj in client.listObjectsV2Paginator(request).contents():
                key = obj.key()
                if not key.endswith(extension):
                    continue
                if folder == "javaSrc":
                    raise ValueError("Verification with project Java sources is not supported by the current proof generator")
                dest = (directory / folder / key[len(prefix):]).resolve()
                if not dest.is_relative_to(directory / folder):
                    raise ValueError("Invalid project include path")
                dest.parent.mkdir(parents=True, exist_ok=True)
                get = java(sdk + "GetObjectRequest").builder().bucket(bucket).key(key).build()
                client.getObject(get, java("java.nio.file.Path").of(str(dest)))
                includes.append(dest)
    finally:
        client.close()
    return includes


def run_proofs(formula, project, settings, directory, inlining, emit):
    if formula.get("renamings"):
        raise ValueError("Verification with renamings is not supported until condition substitution is validated")
    emit({"progress": "Preparing project proof resources"})
    includes = includes_for(project, directory, settings)
    directives = ""
    for path in includes:
        escaped = str(path).replace("\\", "\\\\").replace('"', '\\"')
        directives += f'\\include "{escaped}";\n'
    native = as_model(formula)
    context = (java(CBC + "proof.ProofContext").builder().cbCFormula(native)
               .proofFolder(java("java.nio.file.Path").of(str(directory)))
               .includeFiles(jlist()).javaSrcFiles(jlist()).existingProofFiles(jlist()).build())
    generator = java(CBC + "proof.KeYProofGenerator")(context)
    for (path, node), statement in zip(walk(formula["statement"]), statements(native.getStatement()), strict=True):
        for name, proof, required, reason in local_proofs(node, statement, generator):
            emit({"progress": f"Running KeY: {path} / {name}"})
            if proof is None:
                emit({"result": obligation(path, name, "UNVERIFIED", reason, required)})
                continue
            proof_text = directives + str(proof)
            emit({"pending": obligation(path, name, "TIMEOUT", "Verification deadline exceeded\n" + proof_text, required)})
            file = directory / "obligation.key"
            file.write_text(proof_text, encoding="utf-8")
            result = None
            goals = []
            try:
                result = java(CBC + "KeYInteraction").startKeyProof(java("java.io.File")(str(file)), inlining)
                if result is None:
                    status, detail = "TOOL_ERROR", "KeY could not load or execute the proof"
                else:
                    goals = [str(g.sequent()) for g in result.openGoals()]
                    status, detail = ("VERIFIED", "KeY closed every goal") if result.closed() else ("OPEN", "KeY left proof obligations open")
            except Exception as error:
                status, detail = "TOOL_ERROR", str(error)
            finally:
                if result is not None:
                    result.dispose()
            emit({"result": obligation(path, name, status, detail + "\n" + proof_text, required, goals)})


async def verify(formula, project, options, on_progress, settings):
    results = []
    pending = None
    with tempfile.TemporaryDirectory(prefix="orchestrator-proof-") as directory:
        # The package may be inside the backend JAR. Give the child the same import root.
        launcher = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('orchestrator.prover',run_name='__main__')"
        root = str(Path(__file__).parent.parent)
        env = dict(os.environ)
        if settings.get("workerClasspath"):
            env["CLASSPATH"] = settings["workerClasspath"]
        with open(Path(directory) / "key.log", "wb") as log:
            worker = await asyncio.create_subprocess_exec(
                sys.executable, "-I", "-B", "-u", "-c", launcher, root,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=log, env=env, limit=sys.maxsize)
            async def collect():
                nonlocal pending
                worker.stdin.write(encode(dict(formula=formula, project=project, settings=settings, directory=directory,
                                               inlining=options["inlining"])).encode() + b"\n")
                await worker.stdin.drain()
                worker.stdin.close()
                async for line in worker.stdout:
                    event = json.loads(line)
                    if "progress" in event:
                        on_progress(event["progress"])
                    elif "result" in event:
                        results.append(event["result"])
                        pending = None
                    else:
                        pending = event["pending"]
                if await worker.wait() or not results or pending:
                    with open(log.name, encoding="utf-8", errors="replace") as diagnostics:
                        raise RuntimeError(diagnostics.read(32768) or "KeY worker exited without a result")
            try:
                await asyncio.wait_for(collect(), options["timeoutSeconds"])
            except asyncio.TimeoutError:
                results.append(pending or obligation("root", "verification-error", "TIMEOUT", "Verification deadline exceeded"))
            except Exception as error:
                results.append(obligation("root", "verification-error", "TOOL_ERROR", str(error)))
            finally:
                if worker.returncode is None:
                    worker.kill()
                await worker.wait()
    return {"obligations": results}


if __name__ == "__main__":
    pipe = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # KeY and JVM logging can write directly to native stdout.
    request = json.loads(sys.stdin.buffer.readline())
    request["directory"] = Path(request["directory"])
    def emit(event):
        print(encode(event), file=pipe, flush=True)
    try:
        run_proofs(**request, emit=emit)
    except Exception as error:
        emit({"result": obligation("root", "verification-error", "TOOL_ERROR", str(error))})
