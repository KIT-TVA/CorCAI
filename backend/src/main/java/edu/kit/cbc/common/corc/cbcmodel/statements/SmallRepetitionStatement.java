package edu.kit.cbc.common.corc.cbcmodel.statements;

import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.parsing.condition.ConditionPrinter;
import edu.kit.cbc.common.corc.proof.KeYProofGenerator;
import edu.kit.cbc.common.corc.proof.ProofContext;
import edu.kit.cbc.common.corc.proof.ProofObligation;
import java.util.List;
import lombok.Getter;
import lombok.Setter;

@Getter
@Setter
public class SmallRepetitionStatement extends AbstractStatement {

    private AbstractStatement loopStatement;
    private Condition variant;
    private Condition invariant;
    private Condition guard;
    private boolean isVariantProven;
    private boolean isPreProven;
    private boolean isPostProven;

    @Override
    public boolean prove(ProofContext proofContext) {
        isProven = false;
        isVariantProven = false;
        isPreProven = false;
        isPostProven = false;
        Condition bodyEntry = Condition.fromListToConditionAnd(List.of(invariant, guard));
        if (!proveChild(loopStatement, bodyEntry, invariant, proofContext)) {
            proofContext.getLogger().accept("Proving the loop body of " + getName() + " failed");
            return false;
        }
        KeYProofGenerator proofGenerator = new KeYProofGenerator(proofContext);
        isVariantProven = recordProofResult(proofGenerator.generateVariantProof(variant, invariant, guard, this)
            .execute(ProofObligation.VARIANT_TERMINATION));
        isPreProven = recordProofResult(proofGenerator.generateContractLink(getPreCondition(), invariant, this)
            .execute(ProofObligation.PRE_IMPLIES_INVARIANT));
        Condition loopExit = Condition.fromListToConditionAnd(List.of(invariant, Condition.not(guard)));
        isPostProven = recordProofResult(proofGenerator.generateContractLink(loopExit, getPostCondition(), this)
            .execute(ProofObligation.INVARIANT_AND_NOT_GUARD_IMPLIES_POST));
        if (!isVariantProven || !isPreProven || !isPostProven) {
            proofContext.getLogger().accept("Loop variant or invariant obligations remain open in " + getName());
            return false;
        }

        this.isProven = true;
        return true;
    }

    @Override
    public String generateCode() {
        final String whilePattern = """
            while (%s) {
                %s
            }
            
            """;

        return String.format(whilePattern, ConditionPrinter.print(guard.getParsedCondition()), loopStatement.generateCode());
    }

    @Override
    public String generateCodeForProof() {
        // Used only for a variant proof after VariantBody checks the nested loops' frame.
        return "";
    }
}
