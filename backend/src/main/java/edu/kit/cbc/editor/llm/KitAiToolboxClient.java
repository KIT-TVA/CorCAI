package edu.kit.cbc.editor.llm;

import io.micronaut.context.annotation.Property;
import io.micronaut.http.HttpRequest;
import io.micronaut.http.client.HttpClient;
import io.micronaut.serde.annotation.Serdeable;
import jakarta.inject.Singleton;
import java.util.List;
import java.util.Map;

@Singleton
public class KitAiToolboxClient implements LLMClient {
    private final String accessToken;
    private final String baseUri;
    private final HttpClient httpClient;

    public KitAiToolboxClient(
            @Property(name = "kitAiToolbox.accessToken") String accessToken,
            @Property(name = "kitAiToolbox.baseUri", defaultValue = "https://ki-toolbox.scc.kit.edu/api/v1") String baseUri,
            HttpClient httpClient
    ) {
        this.accessToken = accessToken;
        this.baseUri = baseUri.replaceAll("/$", "");
        this.httpClient = httpClient;
    }

    @Override
    public LLMProvider getProvider() {
        return LLMProvider.KIT_AI_TOOLBOX;
    }

    @Override
    public LLMResponse sendQuery(LLMQueryDto query) {
        List<Map<String, String>> messages = query.input().stream()
                .map(input -> Map.of("role", input.role(), "content", input.content()))
                .toList();
        Map<String, Object> body = Map.of("model", query.model(), "messages", messages);
        HttpRequest<Map<String, Object>> request = HttpRequest.POST(baseUri + "/chat/completions", body)
                .bearerAuth(accessToken);
        ToolboxResponse response = httpClient.toBlocking().retrieve(request, ToolboxResponse.class);
        return new LLMResponse(response.choices().getFirst().message().content());
    }

    @Serdeable
    record ToolboxResponse(List<ToolboxChoice> choices) {
        @Serdeable
        record ToolboxChoice(ToolboxMessage message) {}

        @Serdeable
        record ToolboxMessage(String role, String content) {}
    }
}
