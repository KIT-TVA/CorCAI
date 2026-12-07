package edu.kit.cbc.common.corc.proof;

import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.cbcmodel.statements.AbstractStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.CompositionStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.SelectionStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.SkipStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.SmallRepetitionStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.Statement;
import edu.kit.cbc.common.corc.parsing.parser.ast.ArrayAcessTree;
import edu.kit.cbc.common.corc.parsing.parser.ast.AstWalker;
import edu.kit.cbc.common.corc.parsing.parser.ast.CallTree;
import edu.kit.cbc.common.corc.parsing.parser.ast.IdentTree;
import edu.kit.cbc.common.corc.parsing.parser.ast.LengthTree;
import edu.kit.cbc.common.corc.parsing.parser.ast.Tree;
import edu.kit.cbc.common.corc.parsing.program.ast.AssignTree;
import edu.kit.cbc.common.corc.parsing.program.ast.BlockTree;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/** Determine whether the frame rule applies to nested loops in a variant-decrease proof. */
final class VariantBody {
    // All array elements share a location here, since distinct references may alias.
    private static final String ARRAY_CONTENTS = "[]";
    private final Set<String> reads = new HashSet<>();
    private final Set<String> nestedWrites = new HashSet<>();
    private boolean unknownEffect;

    static String generate(AbstractStatement body, Condition variant) {
        VariantBody frame = new VariantBody();
        frame.expression(variant.getParsedCondition(), false);
        frame.visit(body, false);
        // Each nested loop has its own body, invariant and termination obligations. Its execution
        // can be omitted from this calculation only if it cannot affect any value observed by it.
        if (!frame.unknownEffect && Collections.disjoint(frame.reads, frame.nestedWrites)) {
            return body.generateCodeForProof();
        }
        return body.generateCode();
    }

    private void visit(AbstractStatement node, boolean nested) {
        switch (node) {
            case CompositionStatement comp -> {
                visit(comp.getFirstStatement(), nested);
                visit(comp.getSecondStatement(), nested);
            }
            case SelectionStatement selection -> {
                selection.getGuards().forEach(guard -> expression(guard.getParsedCondition(), nested));
                selection.getCommands().forEach(child -> visit(child, nested));
            }
            case SmallRepetitionStatement loop -> {
                expression(loop.getGuard().getParsedCondition(), true);
                visit(loop.getLoopStatement(), true);
            }
            case Statement statement -> {
                BlockTree block = (BlockTree) statement.getProgramTree();
                for (var instruction : block.statements()) {
                    if (instruction instanceof AssignTree assignment) {
                        if (nested && assignment.name() instanceof IdentTree variable) {
                            nestedWrites.add(variable.name());
                        } else if (assignment.name() instanceof ArrayAcessTree array) {
                            if (nested) {
                                nestedWrites.add(ARRAY_CONTENTS);
                            }
                            expression(array, nested);
                        }
                        expression(assignment.expr(), nested);
                    } else {
                        unknownEffect = true;
                    }
                }
            }
            case SkipStatement skip -> {}
            default -> unknownEffect = true;
        }
    }

    private void expression(Tree expression, boolean nested) {
        AstWalker.walk(expression, term -> {
            if (term instanceof CallTree || term instanceof IdentTree id && id.name().contains(".")) {
                unknownEffect = true;
            } else if (!nested) {
                if (term instanceof IdentTree id) {
                    reads.add(id.name());
                } else if (term instanceof LengthTree length) {
                    reads.add(length.variable());
                } else if (term instanceof ArrayAcessTree) {
                    reads.add(ARRAY_CONTENTS);
                }
            }
        });
    }
}
