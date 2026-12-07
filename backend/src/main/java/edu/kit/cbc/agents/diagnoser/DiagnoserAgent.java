package edu.kit.cbc.agents.diagnoser;

import edu.kit.cbc.agents.StepRequest;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import edu.kit.cbc.common.corc.proof.ProofResult;
import edu.kit.cbc.common.corc.proof.ProofStatus;
import edu.kit.cbc.editor.llm.LLMClientRegistry;
import edu.kit.cbc.editor.llm.LLMQueryDto;
import edu.kit.cbc.editor.llm.LLMResponse;
import jakarta.inject.Singleton;
import java.util.List;
import java.util.logging.Logger;

/**
 * Diagnoser agent (F011): explains why KeY could not prove a refinement step and whether this is a real
 * error or a prover limitation. It never proposes or applies changes.
 *
 * <p>Cases that KeY's result already explains are answered by WebCorC directly, without an LLM.
 */
@Singleton
public class DiagnoserAgent {

    private static final Logger LOGGER = Logger.getGlobal();
    static final String NOT_VERIFIED =
        "There is no failed KeY result for this step yet. Verify the step first, then ask for a diagnosis.";
    static final String CHILD_FAILED =
        "KeY found no problem in this step's own checks. It is marked as failed because one of its child steps "
            + "failed. Diagnose the child step that is marked as failed.";
    static final String NO_USABLE_DIAGNOSIS =
        "The AI did not return a usable diagnosis. Try again or choose another model.";

    private final LLMClientRegistry llmRegistry;
    private final DiagnosisValidator validator = new DiagnosisValidator();

    public DiagnoserAgent(LLMClientRegistry llmRegistry) {
        this.llmRegistry = llmRegistry;
    }

    /**
     * Diagnoses one failed step.
     *
     * @param request the failed step with its KeY results
     * @return the diagnosis, or a message why there is none
     */
    public DiagnosisResponse diagnose(StepRequest request) {
        List<ProofResult> results = request.proofResults() == null ? List.of() : request.proofResults();
        List<ProofResult> failed = results.stream().filter(r -> r.status() == ProofStatus.FAILED).toList();
        List<ProofResult> errors = results.stream().filter(r -> r.status() == ProofStatus.ERROR).toList();

        if (failed.isEmpty() && !errors.isEmpty()) {
            return new DiagnosisResponse(request.statementName(), toolError(errors.get(0)), null, false);
        }
        if (failed.isEmpty()) {
            boolean hasChildren = request.statementType() != StatementType.STATEMENT
                && request.statementType() != StatementType.SKIP;
            return new DiagnosisResponse(request.statementName(), null, hasChildren ? CHILD_FAILED : NOT_VERIFIED, false);
        }

        LLMQueryDto query = new LLMQueryDto(
            List.of(new LLMQueryDto.LLMQueryInput(DiagnosisPromptBuilder.build(request), "user")),
            request.model(),
            request.provider()
        );
        LLMResponse answer = llmRegistry.getClient(request.provider()).sendQuery(query);

        DiagnosisValidator.Outcome outcome = validator.validate(answer.text(), request);
        if (outcome.diagnosis() == null) {
            LOGGER.info(String.format("Diagnoser for step '%s': answer rejected (%s)", request.statementName(), outcome.problem()));
            return new DiagnosisResponse(request.statementName(), null, NO_USABLE_DIAGNOSIS, true);
        }
        LOGGER.info(String.format("Diagnoser for step '%s': %s, culprit %s", request.statementName(),
            outcome.diagnosis().category(), outcome.diagnosis().culprit()));
        return new DiagnosisResponse(request.statementName(), outcome.diagnosis(), null, true);
    }

    /** KeY could not run at all: there is no proof attempt an LLM could explain. */
    private static Diagnosis toolError(ProofResult error) {
        String reason = error.errorMessage() == null ? "KeY could not be run." : error.errorMessage();
        return new Diagnosis(
            "KeY could not check this step: " + reason,
            FailureCategory.TOOL_ERROR,
            Culprit.UNKNOWN,
            null,
            "This is not a statement about your program. KeY did not get far enough to try a proof, for example because "
                + "the generated proof problem could not be loaded.",
            null,
            "Check the conditions for unsupported syntax or missing predicates, then verify again.",
            Confidence.HIGH
        );
    }
}
