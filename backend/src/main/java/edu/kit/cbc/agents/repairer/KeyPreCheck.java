package edu.kit.cbc.agents.repairer;

import com.fasterxml.jackson.annotation.JsonInclude;
import edu.kit.cbc.common.corc.proof.ProofResult;
import io.micronaut.serde.annotation.Serdeable;
import java.util.List;

/**
 * KeY's verdict on a proposal before approval (F07). This is a real KeY result, not AI output,
 * but it only covers this step's own checks. The full tree is verified again after the user accepts.
 *
 * @param status overall outcome
 * @param results KeY results of the checks that were run
 * @param note plain-language explanation of what was or was not checked
 */
@Serdeable
@JsonInclude(JsonInclude.Include.ALWAYS)
public record KeyPreCheck(PreCheckStatus status, List<ProofResult> results, String note) {

    public static KeyPreCheck notChecked(String note) {
        return new KeyPreCheck(PreCheckStatus.NOT_CHECKED, List.of(), note);
    }

    public static KeyPreCheck error(String note) {
        return new KeyPreCheck(PreCheckStatus.ERROR, List.of(), note);
    }
}
