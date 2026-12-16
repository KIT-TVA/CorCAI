package edu.kit.cbc.agents.repairer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import edu.kit.cbc.agents.StepRequest;
import edu.kit.cbc.common.corc.cbcmodel.JavaVariable;
import edu.kit.cbc.common.corc.cbcmodel.JavaVariableKind;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import edu.kit.cbc.common.corc.proof.ProofObligation;
import edu.kit.cbc.common.corc.proof.ProofResult;
import edu.kit.cbc.editor.llm.LLMClient;
import edu.kit.cbc.editor.llm.LLMClientRegistry;
import edu.kit.cbc.editor.llm.LLMProvider;
import edu.kit.cbc.editor.llm.LLMQueryDto;
import edu.kit.cbc.editor.llm.LLMResponse;
import java.util.List;
import org.junit.jupiter.api.Test;

class RepairProposalValidatorTest {

    private final RepairProposalValidator validator = new RepairProposalValidator();

    /** The failing example: pre i >= 0, j = i + 1;, post j > 2. */
    private static StepRequest assignment() {
        return new StepRequest(LLMProvider.KIT, "model", "Assignment", StatementType.STATEMENT,
            "i >= 0", "j > 2", "j = i + 1;", null, null, null, null, null,
            List.of(new JavaVariable("int i", JavaVariableKind.LOCAL), new JavaVariable("int j", JavaVariableKind.LOCAL)),
            List.of(),
            List.of(ProofResult.failed(ProofObligation.STATEMENT_CORRECTNESS, List.of("i <= 1, i >= 0, wellFormed(heap) ==>"), 1)), null, null);
    }

    private static StepRequest loop() {
        return new StepRequest(LLMProvider.KIT, "model", "Loop", StatementType.REPETITION,
            "n >= 0 && i == 0 && s == 0", "s == n * (n + 1) / 2", null, null, null,
            "i < n", "s == i * (i + 1) / 2", "n - i",
            List.of(new JavaVariable("int i", JavaVariableKind.LOCAL), new JavaVariable("int n", JavaVariableKind.LOCAL),
                new JavaVariable("int s", JavaVariableKind.LOCAL)),
            List.of(), List.of(), null, null);
    }

