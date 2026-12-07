package edu.kit.cbc.editor.llm;

import io.micronaut.context.annotation.Property;
import io.micronaut.http.client.HttpClient;
import jakarta.inject.Singleton;

@Singleton
public class KitModelClient extends KitToolboxClient {

    public KitModelClient(@Property(name = "kit.accessToken") String token,
                          @Property(name = "kit.baseUrl") String baseUrl, HttpClient client) {
        super(token, client, baseUrl.replaceFirst("/+$", "") + "/chat/completions");
    }

    @Override
    public LLMProvider getProvider() {
        return LLMProvider.KIT;
    }
}
