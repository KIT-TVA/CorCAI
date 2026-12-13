package edu.kit.cbc.editor;


import com.fasterxml.jackson.databind.ObjectMapper;
import edu.kit.cbc.common.Problem;
import edu.kit.cbc.common.corc.cbcmodel.CbCFormula;
import edu.kit.cbc.common.corc.codegeneration.CodeGenerator;
import edu.kit.cbc.editor.llm.LLMClientRegistry;
import edu.kit.cbc.editor.llm.LLMQueryDto;
import edu.kit.cbc.editor.llm.LLMResponse;
import edu.kit.cbc.projects.files.controller.FilesController;
import io.micronaut.context.env.Environment;
import io.micronaut.core.annotation.Nullable;
import io.micronaut.http.HttpRequest;
import io.micronaut.http.HttpResponse;
import io.micronaut.http.HttpStatus;
import io.micronaut.http.MediaType;
import io.micronaut.http.annotation.Body;
import io.micronaut.http.annotation.Consumes;
import io.micronaut.http.annotation.Controller;
import io.micronaut.http.annotation.Get;
import io.micronaut.http.annotation.Post;
import io.micronaut.http.annotation.Produces;
import io.micronaut.http.annotation.Put;
import io.micronaut.http.annotation.QueryValue;
import io.micronaut.http.client.exceptions.HttpClientResponseException;
import io.micronaut.runtime.server.EmbeddedServer;
import io.micronaut.scheduling.TaskExecutors;
import io.micronaut.scheduling.annotation.ExecuteOn;
import jakarta.annotation.PreDestroy;
import jakarta.validation.Valid;
import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.logging.Logger;

@Controller("/editor")
@ExecuteOn(TaskExecutors.BLOCKING)
public class EditorController {

    // #region agent log
    private static final Logger LOGGER = Logger.getGlobal();
    // #endregion
    private final FilesController filesController;
    private final LLMClientRegistry llmRegistry;
    private final VerificationOrchestrator orchestrator;
    private static final ObjectMapper JSON = new ObjectMapper();
    private final Environment environment;
    private final EmbeddedServer server;
    private Process python;
    private BufferedWriter input;
    private BufferedReader output;

    /**
     * Connects existing editor operations and optional orchestrator chat commands.
     *
     * @param filesController project file access
     * @param llmRegistry existing chat providers
     * @param orchestrator existing verification job coordinator
     * @param server local repair service address
     * @param environment deployment settings passed to the Python process
     */
    EditorController(FilesController filesController, LLMClientRegistry llmRegistry,
                     VerificationOrchestrator orchestrator, Environment environment, EmbeddedServer server) {
        this.filesController = filesController;
        this.llmRegistry = llmRegistry;
        this.orchestrator = orchestrator;
        this.environment = environment;
        this.server = server;
    }

    @Post(uri = "/export")
    @Produces(MediaType.APPLICATION_ZIP)
    @Consumes(MediaType.APPLICATION_JSON)
    public HttpResponse<String> export() {
        return HttpResponse.serverError(String.format("NOT IMPLEMENTED"));
    }

    @Post(uri = "/generate")
    @Produces(MediaType.APPLICATION_ZIP)
    @Consumes(MediaType.APPLICATION_JSON)
    public HttpResponse<String> generate(@Body @Valid CbCFormula formula) throws IOException {
        return HttpResponse.ok(CodeGenerator.generate(Optional.empty(), formula, filesController));
    }

    @Post(uri = "/verify")
    @Produces(MediaType.APPLICATION_JSON)
    @Consumes(MediaType.APPLICATION_JSON)
    public HttpResponse<?> verify(@QueryValue Optional<String> projectId, @Body @Valid CbCFormula formula)
        throws IOException {
        try {
            edu.kit.cbc.common.corc.parsing.SemanticChecker.checkVariables(formula);
        } catch (edu.kit.cbc.common.corc.parsing.SemanticException e) {

            return HttpResponse
                .badRequest(Map.of("_embedded", Map.of("errors", List.of(Map.of("message", e.getMessage())))));
        }

        UUID jobId = orchestrator.addJob(projectId, formula, filesController);
        return HttpResponse.ok(jobId);
    }

    /** Check a detached repair candidate with project resources and disposable proof files. */
    @Post("/repair-preview")
    public boolean checkRepairPreview(@QueryValue Optional<String> projectId, @Body @Valid CbCFormula formula)
        throws IOException {
        try {
            edu.kit.cbc.common.corc.parsing.SemanticChecker.checkVariables(formula);
        } catch (edu.kit.cbc.common.corc.parsing.SemanticException invalidCandidate) {
            return false;
        }
        return new VerificationJob(projectId, formula, filesController, null, true).verify(false);
    }

    @Post(uri = "/javaGen")
    @Produces(MediaType.TEXT_PLAIN)
    @Consumes(MediaType.APPLICATION_JSON)
    public HttpResponse<?> javaGen(@QueryValue Optional<String> projectId, @Body CbCFormula cbcFormula) throws IOException {
        return HttpResponse.ok(CodeGenerator.generate(projectId, cbcFormula, filesController));
    }

    @Get(uri = "/jobs/{jobId}")
    @Produces(MediaType.APPLICATION_JSON)
    public HttpResponse<?> getJobs(@QueryValue UUID jobId) {
        CbCFormula result = orchestrator.getVerificationResult(jobId);
        if (result == null) {
            return HttpResponse.serverError(Problem.JOB_NOT_FINISHED);
        } else {
            return HttpResponse.ok(result);
        }
    }

    @Get("/orchestrator/{+path}")
    public HttpResponse<?> workflowGet(String path, HttpRequest<?> request) {
        return forward("GET", workflowUri(path, request), "");
    }

