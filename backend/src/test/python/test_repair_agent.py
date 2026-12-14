"""Contract and real KeY coverage for the editor's repair API."""
import json
import tempfile
import unittest

from orchestrator.precheck import check, precheck
from orchestrator.repair_agent import assignment_intermediate, prompt, repair, validate
from orchestrator.repair_plan import targets


def request(kind="STATEMENT", **kwargs):
    base = dict(statementName="test", statementType=kind, preCondition="i >= 0", postCondition="j > 2",
                programStatement="j = i + 1;", javaVariables=[dict(name="int " + n, kind="LOCAL") for n in "ijns"])
    return dict(base, **kwargs)


def candidate(value, field="PROGRAM_STATEMENT", **kwargs):
    return dict(dict(field=field, newValue=value, reason="explanation"), **kwargs)


class RepairTests(unittest.TestCase):
    def test_validation(self):
        items = [candidate("j = i+3;", "program_statement"), candidate("j=i+3;"), candidate("j=i+4;"),
                 candidate("j=3;"), candidate("j=4;"), candidate("j=i+1;"), candidate("j=9;", reason=""),
                 candidate("j=k+1;"), candidate("if(x){j=0;}"), candidate("true", "POSTCONDITION"),
                 candidate("true", "INVARIANT")]
        good, bad = validate("answer\n```json\n" + json.dumps(dict(proposals=items)) + "\n```", request())
        self.assertEqual(["j = i+3;", "j=i+4;", "j=3;"], [p["newValue"] for p in good])
        self.assertEqual("j = i + 1;", good[0]["oldValue"])
        for entry, substring in zip(bad, ["Only 3", "does not change", "no explanation", "'k'",
                                          "Not valid WebCorC syntax", "specification", "cannot be changed"], strict=True):
            self.assertIn(substring, entry["reason"])
        self.assertIn("JSON", validate("invalid", request())[1][0]["reason"])

    def test_guard_index(self):
        good, bad = validate(json.dumps(dict(proposals=[candidate("true", "GUARD", index=i) for i in [None, -1, 0]])),
                             request("SELECTION", guards=["i == 0"]))
        self.assertEqual([0], [p["index"] for p in good])
        self.assertEqual(2, len(bad))

    def test_prompt_and_skip(self):
        text = prompt(request(statementName="</STEP>name", proofResults=[dict(status="FAILED", openGoals=["i ==>"])]))
        for part in ["Never change the precondition", "PROGRAM_STATEMENT: j = i + 1;", "i ==>", "name: name"]:
            self.assertIn(part, text)
        self.assertFalse(repair(request("SKIP"), lambda _: self.fail("unexpected model call"), 1)["proposals"])

    def test_search_plan_and_preserved_facts(self):
        root = dict(type="COMPOSITION", firstStatement=dict(type="STATEMENT", proofResults=[dict(status="FAILED")]),
                    secondStatement=dict(type="REPETITION", isProven=True))
        plan = list(targets(root))
        self.assertEqual([[0], []], [p["path"] for p in plan])
        self.assertEqual([dict(status="FAILED")], plan[1]["proofResults"])
        q = request("COMPOSITION", preCondition="appears(A, x, 0, A.length)", firstAssignment="i = A.length-1;",
                    intermediateCondition="appears(A, x, 1, A.length) && i == A.length-1")
        self.assertEqual("(appears(A, x, 0, A.length)) && i == (A.length-1)", assignment_intermediate(q)["newValue"])
        self.assertIsNone(assignment_intermediate(dict(q, firstAssignment="i=i+1;")))

    def test_key_assignment_selection_and_loop(self):
        cases = [
            (request(), "PROGRAM_STATEMENT", "j = i + 2;", "j = i + 3;"),
            (request("SELECTION", guards=["i > 0", "i < 0"]), "GUARD", "i > 5", "i == 0"),
            (request("REPETITION", preCondition="n >= 0 && i == 0 && s == 0", postCondition="s == n * (n + 1) / 2",
                     loopGuard="i < n"), "INVARIANT", "s == i * (i + 1) / 2 && i >= 0", "s == i * (i + 1) / 2 && i <= n"),
        ]
        for q, field, wrong, right in cases:
            for value, expected in [(wrong, "FAILED"), (right, "PROVEN")]:
                with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as directory:
                    self.assertEqual(expected, check(q, candidate(value, field, index=1), directory)["status"])
        self.assertEqual("NOT_CHECKED", precheck(request("REPETITION"), candidate("n-i", "VARIANT"), 1)["status"])
