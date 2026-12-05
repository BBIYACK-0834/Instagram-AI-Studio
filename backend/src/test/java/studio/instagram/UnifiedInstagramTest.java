package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

@ExtendWith(OutputCaptureExtension.class)
class UnifiedInstagramTest {
    private HttpServer server;
    private UnifiedInstagram client;
    private final AtomicReference<String> assigned = new AtomicReference<>(
            "{\"data\":[{\"id\":\"789\",\"username\":\"yagi_bbi\"}]}");
    private final AtomicReference<String> debug = new AtomicReference<>(
            "{\"data\":{\"is_valid\":true,\"app_id\":\"123\",\"expires_at\":0}}");
    private final AtomicReference<String> exchangeBody = new AtomicReference<>("{\"access_token\":\"bisu-token\"}");
    private final AtomicReference<String> exchangeQuery = new AtomicReference<>();

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", this::respond);
        server.start();
        URI origin = URI.create("http://127.0.0.1:" + server.getAddress().getPort());
        client = new UnifiedInstagram(new ObjectMapper(), "123", "secret", "456",
                "https://studio.example/api/oauth/instagram/callback", "v27.0", origin);
    }

    @AfterEach
    void stop() {
        server.stop(0);
    }

    private void respond(HttpExchange exchange) throws IOException {
        String authorization = exchange.getRequestHeaders().getFirst("Authorization");
        String body = switch (exchange.getRequestURI().getPath()) {
            case "/v27.0/oauth/access_token" -> {
                exchangeQuery.set(exchange.getRequestURI().getRawQuery());
                yield exchangeBody.get();
            }
            case "/v27.0/debug_token" -> "Bearer 123|secret".equals(authorization) ? debug.get() : "{}";
            case "/v27.0/me" -> "Bearer bisu-token".equals(authorization) ? "{\"client_business_id\":\"123456\"}" : "{}";
            case "/v27.0/me/assigned_instagram_accounts" -> "Bearer bisu-token".equals(authorization) ? assigned.get() : "{}";
            case "/v27.0/789" -> "{\"error\":{\"code\":1}}";
            case "/v27.0/789/media" -> "{\"data\":[{\"id\":\"987\"}]}";
            default -> "{}";
        };
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.sendResponseHeaders(body.contains("\"error\":") ? 400 : 200, bytes.length);
        try (exchange; var output = exchange.getResponseBody()) {
            output.write(bytes);
        }
    }

    @Test
    void authorizesWithConfigurationAndReadsTheAssignedProfessionalAccount() {
        assertThat(client.authorize("one-time").toString()).startsWith("https://www.facebook.com/dialog/oauth?")
                .contains("client_id=123", "config_id=456", "state=one-time", "prompt=login", "response_type=code")
                .contains("redirect_uri=https%3A%2F%2Fstudio.example", "override_default_response_type=true")
                .doesNotContain("scope", "secret");
        var connection = client.connect("example+code", "789");
        assertThat(exchangeQuery.get()).contains("client_id=123", "client_secret=secret", "code=example%2Bcode",
                "redirect_uri=https%3A%2F%2Fstudio.example%2Fapi%2Foauth%2Finstagram%2Fcallback");
        assertThat(connection.account()).isEqualTo("789");
        assertThat(connection.username()).isEqualTo("yagi_bbi");
        assertThat(connection.businessId()).isEqualTo("123456");
        assertThat(connection.configId()).isEqualTo("456");
        assertThat(connection.expiresAt()).isNull();
        assertThat(client.api().media(connection.account(), connection.token(), null).path("data").size()).isEqualTo(1);
    }

    @Test
    void checksTokenExpiryAndRejectsAnUnexpectedOrAmbiguousAccount() {
        long expiry = Instant.now().plusSeconds(3600).getEpochSecond();
        debug.set("""
                {"data":{"is_valid":true,"app_id":"123","expires_at":0,"data_access_expires_at":%d}}
                """.formatted(expiry));
        assertThat(client.connect("code", null).expiresAt().toInstant()).isEqualTo(Instant.ofEpochSecond(expiry));
        assertThatThrownBy(() -> client.connect("code", "111")).hasMessage("wrong_instagram_account");
        assigned.set("{\"data\":[{\"id\":\"789\"},{\"id\":\"790\"}]}");
        assertThatThrownBy(() -> client.connect("code", null)).hasMessage("instagram_share_one_account");
        assigned.set("{\"data\":[]}");
        assertThatThrownBy(() -> client.connect("code", null)).hasMessage("instagram_no_shared_account");
    }

    @Test
    void acceptsTemporaryMetadataFailureWithoutAcceptingInvalidTokensOrAccounts() {
        debug.set("{\"error\":{\"code\":1,\"error_subcode\":99}}");
        assertThat(client.connect("code", null).expiresAt()).isNull();
        assigned.set("{\"error\":{\"code\":1}}");
        assertThatThrownBy(() -> client.connect("code", null)).hasMessage("instagram_request_failed");
        assigned.set("{\"data\":[{\"id\":\"789\",\"username\":\"yagi_bbi\"}]}");
        debug.set("{\"data\":{\"is_valid\":false,\"app_id\":\"123\"}}");
        assertThatThrownBy(() -> client.connect("code", null)).hasMessage("instagram_reconnect_required");
    }

    @Test
    void reportsKnownExchangeErrorsWithoutLoggingProviderMessageOrRequestSecrets(CapturedOutput output) {
        exchangeBody.set("""
                {"error":{"code":1,"message":"Error validating client secret. sample-sensitive-text", "fbtrace_id":"Valid_Trace123"}}
                """);
        assertThatThrownBy(() -> client.connect("private-code", null)).hasMessage("meta_oauth_credentials_invalid");
        assertThat(output.getAll()).contains("operation=oauth/access_token", "trace=Valid_Trace123")
                .doesNotContain("sample-sensitive-text", "private-code", "client_secret=");

        exchangeBody.set("{\"error\":{\"code\":100,\"message\":\"redirect_uri must match\"}}");
        assertThatThrownBy(() -> client.connect("code", null)).hasMessage("meta_oauth_redirect_invalid");
    }
}
