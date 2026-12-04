package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class InstagramClientTest {
    private HttpServer server;
    private InstagramClient client;
    private final AtomicReference<String> upstreamRequest = new AtomicReference<>();
    private final String callback = "https://studio.example/api/oauth/instagram/callback";

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", exchange -> {
            String path = exchange.getRequestURI().getPath();
            String request = exchange.getRequestMethod() + " " + exchange.getRequestURI() + " "
                    + exchange.getRequestHeaders().getFirst("Authorization") + " "
                    + new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            upstreamRequest.set(request);
            String body = switch (path) {
                case "/oauth/access_token" -> """
                        {"data":[{"access_token":"short","user_id":"100"}]}
                        """;
                case "/access_token" -> request.contains("access_token=short")
                        ? """
                            {"access_token":"long","expires_in":5184000}
                            """
                        : """
                            {"error":{"code":100}}
                            """;
                case "/refresh_access_token" -> """
                        {"access_token":"refreshed","expires_in":5184000}
                        """;
                case "/v25.0/me" -> request.contains("Bearer long") ? """
                        {"user_id":"100","username":"creator","followers_count":0}
                        """ : """
                        {"error":{"code":190}}
                        """;
                case "/v25.0/100/media" -> request.contains("media_product_type") ? """
                        {"error":{"code":100}}
                        """ : """
                        {"data":[{"id":"101","permalink":"https://www.instagram.com/reel/example/"}]}
                        """;
                default -> """
                        {"data":[]}
                        """;
            };
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(body.contains("\"error\"") ? 400 : 200, bytes.length);
            try (exchange; var out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        });
        server.start();
        URI origin = URI.create("http://127.0.0.1:" + server.getAddress().getPort());
        client = new InstagramClient(new ObjectMapper(), "123", "secret", callback, "v25.0", origin,
                origin.resolve("/oauth/access_token"));
    }

    @AfterEach
    void stop() {
        server.stop(0);
    }

    @Test
    void authorizationUsesInstagramWithoutFacebook() {
        assertThat(client.authorize("one-time", true).toString()).startsWith("https://www.instagram.com/oauth/authorize?")
                .contains("client_id=123", "state=one-time", "enable_fb_login=false", "force_reauth=true",
                        "scope=instagram_business_basic%2Cinstagram_business_manage_insights")
                .doesNotContain("secret");
    }

    @Test
    void documentedTokenExchangeAndRefresh() {
        InstagramClient.Token token = client.exchange("code+with space");
        assertThat(token).isEqualTo(new InstagramClient.Token("long", 5184000));
        assertThat(upstreamRequest.get()).contains("grant_type=ig_exchange_token", "client_secret=secret");
        assertThat(client.refresh(token.value()).value()).isEqualTo("refreshed");
        assertThat(upstreamRequest.get()).contains("/refresh_access_token?", "grant_type=ig_refresh_token",
                "access_token=long");
    }

    @Test
    void authenticatesGraphRequestsAndEncodesCursor() {
        assertThat(client.profile("long").path("followers_count").asInt(-1)).isZero();
        assertThat(upstreamRequest.get()).contains("Bearer long").doesNotContain("access_token");
        assertThat(client.media("100", "long", "next+page&limit=1").path("data").get(0).path("id").asText())
                .isEqualTo("101");
        assertThat(upstreamRequest.get()).contains("/v25.0/100/media?", "after=next%2Bpage%26limit%3D1")
                .doesNotContain("media_product_type");
    }

    @Test
    void expiredCredentialBecomesReconnectError() {
        assertThatThrownBy(() -> client.profile("expired")).isInstanceOf(StudioError.class)
                .hasMessage("instagram_reconnect_required");
    }
}
