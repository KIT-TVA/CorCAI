package edu.kit.cbc.agents.diagnoser;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.micronaut.serde.annotation.Serdeable;

/**
 * Result of the Diagnoser.
 *
 * @param statementName the step that was diagnosed
 * @param diagnosis the diagnosis, or null if none could be made (see message)
 * @param message note for the user when there is no diagnosis, otherwise null
 * @param aiGenerated true if an LLM wrote the diagnosis; false if WebCorC derived it directly from KeY's result
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record DiagnosisResponse(
    String statementName,
    Diagnosis diagnosis,
    String message,
    boolean aiGenerated
) {
}
