package edu.kit.cbc.agents;

import edu.kit.cbc.agents.repairer.RepairRequest;
import edu.kit.cbc.agents.repairer.RepairerAgent;
import io.micronaut.http.HttpResponse;
import io.micronaut.http.HttpStatus;
import io.micronaut.http.MediaType;
import io.micronaut.http.annotation.Body;
import io.micronaut.http.annotation.Consumes;
import io.micronaut.http.annotation.Controller;
import io.micronaut.http.annotation.Post;
import io.micronaut.http.annotation.Produces;
import io.micronaut.scheduling.TaskExecutors;
import io.micronaut.scheduling.annotation.ExecuteOn;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import java.util.logging.Logger;

/**
 * Endpoints of the AI agents. Agents only return suggestions; nothing here changes a diagram.
 */
@Controller("/agents")
@ExecuteOn(TaskExecutors.BLOCKING)
public class AgentController {

    private static final Logger LOGGER = Logger.getGlobal();
    private static final String AI_UNAVAILABLE =
        "The AI service is currently unavailable. Your diagram is unchanged. Please try again later or choose another model.";
    private static final String UNSUPPORTED_PROVIDER = "The selected AI provider is not supported.";

    private final RepairerAgent repairer;

    public AgentController(RepairerAgent repairer) {
        this.repairer = repairer;
    }

    /**
     * Suggests repairs for one failed refinement step.
     *
     * @param request the failed step and its KeY results
     * @return validated repair proposals, or a short error message
     */
    @Post(uri = "/repair")
    @Consumes(MediaType.APPLICATION_JSON)
    @Produces(MediaType.APPLICATION_JSON)
    public HttpResponse<?> repair(@Body @Valid RepairRequest request) {
        try {
            return HttpResponse.ok(repairer.repair(request));
        } catch (IllegalArgumentException e) {
            return HttpResponse.badRequest(error(UNSUPPORTED_PROVIDER));
        } catch (RuntimeException e) {
            // Raw provider errors stay in the server log and are not forwarded to the client (N12).
            LOGGER.warning("Repairer failed: " + e.getClass().getSimpleName() + ": " + e.getMessage());
            return HttpResponse.status(HttpStatus.SERVICE_UNAVAILABLE).body(error(AI_UNAVAILABLE));
        }
    }

    /** Same error shape as the other endpoints, so the frontend can show the message. */
    private static Map<String, Object> error(String message) {
        return Map.of("message", message, "_embedded", Map.of("errors", List.of(Map.of("message", message))));
    }
}
