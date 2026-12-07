package edu.kit.cbc.agents.diagnoser;

import edu.kit.cbc.agents.repairer.RepairableField;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import io.micronaut.serde.annotation.Serdeable;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * The part of a step that most likely causes a failed proof.
 * Unlike the Repairer, the Diagnoser may name the specification: it only explains and changes nothing.
 */
@Serdeable
public enum Culprit {
    /** Code of an assignment. */
    PROGRAM_STATEMENT,
    /** Intermediate condition of a composition. */
    INTERMEDIATE_CONDITION,
    /** A guard of a selection. */
    GUARD,
    /** Guard of a loop. */
    LOOP_GUARD,
    /** Invariant of a loop. */
    INVARIANT,
    /** Variant of a loop. */
    VARIANT,
    /** The precondition is too weak for this step. */
    PRECONDITION,
    /** The postcondition cannot be reached. */
    POSTCONDITION,
    /** Not clear which part is wrong. */
    UNKNOWN;

    /**
     * Culprits that make sense for a kind of step: its own fields plus its pre- and postcondition.
     *
     * @param type the kind of step
     * @return the possible culprits
     */
    public static List<Culprit> applicableTo(StatementType type) {
        List<Culprit> culprits = new ArrayList<>();
        for (RepairableField field : RepairableField.allowedFor(type)) {
            culprits.add(valueOf(field.name()));
        }
        culprits.addAll(List.of(PRECONDITION, POSTCONDITION, UNKNOWN));
        return culprits;
    }

    /**
     * Reads a culprit name as written by the LLM.
     *
     * @param name the name, case-insensitive
     * @return the culprit, or null if unknown
     */
    public static Culprit fromName(String name) {
        try {
            return name == null ? null : valueOf(name.strip().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