    @Test
    void acceptsValidStatementRepair() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = i + 3;\", \"reason\": \"i + 3 > 2 for i >= 0\"}]}",
            assignment());

        assertEquals(1, outcome.accepted().size());
        RepairProposal proposal = outcome.accepted().get(0);
        assertEquals(RepairableField.PROGRAM_STATEMENT, proposal.field());
        assertEquals("j = i + 1;", proposal.oldValue());
        assertEquals("j = i + 3;", proposal.newValue());
        assertNull(proposal.index());
    }

    @Test
    void readsJsonInsideCodeFence() {
        var outcome = validator.validate(
            "Here you go:\n```json\n{\"proposals\": [{\"field\": \"program_statement\", \"newValue\": \"j = i + 3;\", "
                + "\"reason\": \"ok\"}]}\n```",
            assignment());

        assertEquals(1, outcome.accepted().size());
    }

    @Test
    void rejectsChangesToSpecification() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"POSTCONDITION\", \"newValue\": \"j > 0\", \"reason\": \"weaker\"}]}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().get(0).reason().contains("specification"));
    }

    @Test
    void rejectsFieldNotAllowedForStepType() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"INVARIANT\", \"newValue\": \"j > 2\", \"reason\": \"x\"}]}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().get(0).reason().contains("cannot be changed"));
    }

    @Test
    void rejectsUndeclaredVariable() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = k + 3;\", \"reason\": \"x\"}]}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().get(0).reason().contains("'k'"));
    }

    @Test
    void rejectsInvalidSyntax() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"if (i > 0) { j = 3; }\", \"reason\": \"x\"}]}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().get(0).reason().startsWith("Not valid WebCorC syntax"));
    }

    @Test
    void rejectsUnchangedValueAndMissingReason() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j=i+1;\", \"reason\": \"same\"},"
                + "{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = i + 5;\", \"reason\": \"\"}]}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertEquals(2, outcome.rejected().size());
    }

    @Test
    void rejectsNonJsonAnswer() {
        var outcome = validator.validate("Sorry, I cannot help with that.", assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().get(0).reason().contains("JSON"));
    }

    @Test
    void acceptsLoopInvariantAndVariant() {
        var outcome = validator.validate(
            "{\"proposals\": ["
                + "{\"field\": \"INVARIANT\", \"newValue\": \"s == i * (i + 1) / 2 && i <= n\", \"reason\": \"bound i\"},"
                + "{\"field\": \"VARIANT\", \"newValue\": \"n - i + 1\", \"reason\": \"stays positive\"}]}",
            loop());

        assertEquals(2, outcome.accepted().size());
        assertEquals("s == i * (i + 1) / 2", outcome.accepted().get(0).oldValue());
    }

    @Test
    void keepsAtMostThreeProposals() {
        var outcome = validator.validate(
            "{\"proposals\": ["
                + "{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = i + 3;\", \"reason\": \"a\"},"
                + "{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = i + 4;\", \"reason\": \"b\"},"
                + "{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = 3;\", \"reason\": \"c\"},"
                + "{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = 4;\", \"reason\": \"d\"}]}",
            assignment());

        assertEquals(RepairProposalValidator.MAX_PROPOSALS, outcome.accepted().size());
    }

    @Test
    void promptKeepsSpecificationReadOnlyAndFencesData() {
        String prompt = RepairPromptBuilder.build(assignment(), RepairableField.allowedFor(StatementType.STATEMENT));

        assertTrue(prompt.contains("Never change the precondition, the postcondition or the global conditions"));
        assertTrue(prompt.contains("PROGRAM_STATEMENT: j = i + 1;"));
        assertTrue(prompt.contains("i <= 1, i >= 0, wellFormed(heap) ==>"));
        assertTrue(prompt.indexOf("<step>") < prompt.indexOf("</step>"));
    }

    @Test
    void skipHasNothingToRepair() {
        assertTrue(RepairableField.allowedFor(StatementType.SKIP).isEmpty());
    }

    @Test
    void readsSpecificationProblemInsteadOfInventedFixes() {
        var outcome = validator.validate(
            "{\"proposals\": [], \"specificationProblem\": \"The postcondition partSort(A, j) cannot be reached.\"}",
            assignment());

        assertTrue(outcome.accepted().isEmpty());
        assertTrue(outcome.rejected().isEmpty(), "an empty list with a reason is a valid answer");
        assertEquals("The postcondition partSort(A, j) cannot be reached.", outcome.specificationProblem());
    }

    @Test
    void nullSpecificationProblemMeansNone() {
        var outcome = validator.validate(
            "{\"proposals\": [{\"field\": \"PROGRAM_STATEMENT\", \"newValue\": \"j = i + 3;\", \"reason\": \"ok\"}], "
                + "\"specificationProblem\": null}",
            assignment());

        assertNull(outcome.specificationProblem());
        assertEquals(1, outcome.accepted().size());
    }

    @Test
    void agentReportsSpecificationProblemWithoutCallingKeY() {
        LLMClient llm = new LLMClient() {
            @Override
            public LLMProvider getProvider() {
                return LLMProvider.KIT;
            }

            @Override
            public LLMResponse sendQuery(LLMQueryDto query) {
                return new LLMResponse("{\"proposals\": [], \"specificationProblem\": \"The postcondition is unreachable.\"}");
            }
        };
        RepairerAgent agent = new RepairerAgent(new LLMClientRegistry(List.of(llm)), new ProposalPreChecker(5, null));

        RepairResponse response = agent.repair(assignment());

        assertTrue(response.proposals().isEmpty());
        assertEquals(RepairerAgent.SPECIFICATION_PROBLEM, response.message());
        assertEquals("The postcondition is unreachable.", response.specificationProblem());
    }
}
