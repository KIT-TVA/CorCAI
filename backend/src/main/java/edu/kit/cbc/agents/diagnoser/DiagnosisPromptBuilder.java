package edu.kit.cbc.agents.diagnoser;

import edu.kit.cbc.agents.StepPromptFormatter;
import edu.kit.cbc.agents.StepRequest;
import java.util.stream.Collectors;

/**
 * Builds the instruction for the Diagnoser LLM.
 */
public final class DiagnosisPromptBuilder {

    private static final String INSTRUCTIONS = """
        You are the Diagnoser agent of WebCorC, an editor for Correctness-by-Construction (CbC) programs.
        The verifier KeY could not prove one refinement step. Explain WHY, in plain language, for a student.

        Meaning of the failed checks:
        - statement_correctness: starting in any state where the precondition holds, after running the program statement \
        the postcondition must hold.
        - pre_implies_post: the precondition must imply the postcondition.
        - pre_implies_guards: whenever the precondition holds, at least one guard must be true.
        - variant_termination: the variant must decrease in every loop iteration and stay >= 0.
        - pre_implies_invariant: the precondition must imply the invariant.
        - invariant_and_not_guard_implies_post: when the loop stops (invariant holds, guard is false), \
        the postcondition must hold.
        KeY's unproven goals are written as 'assumptions ==> claims'. Empty claims mean KeY could not rule out \
        a state with these assumptions.

        Rules:
        - Do NOT suggest new code or new conditions. Only explain the problem. Another agent suggests repairs.
        - If possible, give a concrete example: values of the variables that satisfy the assumptions but break the \
        failed check. Check the example step by step. If you find none, use null.
        - category: ERROR_IN_STEP if the step is really wrong (an example exists), PROVER_LIMITATION if the step \
        looks correct but KeY could not prove it (e.g. non-linear arithmetic like i * i, quantifiers), UNCLEAR if \
        you are not sure.
        - culprit: the part that is most likely wrong, one of: %s. The precondition and postcondition are the \
        user's specification. Name PRECONDITION or POSTCONDITION only if NO choice of this step's own parts \
        could make the check pass; otherwise name the step's own part. For GUARD give culpritIndex, otherwise null.
        - Only state facts you have checked. Compute every value you mention and do not list cases you did not check.
        - summary: one sentence. explanation: at most 4 short sentences. nextStep: one sentence, no code.
        - confidence: HIGH (backed by a checked example), MEDIUM or LOW.
        - %s

        Answer with JSON only, no other text:
        {"summary": "...", "category": "...", "culprit": "...", "culpritIndex": null, "explanation": "...", \
        "example": "... or null", "nextStep": "...", "confidence": "..."}

        """;

    private DiagnosisPromptBuilder() {
    }

    /**
     * Builds the prompt for one failed step.
     *
     * @param request the failed step
     * @return the prompt text
     */
    public static String build(StepRequest request) {
        String culprits = Culprit.applicableTo(request.statementType()).stream()
            .map(Culprit::name)
            .collect(Collectors.joining(", "));
        return String.format(INSTRUCTIONS, culprits, StepPromptFormatter.DATA_NOTICE)
            + StepPromptFormatter.dataBlocks(request);
    }
}
