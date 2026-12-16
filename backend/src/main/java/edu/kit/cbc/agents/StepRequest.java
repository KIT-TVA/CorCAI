package edu.kit.cbc.agents;

import edu.kit.cbc.agents.repairer.RepairableField;
import edu.kit.cbc.common.corc.cbcmodel.JavaVariable;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import edu.kit.cbc.common.corc.proof.ProofResult;
import edu.kit.cbc.editor.llm.LLMProvider;
import io.micronaut.serde.annotation.Serdeable;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.List;

/**
 * Input of the agents (Diagnoser, Repairer): one failed refinement step, the declared variables and KeY's results for it.
 * Conditions and code are the raw texts shown in the editor.
 *
 * @param provider LLM provider to ask
 * @param model model id of that provider
 * @param statementName name of the step, used in messages
 * @param statementType kind of refinement step
 * @param preCondition precondition of the step (read-only for the Repairer)
 * @param postCondition postcondition of the step (read-only for the Repairer)
 * @param programStatement code of an assignment step
 * @param intermediateCondition intermediate condition of a composition
 * @param guards guards of a selection
 * @param loopGuard guard of a repetition
 * @param invariant invariant of a repetition
 * @param variant variant of a repetition
 * @param javaVariables declared variables, e.g. "int i"
 * @param globalConditions global conditions of the diagram (read-only for the Repairer)
 * @param proofResults KeY results of the last verification of this step
 * @param diagnosis optional Diagnoser result (plain text) that the Repairer can use, otherwise null
 * @param projectId optional project id, so KeY checks can load the project's predicate files
 */
@Serdeable
public record StepRequest(
    @NotNull LLMProvider provider,
    @NotBlank String model,
    @Size(max = 200) String statementName,
    @NotNull StatementType statementType,
    @Size(max = MAX_TEXT) String preCondition,
    @Size(max = MAX_TEXT) String postCondition,
    @Size(max = MAX_TEXT) String programStatement,
    @Size(max = MAX_TEXT) String intermediateCondition,
    @Size(max = 20) List<@Size(max = MAX_TEXT) String> guards,
    @Size(max = MAX_TEXT) String loopGuard,
    @Size(max = MAX_TEXT) String invariant,
    @Size(max = MAX_TEXT) String variant,
    @Size(max = 100) List<JavaVariable> javaVariables,
    @Size(max = 50) List<@Size(max = MAX_TEXT) String> globalConditions,
    @Size(max = 10) List<ProofResult> proofResults,
    @Size(max = MAX_TEXT) String diagnosis,
    @Size(max = 100) String projectId
) {
    /** Upper bound for a single condition or code text, keeps prompts small. */
    public static final int MAX_TEXT = 2000;

    /**
     * Current value of a changeable field.
     *
     * @param field the field
     * @param index guard index, only used for {@link RepairableField#GUARD}
     * @return the current text, or null if the step has no such value
     */
    public String currentValue(RepairableField field, Integer index) {
        return switch (field) {
            case PROGRAM_STATEMENT -> programStatement;
            case INTERMEDIATE_CONDITION -> intermediateCondition;
            case GUARD -> guards != null && index != null && index >= 0 && index < guards.size() ? guards.get(index) : null;
            case LOOP_GUARD -> loopGuard;
            case INVARIANT -> invariant;
            case VARIANT -> variant;
        };
    }
}
