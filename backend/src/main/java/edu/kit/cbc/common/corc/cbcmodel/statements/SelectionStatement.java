package edu.kit.cbc.common.corc.cbcmodel.statements;

import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.parsing.condition.ConditionPrinter;
import edu.kit.cbc.common.corc.proof.KeYProof;
import edu.kit.cbc.common.corc.proof.KeYProofGenerator;
import edu.kit.cbc.common.corc.proof.ProofContext;
import edu.kit.cbc.common.corc.proof.ProofObligation;
import java.util.List;
import lombok.Getter;
import lombok.Setter;

@Getter
@Setter
public class SelectionStatement extends AbstractStatement {
    private List<Condition> guards;
    private List<AbstractStatement> commands;
    private boolean isPreProven;

    @Override
    public boolean prove(ProofContext proofContext) {
        this.isProven = false;
        this.isPreProven = false;
        if (guards == null || guards.isEmpty() || commands == null || guards.size() != commands.size()) {
            proofContext.getLogger().accept("Each guard requires a branch in " + getName());
            return false;
        }
        boolean branchesProven = true;
        for (int i = 0; i < guards.size(); i++) {
            Condition entry = Condition.fromListToConditionAnd(List.of(getPreCondition(), guards.get(i)));
            branchesProven &= proveChild(commands.get(i), entry, getPostCondition(), proofContext);
        }

        List<Condition> renamedGuards = this.getGuards().stream()
            .map(guard -> guard.rename(proofContext.getCbCFormula().getRenamings()))
            .toList();

        Condition joinedGuards = Condition.fromListToConditionOr(renamedGuards);

        KeYProofGenerator generator = new KeYProofGenerator(proofContext);
        KeYProof proof = generator.generateImplicationProof(
            this.getPreCondition().rename(proofContext.getCbCFormula().getRenamings()),
            joinedGuards,
            this
        );

        this.isPreProven = recordProofResult(proof.execute(ProofObligation.PRE_IMPLIES_GUARDS));

        if (!this.isPreProven) {
            proofContext.getLogger().accept("ERROR: P => G | G | G could not be proven for statement \"" + this.getName() + "\"");
        }

        this.isProven = branchesProven && this.isPreProven;

        return this.isProven;
    }

    @Override
    public String generateCode() {
        StringBuilder ifBuilder = new StringBuilder();

        for (int i = 0; i < this.getGuards().size(); i++) {
            if (i > 0) {
                ifBuilder.append("else if (");
            } else {
                ifBuilder.append("if (");
            }
            ifBuilder.append(ConditionPrinter.print(this.guards.get(i).getParsedCondition()));
            ifBuilder.append(") {\n");
            ifBuilder.append(this.commands.get(i).generateCode());
            ifBuilder.append("}\n");
        }

        return ifBuilder.toString();
    }

    @Override
    public String generateCodeForProof() {

        StringBuilder ifBuilder = new StringBuilder();

        for (int i = 0; i < this.getGuards().size(); i++) {
            if (i > 0) {
                ifBuilder.append("else if (");
            } else {
                ifBuilder.append("if (");
            }
            ifBuilder.append(ConditionPrinter.print(this.guards.get(i).getParsedCondition()));
            ifBuilder.append(") {\n");
            ifBuilder.append(this.commands.get(i).generateCodeForProof());
            ifBuilder.append("}\n");
        }

        return ifBuilder.toString();
    }
}
