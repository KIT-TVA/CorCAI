package edu.kit.cbc.agents.repairer;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.micronaut.serde.annotation.Serdeable;

/**
 * One validated repair suggestion. It is only a proposal: nothing is applied until the user approves it.
 *
 * @param field the field to change
 * @param index guard index for {@link RepairableField#GUARD}, otherwise null
 * @param oldValue current text of the field
 * @param newValue proposed text of the field
 * @param reason short explanation written by the AI
 * @param keyPreCheck KeY's verdict before approval, or null if no pre-check was run
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RepairProposal(
    RepairableField field,
    Integer index,
    String oldValue,
    String newValue,
    String reason,
    KeyPreCheck keyPreCheck
) {

    public RepairProposal withPreCheck(KeyPreCheck preCheck) {
        return new RepairProposal(field, index, oldValue, newValue, reason, preCheck);
    }
}
