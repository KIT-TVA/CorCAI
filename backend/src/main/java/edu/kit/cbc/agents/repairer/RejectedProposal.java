package edu.kit.cbc.agents.repairer;

import io.micronaut.serde.annotation.Serdeable;

/**
 * A suggestion from the AI that failed validation and is therefore not offered to the user.
 *
 * @param field the field name as written by the AI
 * @param newValue the proposed text as written by the AI
 * @param reason why the suggestion was rejected
 */
@Serdeable
public record RejectedProposal(String field, String newValue, String reason) {
}
