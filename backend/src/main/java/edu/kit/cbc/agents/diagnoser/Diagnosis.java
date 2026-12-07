package edu.kit.cbc.agents.diagnoser;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.micronaut.serde.annotation.Serdeable;

/**
 * Explanation of a failed proof attempt (F011). It describes the problem only and proposes no change.
 *
 * @param summary one-sentence summary
 * @param category real error, prover limitation, tool error or unclear
 * @param culprit the part of the step that is most likely wrong
 * @param culpritIndex guard index if the culprit is a selection guard, otherwise null
 * @param explanation a few sentences in plain language
 * @param example concrete values that show the problem, or null
 * @param nextStep what the user could do next, without code
 * @param confidence how sure the explanation is
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record Diagnosis(
    String summary,
    FailureCategory category,
    Culprit culprit,
    Integer culpritIndex,
    String explanation,
    String example,
    String nextStep,
    Confidence confidence
) {
}
