package edu.kit.cbc.agents.diagnoser;

import io.micronaut.serde.annotation.Serdeable;

/**
 * Why a proof attempt failed (F011: distinguish errors from prover limitations).
 */
@Serdeable
public enum FailureCategory {
    /** The step is really wrong: some state satisfies the assumptions but breaks the check. */
    ERROR_IN_STEP,
    /** The step looks correct, but KeY could not prove it (e.g. non-linear arithmetic, quantifiers). */
    PROVER_LIMITATION,
    /** KeY could not be run at all, so there is no proof attempt to explain. */
    TOOL_ERROR,
    /** The cause is not clear. */
    UNCLEAR
}
