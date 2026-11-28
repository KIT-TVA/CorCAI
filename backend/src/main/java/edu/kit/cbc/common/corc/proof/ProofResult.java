package edu.kit.cbc.common.corc.proof;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.micronaut.serde.annotation.Serdeable;
import java.util.List;

/**
 * Detailed result of one KeY proof attempt, used to explain why a refinement step failed.
 *
 * @param obligation which check was attempted
 * @param status whether the check was proven, failed or could not be run
 * @param openGoals human-readable sequents KeY could not close (empty when proven)
 * @param totalOpenGoals number of open goals, which may exceed the size of {@code openGoals}
 * @param errorMessage short description when {@code status} is {@link ProofStatus#ERROR}, otherwise null
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ProofResult(
    ProofObligation obligation,
    ProofStatus status,
    List<String> openGoals,
    int totalOpenGoals,
    String errorMessage
) {

    public static ProofResult proven(ProofObligation obligation) {
        return new ProofResult(obligation, ProofStatus.PROVEN, List.of(), 0, null);
    }

    public static ProofResult failed(ProofObligation obligation, List<String> openGoals, int totalOpenGoals) {
        return new ProofResult(obligation, ProofStatus.FAILED, openGoals, totalOpenGoals, null);
    }

    public static ProofResult error(ProofObligation obligation, String errorMessage) {
        return new ProofResult(obligation, ProofStatus.ERROR, List.of(), 0, errorMessage);
    }
}
