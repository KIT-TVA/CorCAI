package edu.kit.cbc.agents.repairer;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import edu.kit.cbc.common.corc.cbcmodel.CbCFormula;
import edu.kit.cbc.common.corc.cbcmodel.Condition;
import edu.kit.cbc.common.corc.cbcmodel.statements.Statement;
import edu.kit.cbc.common.corc.parsing.SemanticChecker;
import edu.kit.cbc.common.corc.parsing.SemanticException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Checks the Repairer's raw LLM answer and keeps only proposals that are safe to show to the user (F01, F016).
 * A proposal is kept if it changes one allowed field, really changes it, parses with WebCorC's own parsers
 * and only uses declared variables. Whether it actually fixes the proof is decided later by KeY.
 */
public final class RepairProposalValidator {

    /** Maximum number of proposals offered to the user. */
    public static final int MAX_PROPOSALS = 3;
    private static final int MAX_REASON_LENGTH = 400;
    private static final int MAX_VALUE_LENGTH = RepairRequest.MAX_TEXT;

    private final ObjectMapper mapper = new ObjectMapper();

    /**
     * Result of validating one LLM answer.
     *
     * @param accepted proposals that passed all checks
     * @param rejected proposals that failed, with reasons
     */
    public record Outcome(List<RepairProposal> accepted, List<RejectedProposal> rejected) {
    }

    /**
     * Validates the LLM answer for the given step.
     *
     * @param llmAnswer raw text returned by the LLM
     * @param request the step that was sent to the LLM
     * @return accepted and rejected proposals
     */
    public Outcome validate(String llmAnswer, RepairRequest request) {
        List<RepairProposal> accepted = new ArrayList<>();
        List<RejectedProposal> rejected = new ArrayList<>();

        JsonNode proposals;
        try {
            proposals = mapper.readTree(extractJson(llmAnswer)).path("proposals");
        } catch (JsonProcessingException | IllegalArgumentException e) {
            rejected.add(new RejectedProposal(null, null, "The AI answer was not valid JSON."));
            return new Outcome(accepted, rejected);
        }
        if (!proposals.isArray()) {
            rejected.add(new RejectedProposal(null, null, "The AI answer contained no list of proposals."));
            return new Outcome(accepted, rejected);
        }

        List<RepairableField> allowed = RepairableField.allowedFor(request.statementType());
        Set<String> seen = new HashSet<>();
        for (JsonNode candidate : proposals) {
            String fieldName = candidate.path("field").asText("");
            String newValue = candidate.path("newValue").asText("").strip();
            String problem = findProblem(candidate, fieldName, newValue, allowed, request);
            if (problem != null) {
                rejected.add(new RejectedProposal(fieldName, newValue, problem));
                continue;
            }
            RepairableField field = RepairableField.fromName(fieldName);
            Integer index = field == RepairableField.GUARD ? candidate.path("index").asInt() : null;
            if (!seen.add(field + "#" + index + "#" + normalize(newValue))) {
                continue;
            }
            if (accepted.size() >= MAX_PROPOSALS) {
                rejected.add(new RejectedProposal(fieldName, newValue, "Only " + MAX_PROPOSALS + " proposals are shown."));
                continue;
            }
            accepted.add(new RepairProposal(field, index, request.currentValue(field, index), newValue,
                shorten(candidate.path("reason").asText("").strip()), null));
        }
        return new Outcome(accepted, rejected);
    }

    /** Returns why the candidate must be rejected, or null if it passes all checks. */
    private String findProblem(JsonNode candidate, String fieldName, String newValue,
                               List<RepairableField> allowed, RepairRequest request) {
        RepairableField field = RepairableField.fromName(fieldName);
        if (field == null) {
            return touchesSpecification(fieldName)
                ? "Changes the specification (pre-/postcondition or global condition), which agents may not change."
                : "Unknown field '" + fieldName + "'.";
        }
        if (!allowed.contains(field)) {
            return "The field " + field + " cannot be changed on a " + request.statementType() + " step.";
        }
        Integer index = null;
        if (field == RepairableField.GUARD) {
            if (!candidate.path("index").isIntegralNumber() || !candidate.path("index").canConvertToInt()) {
                return "A guard proposal needs the index of the guard.";
            }
            index = candidate.path("index").asInt();
            if (request.currentValue(field, index) == null) {
                return "There is no guard with index " + index + ".";
            }
        }
        if (newValue.isEmpty()) {
            return "The proposal has no new value.";
        }
        if (newValue.length() > MAX_VALUE_LENGTH) {
            return "The new value is too long.";
        }
        if (normalize(newValue).equals(normalize(request.currentValue(field, index)))) {
            return "The proposal does not change anything.";
        }
        if (candidate.path("reason").asText("").isBlank()) {
            return "The proposal has no explanation.";
        }
        return checkSyntaxAndVariables(field, newValue, request);
    }

    /** Parses the new value with WebCorC's parsers and checks that only declared variables are used. */
    private static String checkSyntaxAndVariables(RepairableField field, String newValue, RepairRequest request) {
        CbCFormula formula = new CbCFormula();
        formula.setJavaVariables(request.javaVariables() == null ? List.of() : request.javaVariables());
        formula.setGlobalConditions(List.of());
        try {
            if (field.isCondition()) {
                formula.setGlobalConditions(List.of(Condition.fromString(newValue)));
            } else {
                Statement statement = new Statement();
                statement.setProgramStatement(newValue);
                formula.setStatement(statement);
            }
        } catch (RuntimeException e) {
            return "Not valid WebCorC syntax: " + e.getMessage();
        }
        try {
            SemanticChecker.checkVariables(formula);
        } catch (SemanticException e) {
            return e.getMessage();
        }
        return null;
    }

    private static boolean touchesSpecification(String fieldName) {
        String name = fieldName.toUpperCase(Locale.ROOT);
        return name.contains("PRE") || name.contains("POST") || name.contains("GLOBAL");
    }

    /** Takes the JSON object out of an answer that may be wrapped in text or a markdown code fence. */
    private static String extractJson(String answer) {
        if (answer == null) {
            throw new IllegalArgumentException("empty answer");
        }
        int start = answer.indexOf('{');
        int end = answer.lastIndexOf('}');
        if (start < 0 || end < start) {
            throw new IllegalArgumentException("no JSON object in answer");
        }
        return answer.substring(start, end + 1);
    }

    private static String normalize(String text) {
        return text == null ? "" : text.replaceAll("\\s+", "");
    }

    private static String shorten(String text) {
        return text.length() <= MAX_REASON_LENGTH ? text : text.substring(0, MAX_REASON_LENGTH) + " ...";
    }
}
