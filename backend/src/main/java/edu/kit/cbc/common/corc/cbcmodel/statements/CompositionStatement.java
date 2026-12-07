package edu.kit.cbc.common.corc.cbcmodel.statements;

import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.proof.ProofContext;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

@Getter
@Setter
@AllArgsConstructor
@NoArgsConstructor
public class CompositionStatement extends AbstractStatement {

    private AbstractStatement firstStatement;
    private AbstractStatement secondStatement;
    private Condition intermediateCondition;

    @Override
    public boolean prove(ProofContext proofContext) {
        boolean firstProve = proveChild(firstStatement, getPreCondition(), intermediateCondition, proofContext);
        boolean secondProve = proveChild(secondStatement, intermediateCondition, getPostCondition(), proofContext);

        if (!firstProve) {
            proofContext.getLogger().accept("ERROR: The statement " + this.getName() + " could not be proven due to it's first "
                + "statement!");
        }

        if (!secondProve) {
            proofContext.getLogger().accept("ERROR: The statement " + this.getName() + " could not be proven due to it's second "
                + "statement!");
        }

        this.isProven = firstProve && secondProve;

        return firstProve && secondProve;
    }

    @Override
    public String generateCode() {
        return firstStatement.generateCode() + "\n" +  secondStatement.generateCode();
    }

    @Override
    public String generateCodeForProof() {
        return firstStatement.generateCodeForProof() + "\n" +  secondStatement.generateCodeForProof();
    }
}
