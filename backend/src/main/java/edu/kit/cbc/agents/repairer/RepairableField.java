package edu.kit.cbc.agents.repairer;

import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import io.micronaut.serde.annotation.Serdeable;
import java.util.List;
import java.util.Locale;

/**
 * A part of a refinement step that the Repairer may propose to change.
 * Pre- and postconditions are deliberately missing: they are shared with the parent step
 * and, at the top, form the user's specification, which agents must not change (F016).
 */
@Serdeable
public enum RepairableField {
    /** Code of an assignment statement. */
    PROGRAM_STATEMENT(false, "the program statement (Java assignments)"),
    /** Intermediate condition of a composition. */
    INTERMEDIATE_CONDITION(true, "the intermediate condition"),
    /** One guard of a selection, identified by its index. */
    GUARD(true, "a guard of the selection (give its index)"),
    /** Guard of a repetition. */
    LOOP_GUARD(true, "the loop guard"),
    /** Invariant of a repetition. */
    INVARIANT(true, "the loop invariant"),
    /** Variant (termination measure) of a repetition. */
    VARIANT(true, "the loop variant (an integer expression)");

    private final boolean condition;
    private final String description;

    RepairableField(boolean condition, String description) {
        this.condition = condition;
        this.description = description;
    }

    /**
     * Whether the field is written in condition syntax (otherwise it is program code).
     *
     * @return true for conditions and expressions, false for program statements
     */
    public boolean isCondition() {
        return condition;
    }

    public String getDescription() {
        return description;
    }

    /**
     * Lists the fields a repair may change for the given kind of step.
     *
     * @param type the kind of refinement step
     * @return the changeable fields; empty if nothing on this step may be changed
     */
    public static List<RepairableField> allowedFor(StatementType type) {
        if (type == null) {
            return List.of();
        }
        return switch (type) {
            case STATEMENT -> List.of(PROGRAM_STATEMENT);
            case COMPOSITION -> List.of(INTERMEDIATE_CONDITION);
            case SELECTION -> List.of(GUARD);
            case REPETITION -> List.of(LOOP_GUARD, INVARIANT, VARIANT);
            default -> List.of();
        };
    }

    /**
     * Reads a field name as written by the LLM.
     *
     * @param name the field name, case-insensitive
     * @return the field, or null if the name is unknown
     */
    public static RepairableField fromName(String name) {
        if (name == null) {
            return null;
        }
        try {
            return valueOf(name.strip().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
