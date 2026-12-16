package edu.kit.cbc.agents.repairer;

import edu.kit.cbc.agents.StepRequest;
import edu.kit.cbc.common.corc.FileUtil;
import edu.kit.cbc.common.corc.cbcmodel.CbCFormula;
import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.cbcmodel.statements.AbstractStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.SelectionStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.SmallRepetitionStatement;
import edu.kit.cbc.common.corc.cbcmodel.statements.Statement;
import edu.kit.cbc.common.corc.proof.KeYProofGenerator;
import edu.kit.cbc.common.corc.proof.ProofContext;
import edu.kit.cbc.common.corc.proof.ProofObligation;
import edu.kit.cbc.common.corc.proof.ProofResult;
import edu.kit.cbc.common.corc.proof.ProofStatus;
import edu.kit.cbc.projects.files.controller.FilesController;
import io.micronaut.context.annotation.Value;
import io.micronaut.core.annotation.Nullable;
import jakarta.annotation.PreDestroy;
import jakarta.inject.Singleton;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.logging.Logger;

/**
 * Runs KeY on a repair proposal before the user sees it (F07), so that proposals KeY already rejects
 * can be marked and ranked last (F08). The proposal is applied to an in-memory copy of the step only;
 * the user's diagram is never changed here.
 *
 * <p>Only the step's own checks are run. Checks that need child steps (the loop body, the parts of a
 * composition) are not available here and happen when the user verifies after accepting.
 */
@Singleton
public class ProposalPreChecker {

    private static final Logger LOGGER = Logger.getGlobal();
    private static final String WHOLE_STEP =
        "KeY proved this step with the proposal. It is verified again after you accept.";
    private static final String OWN_CHECKS_ONLY =
        "KeY checked this step's own conditions. Child steps are verified when you verify after accepting.";
    private static final String NEEDS_LOOP_BODY =
        "The variant can only be checked together with the loop body. Verify after accepting.";
    private static final String NEEDS_CHILDREN =
        "An intermediate condition only affects the child steps. Verify after accepting.";

    private final long timeoutSeconds;
    private final FilesController filesController;
    private final ExecutorService executor = Executors.newCachedThreadPool(runnable -> {
        Thread thread = new Thread(runnable, "repair-precheck");
        thread.setDaemon(true);
        return thread;
    });

    /**
     * Creates the pre-checker.
     *
     * @param timeoutSeconds maximum time KeY may spend on one proposal
     * @param filesController access to project files, used to load predicate definitions; may be null in tests
     */
    public ProposalPreChecker(@Value("${agents.precheck.timeout-seconds:30}") long timeoutSeconds,
                              @Nullable FilesController filesController) {
        this.timeoutSeconds = timeoutSeconds;
        this.filesController = filesController;
    }

    /**
     * Checks one proposal with KeY.
     *
     * @param request the failed step
     * @param proposal the proposal to apply to a copy of the step
     * @return KeY's verdict
     */
    public KeyPreCheck check(StepRequest request, RepairProposal proposal) {
        if (proposal.field() == RepairableField.VARIANT) {
            return KeyPreCheck.notChecked(NEEDS_LOOP_BODY);
        }
        if (proposal.field() == RepairableField.INTERMEDIATE_CONDITION) {
            return KeyPreCheck.notChecked(NEEDS_CHILDREN);
        }

        Future<KeyPreCheck> run = executor.submit(() -> runKeY(request, proposal));
        try {
            return run.get(timeoutSeconds, TimeUnit.SECONDS);
        } catch (TimeoutException e) {
            run.cancel(true);
            return KeyPreCheck.error("KeY did not finish within " + timeoutSeconds + " seconds.");
        } catch (InterruptedException e) {
            run.cancel(true);
            Thread.currentThread().interrupt();
            return KeyPreCheck.error("The KeY check was cancelled.");
        } catch (ExecutionException e) {
            LOGGER.warning("Repair pre-check failed: " + e.getCause());
            return KeyPreCheck.error("KeY could not check this proposal.");
        }
    }

    @PreDestroy
    void shutdown() {
        executor.shutdownNow();
    }

    private KeyPreCheck runKeY(StepRequest request, RepairProposal proposal) throws IOException {
        Path proofFolder = Files.createTempDirectory("repair_precheck");
        List<Path> includeFiles = projectIncludeFiles(request.projectId());
        try {
            ProofContext context = ProofContext.builder()
                .cbCFormula(formulaFor(request))
                .proofFolder(proofFolder)
                .includeFiles(new ArrayList<>(includeFiles))
                .javaSrcFiles(new ArrayList<>())
                .existingProofFiles(new ArrayList<>())
                .logger(message -> {})
                .build();
            KeYProofGenerator generator = new KeYProofGenerator(context);
            return switch (proposal.field()) {
                case PROGRAM_STATEMENT -> summarize(checkStatement(request, proposal, generator), WHOLE_STEP);
                case GUARD -> summarize(checkSelection(request, proposal, generator), OWN_CHECKS_ONLY);
                case LOOP_GUARD, INVARIANT -> summarize(checkLoop(request, proposal, generator), OWN_CHECKS_ONLY);
                default -> KeyPreCheck.notChecked("Nothing could be checked before approval.");
            };
        } finally {
            FileUtil.deleteDirectory(proofFolder);
            if (!includeFiles.isEmpty()) {
                FileUtil.deleteDirectory(includeFiles.get(0).getParent());
            }
        }
    }

