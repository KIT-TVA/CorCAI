"""Access the editor's shared CbC parser, type checker and proof library from Python."""

import os
from functools import lru_cache

from .formula import walk
from .storage import WorkflowError, encode

CBC = "edu.kit.cbc.common.corc."


@lru_cache(maxsize=None)
def java(name):
    import jpype
    if not jpype.isJVMStarted():
        jpype.startJVM("-Djava.awt.headless=true", classpath=os.environ["CLASSPATH"].split(os.pathsep),
                       convertStrings=True)
    return jpype.JClass(name)


def jlist(values=()):
    result = java("java.util.ArrayList")()
    for item in values:
        result.add(item)
    return result


@lru_cache(maxsize=1)
def mapper():
    return java("com.fasterxml.jackson.databind.ObjectMapper")()


def condition(text):
    if not isinstance(text, str) or not text.strip():
        raise WorkflowError("A nonempty condition is required", invalid_argument=True)
    try:
        canonical = java(CBC + "cbcmodel.Condition").fromString(text).getCondition()
    except Exception as error:
        raise WorkflowError(str(error), invalid_argument=True) from error
    return {"condition": canonical, "rawCondition": text}


def program(text):
    statement = java(CBC + "cbcmodel.statements.Statement")()
    try:
        statement.setProgramStatement(text)
        return statement.generateCode()
    except Exception as error:
        raise WorkflowError(str(error), invalid_argument=True) from error


def statements(root):
    yield root
    if root is None:
        return
    kind = root.getClass().getSimpleName()
    if kind == "CompositionStatement":
        yield from statements(root.getFirstStatement())
        yield from statements(root.getSecondStatement())
    elif kind == "SelectionStatement":
        for child in root.getCommands():
            yield from statements(child)
    elif kind == "SmallRepetitionStatement":
        yield from statements(root.getLoopStatement())


def as_model(formula):
    concrete = java(CBC + "cbcmodel.CbCFormula")
    obj = mapper().readValue(encode(formula), concrete.class_)
    # Jackson consumes the discriminator before setting the model's type property.
    types = java(CBC + "cbcmodel.StatementType")
    for (_, node), native in zip(walk(formula["statement"]), statements(obj.getStatement()), strict=True):
        if node is not None:
            native.setType(types.valueOf(node["type"]))
    return obj


def check(formula):
    try:
        java(CBC + "parsing.SemanticChecker").checkVariables(as_model(formula))
    except Exception as error:
        raise WorkflowError(str(error), invalid_argument=True) from error


def diagram_id(formula, scope, path):
    # Keep the exact Jackson encoding used to name existing on-disk diagram snapshots.
    source = jlist([scope, path, as_model(formula)])
    return str(java("java.util.UUID").nameUUIDFromBytes(mapper().writeValueAsBytes(source)))
