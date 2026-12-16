package edu.kit.cbc.agents.repairer;

import static org.junit.jupiter.api.Assertions.assertEquals;

import edu.kit.cbc.agents.StepRequest;
import edu.kit.cbc.common.corc.cbcmodel.JavaVariable;
import edu.kit.cbc.common.corc.cbcmodel.JavaVariableKind;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import edu.kit.cbc.editor.llm.LLMProvider;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;

/** Runs real KeY proofs on repair proposals. */
class ProposalPreCheckerIT {

    private final ProposalPreChecker preChecker = new ProposalPreChecker(60, null);

    private static List<JavaVariable> ints(String... names) {
        return java.util.Arrays.stream(names).map(n -> new JavaVariable("int " + n, JavaVariableKind.LOCAL)).toList();
    }

    private static RepairProposal proposal(RepairableField field, Integer index, String newValue) {
        return new RepairProposal(field, index, null, newValue, "test", null);
    }

    private static StepRequest assignment() {
        return new StepRequest(LLMProvider.KIT, "m", "Assignment", StatementType.STATEMENT,
            "i >= 0", "j > 2", "j = i + 1;", null, null, null, null, null, ints("i", "j"), List.of(), List.of(), null, null);
    }

    @Test
    @Timeout(value = 120, unit = TimeUnit.SECONDS)
    void assignmentProposalsAreCheckedByKeY() {
        KeyPreCheck wrong = preChecker.check(assignment(), proposal(RepairableField.PROGRAM_STATEMENT, null, "j = i + 2;"));
        KeyPreCheck right = preChecker.check(assignment(), proposal(RepairableField.PROGRAM_STATEMENT, null, "j = i + 3;"));

        assertEquals(PreCheckStatus.FAILED, wrong.status(), "i = 0 gives j = 2, which is not > 2");
        assertEquals(PreCheckStatus.PROVEN, right.status());
    }

    @Test
    @Timeout(value = 120, unit = TimeUnit.SECONDS)
    void selectionGuardsMustCoverThePrecondition() {
        StepRequest selection = new StepRequest(LLMProvider.KIT, "m", "Selection", StatementType.SELECTION,
            "i >= 0", "j > 0", null, null, List.of("i > 0", "i < 0"), null, null, null, ints("i", "j"), List.of(), List.of(), null, null);

        KeyPreCheck gap = preChecker.check(selection, proposal(RepairableField.GUARD, 1, "i > 5"));
        KeyPreCheck covered = preChecker.check(selection, proposal(RepairableField.GUARD, 1, "i == 0"));

        assertEquals(PreCheckStatus.FAILED, gap.status(), "i = 0 is covered by no guard");
        assertEquals(PreCheckStatus.PROVEN, covered.status());
    }

    @Test
    @Timeout(value = 120, unit = TimeUnit.SECONDS)
    void loopInvariantIsCheckedAgainstPreAndPost() {
        StepRequest loop = new StepRequest(LLMProvider.KIT, "m", "Loop", StatementType.REPETITION,
            "n >= 0 && i == 0 && s == 0", "s == n * (n + 1) / 2", null, null, null,
            "i < n", "s == i * (i + 1) / 2", "n - i", ints("i", "n", "s"), List.of(), List.of(), null, null);

        KeyPreCheck missingBound = preChecker.check(loop, proposal(RepairableField.INVARIANT, null, "s == i * (i + 1) / 2 && i >= 0"));
        KeyPreCheck withBound = preChecker.check(loop, proposal(RepairableField.INVARIANT, null, "s == i * (i + 1) / 2 && i <= n"));

        assertEquals(PreCheckStatus.FAILED, missingBound.status(), "without i <= n, i could be greater than n at loop exit");
        assertEquals(PreCheckStatus.PROVEN, withBound.status());
    }

    @Test
    void variantIsNotCheckedBeforeApproval() {
        StepRequest loop = new StepRequest(LLMProvider.KIT, "m", "Loop", StatementType.REPETITION,
            "i == 0", "i == n", null, null, null, "i < n", "i <= n", "n - i", ints("i", "n"), List.of(), List.of(), null, null);

        assertEquals(PreCheckStatus.NOT_CHECKED,
            preChecker.check(loop, proposal(RepairableField.VARIANT, null, "n - i + 1")).status());
    }
}
