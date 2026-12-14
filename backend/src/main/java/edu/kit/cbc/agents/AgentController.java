package edu.kit.cbc.agents;

import com.fasterxml.jackson.databind.ObjectMapper;
import edu.kit.cbc.agents.repairer.RepairRequest;
import edu.kit.cbc.editor.PythonWorker;
import edu.kit.cbc.editor.llm.LLMClientRegistry;
import edu.kit.cbc.editor.llm.LLMQueryDto;
import io.micronaut.context.env.Environment;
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
import java.io.IOException;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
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

    private static final ObjectMapper JSON = new ObjectMapper();
    private final Environment environment;
    private final LLMClientRegistry providers;

    public AgentController(Environment environment, LLMClientRegistry providers) {
        this.environment = environment;
        this.providers = providers;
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
            var worker = PythonWorker.start(environment, "orchestrator.repair_agent");
            try (var input = worker.outputWriter(StandardCharsets.UTF_8);
                 var output = worker.inputReader(StandardCharsets.UTF_8)) {
                input.write(JSON.writeValueAsString(Map.of("request", request, "timeout",
                    environment.getProperty("agents.precheck.timeout-seconds", Long.class, 30L))));
                input.newLine();
                input.flush();
                String line;
                while ((line = output.readLine()) != null) {
                    var event = JSON.readTree(line);
                    if (event.has("result")) {
                        return HttpResponse.ok(event.required("result").toString()).contentType(MediaType.APPLICATION_JSON_TYPE);
                    }
                    var query = new LLMQueryDto(List.of(new LLMQueryDto.LLMQueryInput(
                        event.required("prompt").textValue(), "user")), request.model(), request.provider(), null);
                    var answer = providers.getClient(request.provider()).sendQuery(query);
                    input.write(JSON.writeValueAsString(Map.of("answer", answer.text())));
                    input.newLine();
                    input.flush();
                }
                throw new IOException("Repair worker exited without a result");
            } finally {
                worker.descendants().forEach(ProcessHandle::destroyForcibly);
                worker.destroyForcibly();
            }
        } catch (IllegalArgumentException e) {
            return HttpResponse.badRequest(error(UNSUPPORTED_PROVIDER));
        } catch (IOException | URISyntaxException | RuntimeException e) {
            // Raw provider errors stay in the server log and are not forwarded to the client (N12).
            LOGGER.warning("Repairer failed: " + e.getClass().getSimpleName());
            return HttpResponse.status(HttpStatus.SERVICE_UNAVAILABLE).body(error(AI_UNAVAILABLE));
        }
    }

    /** Same error shape as the other endpoints, so the frontend can show the message. */
    private static Map<String, Object> error(String message) {
        return Map.of("message", message, "_embedded", Map.of("errors", List.of(Map.of("message", message))));
    }
}
