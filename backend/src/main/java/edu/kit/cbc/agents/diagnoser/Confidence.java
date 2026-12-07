package edu.kit.cbc.agents.diagnoser;

import io.micronaut.serde.annotation.Serdeable;

/**
 * How sure the Diagnoser is about its explanation.
 */
@Serdeable
public enum Confidence {
    /** The explanation is backed by a concrete example. */
    HIGH,
    /** Plausible, but not fully checked. */
    MEDIUM,
    /** A guess. */
    LOW
}
