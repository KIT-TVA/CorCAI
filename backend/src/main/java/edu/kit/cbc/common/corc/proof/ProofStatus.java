package edu.kit.cbc.common.corc.proof;

import io.micronaut.serde.annotation.Serdeable;

/**
 * Outcome of a single KeY proof attempt.
 */
@Serdeable
public enum ProofStatus {
    /** KeY closed every goal of the proof obligation. */
    PROVEN,
    /** KeY finished, but at least one goal is still open. */
    FAILED,
    /** KeY could not be run, e.g. the generated problem file could not be loaded. */
    ERROR
}
