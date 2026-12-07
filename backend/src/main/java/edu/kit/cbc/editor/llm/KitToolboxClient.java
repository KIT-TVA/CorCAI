package edu.kit.cbc.editor.llm;

import io.micronaut.context.annotation.Value;
import io.micronaut.http.HttpRequest;
import io.micronaut.http.client.HttpClient;
import io.micronaut.serde.annotation.Serdeable;
import jakarta.inject.Inject;
import jakarta.inject.Singleton;
import java.util.List;
import java.util.Map;

@Singleton
public class KitToolboxClient implements LLMClient {
    private static final String CHAT_URI = "https://ki-toolbox.scc.kit.edu/api/v1/chat/completions";
    private final String accessToken;
    private final String chatUri;
    private final HttpClient httpClient;

    @Inject
    public KitToolboxClient(@Value("${KIT_CHAT_API_KEY:}") String accessToken, HttpClient httpClient) {
        this(accessToken, httpClient, CHAT_URI);
    }

    protected KitToolboxClient(String accessToken, HttpClient httpClient, String chatUri) {
        this.chatUri = chatUri;
        this.accessToken = accessToken;
        this.httpClient = httpClient;
    }

    @Override
    public LLMProvider getProvider() {
        return LLMProvider.KIT_TOOLBOX;
    }

    @Override
    public LLMResponse sendQuery(LLMQueryDto query) {
        if (accessToken.isBlank()) {
            throw new IllegalStateException("KIT_CHAT_API_KEY is missing from the backend configuration");
        }
        var body = Map.of("model", query.model(), "messages", query.input());
        var request = HttpRequest.POST(chatUri, body).bearerAuth(accessToken);
        var response = httpClient.toBlocking().retrieve(request, ChatCompletion.class);
        return new LLMResponse(response.choices().getFirst().message().content());
    }

    @Serdeable
    record ChatCompletion(List<Choice> choices) {}

    @Serdeable
    record Choice(Message message) {}

    @Serdeable
    record Message(String content) {}
}