    /**
     * Loads the project's .key files from its include folder (e.g. predicate definitions such as partSort),
     * the same way a normal verification does. Without them KeY cannot load conditions that use predicates.
     */
    private List<Path> projectIncludeFiles(String projectId) {
        if (projectId == null || projectId.isBlank() || filesController == null) {
            return List.of();
        }
        try {
            return filesController.retrieveFiles(projectId, ".key", "include");
        } catch (IOException | RuntimeException e) {
            LOGGER.warning("Repair pre-check could not load the project's include files: " + e.getMessage());
            return List.of();
        }
    }

    private static List<ProofResult> checkStatement(StepRequest request, RepairProposal proposal, KeYProofGenerator generator) {
        Statement statement = new Statement();
        describe(statement, request);
        statement.setProgramStatement(proposal.newValue());
        return List.of(generator.generateStatement(statement).execute(ProofObligation.STATEMENT_CORRECTNESS));
    }

    private static List<ProofResult> checkSelection(StepRequest request, RepairProposal proposal, KeYProofGenerator generator) {
        SelectionStatement selection = new SelectionStatement();
        describe(selection, request);
        List<Condition> guards = new ArrayList<>();
        for (int i = 0; i < request.guards().size(); i++) {
            guards.add(Condition.fromString(i == proposal.index() ? proposal.newValue() : request.guards().get(i)));
        }
        return List.of(generator.generateImplicationProof(
            selection.getPreCondition(), Condition.fromListToConditionOr(guards), selection
        ).execute(ProofObligation.PRE_IMPLIES_GUARDS));
    }

    private static List<ProofResult> checkLoop(StepRequest request, RepairProposal proposal, KeYProofGenerator generator) {
        SmallRepetitionStatement loop = new SmallRepetitionStatement();
        describe(loop, request);
        Condition invariant = Condition.fromString(
            proposal.field() == RepairableField.INVARIANT ? proposal.newValue() : request.invariant());
        Condition guard = Condition.fromString(
            proposal.field() == RepairableField.LOOP_GUARD ? proposal.newValue() : request.loopGuard());

        List<ProofResult> results = new ArrayList<>();
        results.add(generator.generateImplicationProof(loop.getPreCondition(), invariant, loop)
            .execute(ProofObligation.PRE_IMPLIES_INVARIANT));
        results.add(generator.generateImplicationProof(
            Condition.fromListToConditionAnd(List.of(invariant, Condition.not(guard))), loop.getPostCondition(), loop
        ).execute(ProofObligation.INVARIANT_AND_NOT_GUARD_IMPLIES_POST));
        return results;
    }

    /** Sets the name and the (unchanged) pre- and postcondition of the in-memory step. */
    private static void describe(AbstractStatement statement, StepRequest request) {
        statement.setName(safeName(request.statementName()));
        statement.setPreCondition(Condition.fromString(request.preCondition()));
        statement.setPostCondition(Condition.fromString(request.postCondition()));
    }

    private static CbCFormula formulaFor(StepRequest request) {
        CbCFormula formula = new CbCFormula();
        formula.setName("repair_precheck");
        formula.setJavaVariables(request.javaVariables() == null ? List.of() : request.javaVariables());
        formula.setGlobalConditions(request.globalConditions() == null ? List.of()
            : request.globalConditions().stream().filter(c -> c != null && !c.isBlank()).map(Condition::fromString).toList());
        formula.setRenamings(List.of());
        return formula;
    }

    private static KeyPreCheck summarize(List<ProofResult> results, String provenNote) {
        if (results.stream().anyMatch(r -> r.status() == ProofStatus.FAILED)) {
            return new KeyPreCheck(PreCheckStatus.FAILED, results, "KeY could not prove this step with the proposal.");
        }
        if (results.stream().anyMatch(r -> r.status() == ProofStatus.ERROR)) {
            return new KeyPreCheck(PreCheckStatus.ERROR, results, "KeY could not check this proposal.");
        }
        return new KeyPreCheck(PreCheckStatus.PROVEN, results, provenNote);
    }

    /** KeY uses the name for temporary file names, so keep only safe characters. */
    private static String safeName(String name) {
        String safe = name == null ? "" : name.replaceAll("[^A-Za-z0-9_]", "_");
        return safe.isEmpty() ? "step" : safe;
    }
}
