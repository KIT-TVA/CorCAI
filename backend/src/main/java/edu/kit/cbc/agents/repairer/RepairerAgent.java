package edu.kit.cbc.agents.repairer;

import edu.kit.cbc.agents.StepRequest;
import edu.kit.cbc.editor.llm.LLMClientRegistry;
import edu.kit.cbc.editor.llm.LLMQueryDto;
import edu.kit.cbc.editor.llm.LLMResponse;
import jakarta.inject.Singleton;
import java.util.Comparator;
import java.util.List;
import java.util.logging.Logger;

/**
 * Repairer agent (F012): suggests small changes to one failed refinement step.
 * It never applies anything. Proposals are returned for the user to approve.
 */
@Singleton
public class RepairerAgent {

    private static final Logger LOGGER = Logger.getGlobal();
    private static final String NOTHING_TO_REPAIR =
        "This kind of step has nothing an agent may change. Only its pre- and postcondition matter, "
            + "and those belong to the specification.";
    private static final String NO_USABLE_PROPOSAL =
        "The AI did not return a usable repair. Try again or choose another model.";

    static final String ALL_FAILED =
        "KeY could not prove any of the proposed changes. The problem is probably not this step's code: check whether "
            + "the precondition or postcondition was changed by mistake, because the postcondition may not be reachable "
            + "from the precondition.";
    static final String SPECIFICATION_PROBLEM =
        "The AI found no change to this step that can work. Check the precondition and postcondition: the "
            + "postcondition may not be reachable from the precondition, for example after a change by mistake.";

    private final LLMClientRegistry llmRegistry;
    private final ProposalPreChecker preChecker;
    private final RepairProposalValidator validator = new RepairProposalValidator();

    public RepairerAgent(LLMClientRegistry llmRegistry, ProposalPreChecker preChecker) {
        this.llmRegistry = llmRegistry;
        this.preChecker = preChecker;
    }

    /**
     * Asks the LLM for repairs of one failed step and returns only the proposals that pass validation.
     *
     * @param request the failed step
     * @return validated proposals and rejected ones with reasons
     */
    public RepairResponse repair(StepRequest request) {
        List<RepairableField> allowed = RepairableField.allowedFor(request.statementType());
        if (allowed.isEmpty()) {
            return new RepairResponse(request.statementName(), List.of(), List.of(), NOTHING_TO_REPAIR, null, true);
        }

        String prompt = RepairPromptBuilder.build(request, allowed);
        LLMQueryDto query = new LLMQueryDto(
            List.of(new LLMQueryDto.LLMQueryInput(prompt, "user")),
            request.model(),
            request.provider()
        );
        LLMResponse answer = llmRegistry.getClient(request.provider()).sendQuery(query);

        RepairProposalValidator.Outcome outcome = validator.validate(answer.text(), request);

        // Check every proposal with KeY, then rank: proven first, KeY-rejected last (F07, F08).
        // The sort is stable, so the AI's own order is kept within each group.
        List<RepairProposal> ranked = outcome.accepted().stream()
            .map(proposal -> proposal.withPreCheck(preChecker.check(request, proposal)))
            .sorted(Comparator.comparing(proposal -> proposal.keyPreCheck().status()))
            .toList();
        LOGGER.info(String.format("Repairer for step '%s': %d proposal(s) accepted (%d proven by KeY), %d rejected",
            request.statementName(), ranked.size(), countProven(ranked), outcome.rejected().size()));

        String message = null;
        boolean allRejectedByKey = !ranked.isEmpty()
            && ranked.stream().allMatch(p -> p.keyPreCheck().status() == PreCheckStatus.FAILED);
        if (allRejectedByKey) {
            // KeY rejected every change to this step's own parts: strong hint that the pre/postcondition is the problem.
            message = ALL_FAILED;
        } else if (ranked.isEmpty()) {
            message = outcome.specificationProblem() != null ? SPECIFICATION_PROBLEM : NO_USABLE_PROPOSAL;
        }
        return new RepairResponse(request.statementName(), ranked, outcome.rejected(), message,
            outcome.specificationProblem(), true);
    }

    private static long countProven(List<RepairProposal> proposals) {
        return proposals.stream().filter(p -> p.keyPreCheck().status() == PreCheckStatus.PROVEN).count();
    }
}
