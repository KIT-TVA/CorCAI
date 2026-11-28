package edu.kit.cbc.editor.llm;

import io.micronaut.context.annotation.Property;
import io.micronaut.http.HttpRequest;
import io.micronaut.http.client.HttpClient;
import io.micronaut.serde.annotation.Serdeable;
import jakarta.inject.Singleton;
import java.util.List;
import java.util.Map;
import java.util.logging.Logger;

/**
 * Client for the KIT KI-Toolbox (https://www.scc.kit.edu/en/services/ki-toolbox.php).
 * The toolbox offers an OpenAI-compatible "chat completions" API. The model IDs are
 * the toolbox IDs, e.g. "azure.gpt-5" or "google.claude-sonnet-5".
 */
@Singleton
public class KitToolboxClient implements LLMClient {
    private static final Logger LOGGER = Logger.getGlobal();
    private final String accessToken;
    private final String baseUrl;
    private final HttpClient httpClient;

    public KitToolboxClient(
            @Property(name = "kit.accessToken") String accessToken,
            @Property(name = "kit.baseUrl") String baseUrl,
            HttpClient httpClient
    ) {
        this.accessToken = accessToken;
        this.baseUrl = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        this.httpClient = httpClient;
    }

    @Override
    public LLMProvider getProvider() {
        return LLMProvider.KIT;
    }

    @Override
    public LLMResponse sendQuery(LLMQueryDto query) {
        var messages = query.input().stream()
                .map(i -> Map.of("role", i.role(), "content", i.content()))
                .toList();

        var body = Map.of(
                "model", query.model(),
                "messages", messages
        );

        HttpRequest<Map<String, Object>> req = HttpRequest.POST(baseUrl + "/chat/completions", body)
                .bearerAuth(accessToken);
        LOGGER.info(String.format("KIT Toolbox Query (model %s): %s", query.model(), query.input()));

        KitResponseBody response = httpClient.toBlocking().retrieve(req, KitResponseBody.class);
        String text = response.choices().getFirst().message().content();
        return new LLMResponse(text);
    }

    @Serdeable
    record KitResponseBody(List<KitChoice> choices) {
        @Serdeable
        record KitChoice(KitMessage message) {}

        @Serdeable
        record KitMessage(String role, String content) {}
    }
}
