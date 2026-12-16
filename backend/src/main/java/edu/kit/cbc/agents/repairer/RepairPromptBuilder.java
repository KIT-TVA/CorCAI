package edu.kit.cbc.agents.repairer;

import edu.kit.cbc.agents.StepPromptFormatter;
import edu.kit.cbc.agents.StepRequest;
import java.util.List;
import java.util.stream.Collectors;

/**
 * Builds the instruction for the Repairer LLM.
 * Text from the user's diagram is placed inside clearly marked data blocks, separate from the instructions (N51).
 */
public final class RepairPromptBuilder {

    private static final String INSTRUCTIONS = """
        You are the Repairer agent of WebCorC, an editor for Correctness-by-Construction (CbC) programs.
        The verifier KeY could not prove one refinement step. Suggest small repairs so that KeY can prove it.

        Rules:
        - Each proposal changes exactly ONE field. Fields you may change for this step: %s.
        - Never change the precondition, the postcondition or the global conditions. They are the user's specification.
        - Keep each change as small as possible.
        - Use only the declared variables. Do not introduce new variables.
        - Program statements are Java assignments ending with ';'. No if, else, loops, return or braces.
        - Conditions use this syntax: == != < <= > >= && || ! ==> <=> + - * / %%, \\forall (int x; ...), \\exists (int x; ...).
        - Use lowercase true and false.
        - If a <diagnosis> is given, use it to target your repairs.
        - Give up to 3 proposals, best first. Each needs a short reason (one or two sentences, plain language).
        - Do not invent changes that cannot work. If NO change to the allowed fields can make the check pass, because \
        the postcondition cannot be reached from the precondition (for example, the pre- or postcondition was changed \
        by mistake), return no proposals and explain this in "specificationProblem" (one or two plain sentences). \
        Otherwise set "specificationProblem" to null.
        - %s

        Answer with JSON only, no other text:
        {"proposals": [{"field": "<FIELD>", "index": <guard index or null>, "newValue": "<new text>", "reason": "<why>"}], \
        "specificationProblem": null}

        """;

    private RepairPromptBuilder() {
    }

    /**
     * Builds the prompt for one failed step.
     *
     * @param request the failed step
     * @param allowedFields fields the LLM may change
     * @return the prompt text
     */
    public static String build(StepRequest request, List<RepairableField> allowedFields) {
        String fields = allowedFields.stream()
            .map(f -> f.name() + " (" + f.getDescription() + ")")
            .collect(Collectors.joining(", "));
        return String.format(INSTRUCTIONS, fields, StepPromptFormatter.DATA_NOTICE) + StepPromptFormatter.dataBlocks(request);
    }
}
