package edu.kit.cbc.agents.repairer;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.micronaut.serde.annotation.Serdeable;
import java.util.List;

/**
 * Result of the Repairer. All content is AI-generated and not verified by KeY.
 *
 * @param statementName the step the proposals are for
 * @param proposals validated suggestions, best first
 * @param rejected suggestions that failed validation, with reasons
 * @param message note for the user when there are no usable proposals, otherwise null
 * @param specificationProblem the AI's explanation why no change to this step can work because the pre- or
 *                             postcondition is the problem, or null
 * @param aiGenerated always true, so clients can label the content as AI output (N30)
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RepairResponse(
    String statementName,
    List<RepairProposal> proposals,
    List<RejectedProposal> rejected,
    String message,
    String specificationProblem,
    boolean aiGenerated
) {
}
