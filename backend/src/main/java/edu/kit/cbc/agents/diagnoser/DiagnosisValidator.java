package edu.kit.cbc.agents.diagnoser;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import edu.kit.cbc.agents.LlmJson;
import edu.kit.cbc.agents.StepRequest;
import java.util.Locale;

/**
 * Checks the Diagnoser's raw LLM answer against the expected format (F01) and builds a {@link Diagnosis}.
 */
public final class DiagnosisValidator {

    private static final int MAX_SUMMARY = 300;
    private static final int MAX_EXPLANATION = 1200;
    private static final int MAX_SHORT_TEXT = 400;

    private final ObjectMapper mapper = new ObjectMapper();

    /**
     * Result of validating one answer: either a diagnosis or the reason it was rejected.
     *
     * @param diagnosis the diagnosis, or null if rejected
     * @param problem why the answer was rejected, or null
     */
    public record Outcome(Diagnosis diagnosis, String problem) {

        static Outcome rejected(String problem) {
            return new Outcome(null, problem);
        }
    }

    /**
     * Validates the LLM answer for the given step.
     *
     * @param llmAnswer raw text returned by the LLM
     * @param request the step that was diagnosed
     * @return the diagnosis or the reason for rejecting it
     */
    public Outcome validate(String llmAnswer, StepRequest request) {
        JsonNode answer;
        try {
            answer = mapper.readTree(LlmJson.extractObject(llmAnswer));
        } catch (JsonProcessingException | IllegalArgumentException e) {
            return Outcome.rejected("The AI answer was not valid JSON.");
        }

        String summary = text(answer, "summary", MAX_SUMMARY);
        String explanation = text(answer, "explanation", MAX_EXPLANATION);
        if (summary == null || explanation == null) {
            return Outcome.rejected("The AI answer has no summary or explanation.");
        }

        FailureCategory category = enumValue(FailureCategory.class, answer.path("category").asText(""));
        if (category == null || category == FailureCategory.TOOL_ERROR) {
            // TOOL_ERROR is only set by WebCorC itself, from KeY's result.
            return Outcome.rejected("The AI answer has an unknown category.");
        }

        Culprit culprit = Culprit.fromName(answer.path("culprit").asText(""));
        if (culprit == null || !Culprit.applicableTo(request.statementType()).contains(culprit)) {
            return Outcome.rejected("The AI answer names a part that does not exist on this step.");
        }
        Integer culpritIndex = null;
        if (culprit == Culprit.GUARD && answer.path("culpritIndex").canConvertToInt()) {
            int index = answer.path("culpritIndex").asInt();
            if (request.guards() != null && index >= 0 && index < request.guards().size()) {
                culpritIndex = index;
            }
        }

        Confidence confidence = enumValue(Confidence.class, answer.path("confidence").asText(""));
        return new Outcome(new Diagnosis(
            summary,
            category,
            culprit,
            culpritIndex,
            explanation,
            text(answer, "example", MAX_SHORT_TEXT),
            text(answer, "nextStep", MAX_SHORT_TEXT),
            confidence == null ? Confidence.LOW : confidence
        ), null);
    }

    /** Reads a text field; blank, missing or "null" text becomes null. Long text is shortened. */
    private static String text(JsonNode answer, String field, int maxLength) {
        JsonNode node = answer.path(field);
        if (!node.isTextual()) {
            return null;
        }
        String value = node.asText().strip();
        if (value.isEmpty() || value.equalsIgnoreCase("null")) {
            return null;
        }
        return value.length() <= maxLength ? value : value.substring(0, maxLength) + " ...";
    }

    private static <E extends Enum<E>> E enumValue(Class<E> type, String name) {
        try {
            return Enum.valueOf(type, name.strip().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
