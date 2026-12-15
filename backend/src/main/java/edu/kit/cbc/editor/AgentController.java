package edu.kit.cbc.editor;

import io.micronaut.http.HttpRequest;
import io.micronaut.http.HttpResponse;
import io.micronaut.http.MediaType;
import io.micronaut.http.annotation.Body;
import io.micronaut.http.annotation.Consumes;
import io.micronaut.http.annotation.Controller;
import io.micronaut.http.annotation.Post;
import io.micronaut.http.annotation.Produces;
import io.micronaut.http.client.HttpClient;
import io.micronaut.http.client.annotation.Client;
import io.micronaut.scheduling.TaskExecutors;
import io.micronaut.scheduling.annotation.ExecuteOn;
import java.util.Map;
import java.util.logging.Logger;

@Controller("/editor")
@ExecuteOn(TaskExecutors.BLOCKING)
public class AgentController {
    private static final Logger LOGGER = Logger.getLogger(AgentController.class.getName());
    private final HttpClient pythonBackendClient;

    public AgentController(@Client("python-backend") HttpClient pythonBackendClient) {
        this.pythonBackendClient = pythonBackendClient;
    }

    @Post("/strategist")
    @Consumes(MediaType.APPLICATION_JSON)
    @Produces(MediaType.APPLICATION_JSON)
    public HttpResponse<?> plan(@Body Map<String, Object> request) {
        try {
            Map<?, ?> proposal = pythonBackendClient.toBlocking().retrieve(
                HttpRequest.POST("/strategist", request), Map.class
            );
            return HttpResponse.ok(proposal);
        } catch (Exception exception) {
            LOGGER.warning("Strategist service unavailable: " + exception.getClass().getSimpleName());
            return HttpResponse.serverError(Map.of(
                "message", "The Strategist is unavailable. Check the service and try again."
            ));
        }
    }

}