    @Post("/orchestrator/{+path}")
    public HttpResponse<?> workflowPost(String path, HttpRequest<?> request, @Nullable @Body String body) {
        return forward("POST", workflowUri(path, request), body);
    }

    @Put("/orchestrator/{+path}")
    public HttpResponse<?> workflowPut(String path, HttpRequest<?> request, @Body String body) {
        return forward("PUT", workflowUri(path, request), body);
    }

    private String workflowUri(String path, HttpRequest<?> request) {
        String query = request.getUri().getRawQuery();
        return "/editor/orchestrator/" + path + (query == null ? "" : "?" + query);
    }

    private synchronized HttpResponse<?> forward(String method, String uri, String body) {
        try {
            if (python == null || !python.isAlive()) {
                startPython();
            }
            send(Map.of("method", method, "uri", uri, "raw", body == null ? "" : body));
            String line = output.readLine();
            if (line == null) {
                throw new IOException("Python editor process exited before replying");
            }
            var reply = JSON.readTree(line);
            return HttpResponse.status(HttpStatus.valueOf(reply.required("status").intValue()))
                .contentType(MediaType.APPLICATION_JSON_TYPE).body(reply.required("body").toString());
        } catch (IOException | URISyntaxException e) {
            closePython();
            LOGGER.severe("Editor process communication failed: " + e.getMessage());
            return HttpResponse.serverError(Map.of("message", "Workflow service unavailable"));
        }
    }

    private void startPython() throws IOException, URISyntaxException {
        var location = EditorController.class.getProtectionDomain().getCodeSource().getLocation().toURI();
        String launcher = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
            + "runpy.run_module('orchestrator',run_name='__main__')";
        var builder = new ProcessBuilder(environment.getProperty("orchestrator.python-executable", String.class, "python3"),
            "-I", "-B", "-u", "-c", launcher, Path.of(location).toString());
        builder.environment().put("CLASSPATH", System.getProperty("java.class.path"));
        builder.environment().put("JAVA_HOME", System.getProperty("java.home"));
        final var proof = Map.of(
            "user", environment.getRequiredProperty("aws.accessKeyId", String.class),
            "secret", environment.getRequiredProperty("aws.secretKey", String.class),
            "region", environment.getRequiredProperty("aws.region", String.class),
            "endpoint", environment.getRequiredProperty("aws.services.s3.endpoint-override", String.class),
            "bucket", environment.getRequiredProperty("micronaut.object-storage.aws.default.bucket", String.class),
            "workerClasspath", environment.getProperty("orchestrator.verification.worker-classpath", String.class, ""));
        python = builder.redirectError(ProcessBuilder.Redirect.INHERIT).start();
        input = python.outputWriter(StandardCharsets.UTF_8);
        output = python.inputReader(StandardCharsets.UTF_8);
        send(Map.of("directory", environment.getProperty("orchestrator.storage-directory", String.class, "data/orchestrator"),
            "repairPort", server.getPort(),
            "repairProvider", environment.getProperty("orchestrator.repair-provider", String.class, "KIT_TOOLBOX"),
            "repairModel", environment.getProperty("orchestrator.repair-model", String.class, "alias.medium-local"),
            "agentTimeout", environment.getProperty("orchestrator.agent-timeout-seconds", Long.class, 120L),
            "verificationTimeout", environment.getProperty("orchestrator.verification-timeout-seconds", Long.class, 300L),
            "development", environment.getProperty("development", Boolean.class, false), "proof", proof));
    }

    private void send(Map<String, ?> message) throws IOException {
        input.write(JSON.writeValueAsString(message));
        input.newLine();
        input.flush();
    }

    @PreDestroy
    synchronized void closePython() {
        if (python == null) {
            return;
        }
        try {
            python.getOutputStream().close();
            // EOF lets Python cancel active proofs and remove their temporary directories.
            python.waitFor(2, TimeUnit.SECONDS);
        } catch (IOException e) {
            LOGGER.fine("Python editor process pipe was already closed");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } finally {
            python.descendants().forEach(ProcessHandle::destroyForcibly);
            python.destroyForcibly();
            python = null;
        }
    }

    @Post(uri = "/askquestion")
    @Produces(MediaType.APPLICATION_JSON)
    @Consumes(MediaType.APPLICATION_JSON)
    public HttpResponse<?> askQuestion(@Body @Valid LLMQueryDto query) {
        var last = query.input().getLast();
        if (last != null && "user".equals(last.role()) && last.content().trim().matches("(?s)^/orchestrator(?:\\s.*)?$")) {
            var command = JSON.createObjectNode().put("content", last.content().trim());
            command.put("provider", query.provider().name()).put("model", query.model());
            command.set("diagram", JSON.valueToTree(query.diagram()));
            return forward("POST", "/editor/askquestion", command.toString());
        }
        // #region agent log
        try {
            LLMResponse result = llmRegistry.getClient(query.provider()).sendQuery(query);
            LOGGER.info("askQuestion succeeded, returning 200");
            return HttpResponse.ok(result);
        } catch (HttpClientResponseException e) {
            String body = e.getResponse().getBody(String.class).orElse("no body");
            LOGGER.severe(String.format("askQuestion caught HttpClientResponseException, forwarding to client. Status=%d, Body=%s",
                e.getStatus().getCode(), body));
            return HttpResponse.status(HttpStatus.valueOf(e.getStatus().getCode())).body(body);
        } catch (Exception e) {
            LOGGER.severe(String.format("askQuestion caught unexpected exception: %s: %s",
                e.getClass().getSimpleName(), e.getMessage()));
            return HttpResponse.serverError(e.getMessage());
        }
        // #endregion
    }
}
