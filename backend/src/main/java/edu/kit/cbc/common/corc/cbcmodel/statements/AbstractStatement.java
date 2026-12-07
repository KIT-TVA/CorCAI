package edu.kit.cbc.common.corc.cbcmodel.statements;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.annotation.JsonSubTypes;
import com.fasterxml.jackson.annotation.JsonTypeInfo;
import edu.kit.cbc.common.corc.cbcmodel.CbCFormula;
import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.cbcmodel.StatementType;
import edu.kit.cbc.common.corc.codegeneration.Generatable;
import edu.kit.cbc.common.corc.proof.KeYProofGenerator;
import edu.kit.cbc.common.corc.proof.ProofContext;
import edu.kit.cbc.common.corc.proof.ProofResult;
import edu.kit.cbc.common.corc.proof.ProofStatus;
import io.micronaut.serde.annotation.Serdeable;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

@Getter
@Setter
@AllArgsConstructor
@NoArgsConstructor
@Serdeable
@JsonTypeInfo(use = JsonTypeInfo.Id.NAME, include = JsonTypeInfo.As.PROPERTY, property = "type")
@JsonSubTypes({
    @JsonSubTypes.Type(value = Statement.class, name = "STATEMENT"),
    @JsonSubTypes.Type(value = CompositionStatement.class, name = "COMPOSITION"),
    @JsonSubTypes.Type(value = ReturnStatement.class, name = "RETURN"),
    @JsonSubTypes.Type(value = SelectionStatement.class, name = "SELECTION"),
    @JsonSubTypes.Type(value = SkipStatement.class, name = "SKIP"),
    @JsonSubTypes.Type(value = SmallRepetitionStatement.class, name = "REPETITION")
})
public abstract class AbstractStatement implements Generatable {

    private String name;
    private StatementType type;
    private Condition preCondition;
    private Condition postCondition;

    /*
     * WARNING: Jackson will interpret this value as "proven" because the
     * preprocessor automatically removes the "is"
     * from the getters name -> "isProven" will be proven. The input JSON must
     * contain proven= instead of isProven.
     * Therefore this annotation is important, as it disables this feature. (I spent
     * hours finding this bug ~ Markus)
     */
    @JsonProperty(value = "isProven", required = true)
    protected boolean isProven;

    /*
     * KeY results for this node's own checks from the last verification.
     * Children keep their own results. Checks skipped because they were already proven are not listed.
     * Read-only in JSON: results sent back by a client are ignored, so stale results never mix with new ones.
     */
    @JsonInclude(JsonInclude.Include.NON_EMPTY)
    @JsonProperty(access = JsonProperty.Access.READ_ONLY)
    private List<ProofResult> proofResults = new ArrayList<>();

    /** Check the child's implementation and its entry and exit obligations at this refinement slot. */
    protected boolean proveChild(AbstractStatement child, Condition entry, Condition exit, ProofContext context) {
        if (child == null) {
            context.getLogger().accept("Missing refinement in " + name);
            return false;
        }
        if (!child.prove(context)) {
            return false;
        }
        KeYProofGenerator generator = new KeYProofGenerator(context);
        boolean entryProven = entry.hasSameConjuncts(child.preCondition)
            || generator.generateContractLink(entry, child.preCondition, this).execute();
        boolean exitProven = child.postCondition.hasSameConjuncts(exit)
            || generator.generateContractLink(child.postCondition, exit, this).execute();
        if (!entryProven || !exitProven) {
            context.getLogger().accept("The contract of " + child.name + " does not establish its refinement in " + name);
        }
        return entryProven && exitProven;
    }

    public abstract boolean prove(ProofContext proofContext);

    /**
     * Stores a KeY result on this node.
     *
     * @param result the KeY result to store
     * @return true if the check was proven
     */
    protected boolean recordProofResult(ProofResult result) {
        if (this.proofResults == null) {
            this.proofResults = new ArrayList<>();
        }
        this.proofResults.add(result);
        return result.status() == ProofStatus.PROVEN;
    }

}
