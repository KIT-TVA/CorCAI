package edu.kit.cbc.common.corc.proof;

import io.micronaut.serde.annotation.Serdeable;

/**
 * The kind of check that a KeY proof attempt was trying to establish.
 */
@Serdeable
public enum ProofObligation {
    /** Assignment: {pre} statement {post}. */
    STATEMENT_CORRECTNESS,
    /** Skip: pre implies post. */
    PRE_IMPLIES_POST,
    /** Selection: pre implies the disjunction of all guards. */
    PRE_IMPLIES_GUARDS,
    /** Repetition: the variant decreases and is bounded. */
    VARIANT_TERMINATION,
    /** Repetition: pre implies the invariant. */
    PRE_IMPLIES_INVARIANT,
    /** Repetition: invariant and not guard implies post. */
    INVARIANT_AND_NOT_GUARD_IMPLIES_POST
}
