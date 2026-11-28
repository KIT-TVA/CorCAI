package edu.kit.cbc.agents.repairer;

import io.micronaut.serde.annotation.Serdeable;

/**
 * Outcome of running KeY on a proposal before the user approves it.
 * Ordered from most to least promising, which is also the ranking order of proposals.
 */
@Serdeable
public enum PreCheckStatus {
    /** KeY proved all checks of this step that could be run with the proposal. */
    PROVEN,
    /** The proposal could not be checked before approval (e.g. it needs child steps). */
    NOT_CHECKED,
    /** KeY could not be run or took too long. */
    ERROR,
    /** KeY could not prove at least one check with the proposal. */
    FAILED
}
