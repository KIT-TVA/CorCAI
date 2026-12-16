package edu.kit.cbc;

import static org.junit.jupiter.api.Assertions.assertTrue;

import edu.kit.cbc.common.corc.cbcmodel.statements.Statement;
import edu.kit.cbc.common.corc.proof.ProofObligation;
import edu.kit.cbc.common.corc.proof.ProofResult;
import io.micronaut.serde.ObjectMapper;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

/** Proof results are produced by KeY only: they are sent to clients but ignored when clients send them back. */
class ProofResultsJsonTest {

    private final ObjectMapper mapper = ObjectMapper.getDefault();

    @Test
    void incomingProofResultsAreIgnored() throws IOException {
        String json = """
            {"type": "STATEMENT", "name": "S", "isProven": false, "programStatement": "j = 1;",
             "proofResults": [{"obligation": "STATEMENT_CORRECTNESS", "status": "FAILED",
                               "openGoals": ["stale"], "totalOpenGoals": 1, "errorMessage": null}]}
            """;

        Statement statement = mapper.readValue(json, Statement.class);

        assertTrue(statement.getProofResults().isEmpty(), "stale results from the client must not be kept");
    }

    @Test
    void proofResultsAreSentToClients() throws IOException {
        Statement statement = new Statement();
        statement.setName("S");
        statement.setProofResults(new ArrayList<>(List.of(ProofResult.proven(ProofObligation.STATEMENT_CORRECTNESS))));

        String json = mapper.writeValueAsString(statement);

        assertTrue(json.contains("\"proofResults\":[{"), json);
        assertTrue(json.contains("\"obligation\":\"STATEMENT_CORRECTNESS\""), json);
        assertTrue(json.contains("\"status\":\"PROVEN\""), json);
    }
}
