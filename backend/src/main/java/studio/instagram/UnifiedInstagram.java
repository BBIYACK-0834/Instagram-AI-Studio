package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Map;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
class UnifiedInstagram {
    private static final URI FACEBOOK_GRAPH = URI.create("https://graph.facebook.com");
    private static final URI LOGIN = URI.create("https://www.facebook.com/dialog/oauth");
    private final String appId;
    private final String secret;
    private final String configId;
    private final String redirectUri;
    private final InstagramClient api;

    @Autowired
    UnifiedInstagram(ObjectMapper json, @Value("${INSTAGRAM_UNIFIED_APP_ID:}") String appId,
                     @Value("${INSTAGRAM_UNIFIED_APP_SECRET:}") String secret,
                     @Value("${INSTAGRAM_UNIFIED_CONFIG_ID:}") String configId,
                     @Value("${INSTAGRAM_REDIRECT_URI:}") String redirectUri,
                     @Value("${INSTAGRAM_UNIFIED_GRAPH_VERSION:v27.0}") String version) {
        this(json, appId, secret, configId, redirectUri, version, FACEBOOK_GRAPH);
    }

    UnifiedInstagram(ObjectMapper json, String appId, String secret, String configId, String redirectUri,
                     String version, URI origin) {
        this.appId = appId;
        this.secret = secret;
        this.configId = configId;
        this.redirectUri = redirectUri;
        this.api = new InstagramClient(json, "", "", redirectUri, version, origin, origin.resolve("/oauth/access_token"));
    }

    boolean enabled() {
        return !appId.isBlank() || !secret.isBlank() || !configId.isBlank();
    }

    boolean configured() {
        return appId.matches("[0-9]+") && !secret.isBlank() && configId.matches("[0-9]+") && callbackUrl() != null;
    }

    String callbackUrl() {
        return InstagramClient.callbackUrl(redirectUri);
    }

    URI authorize(String state) {
        if (!configured()) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "meta_not_configured");
        return InstagramClient.withQuery(LOGIN, Map.of("client_id", appId, "config_id", configId,
                "redirect_uri", redirectUri, "response_type", "code", "override_default_response_type", "true",
                "prompt", "login", "state", state));
    }

    Connection connect(String code, String expectedId) {
        if (!configured()) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "meta_not_configured");
        JsonNode response = api.unifiedGraph("oauth/access_token",
                Map.of("client_id", appId, "client_secret", secret, "redirect_uri", redirectUri, "code", code), null);
        String token = InstagramClient.required(response, "access_token");
        String businessId = InstagramClient.required(api.unifiedGraph("me", Map.of("fields", "client_business_id"), token),
                "client_business_id");
        InstagramClient.requireId(businessId);
        JsonNode account = assignedAccount(token);
        String accountId = InstagramClient.required(account, "id");
        InstagramClient.requireId(accountId);
        if (expectedId != null && !expectedId.equals(accountId)) {
            throw new StudioError(HttpStatus.CONFLICT, "wrong_instagram_account");
        }
        String username = InstagramClient.required(account, "username");
        OffsetDateTime expiry = expiresAt(token, response.path("expires_in").asLong());
        return new Connection(accountId, username, token, expiry, businessId, configId);
    }

    private JsonNode assignedAccount(String token) {
        JsonNode response = api.unifiedGraph("me/assigned_instagram_accounts", Map.of("fields", "id,username", "limit", "2"), token);
        JsonNode accounts = response.path("data");
        if (!accounts.isArray()) throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
        if (accounts.isEmpty()) throw new StudioError(HttpStatus.CONFLICT, "instagram_no_shared_account");
        if (accounts.size() != 1 || response.path("paging").hasNonNull("next")) {
            throw new StudioError(HttpStatus.CONFLICT, "instagram_share_one_account");
        }
        return accounts.get(0);
    }

    private OffsetDateTime expiresAt(String token, long reportedLifetime) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        JsonNode data;
        try {
            data = api.unifiedGraph("debug_token", Map.of("input_token", token), appId + "|" + secret).path("data");
        } catch (StudioError ex) {
            // The exchange and authenticated account lookup already succeeded. Token metadata can be temporarily unavailable.
            if (ex.status != HttpStatus.BAD_GATEWAY && ex.status != HttpStatus.SERVICE_UNAVAILABLE) throw ex;
            return reportedLifetime > 0 ? now.plusSeconds(reportedLifetime) : null;
        }
        if (!data.path("is_valid").asBoolean() || !appId.equals(data.path("app_id").asText())) {
            throw new StudioError(HttpStatus.CONFLICT, "instagram_reconnect_required");
        }
        long expires = data.path("expires_at").asLong();
        long accessExpires = data.path("data_access_expires_at").asLong();
        if (!data.hasNonNull("expires_at") && reportedLifetime > 0) expires = now.toEpochSecond() + reportedLifetime;
        if (accessExpires > 0 && (expires <= 0 || accessExpires < expires)) expires = accessExpires;
        if (expires <= 0) return null;
        if (expires <= now.toEpochSecond()) throw new StudioError(HttpStatus.CONFLICT, "instagram_reconnect_required");
        return OffsetDateTime.ofInstant(java.time.Instant.ofEpochSecond(expires), ZoneOffset.UTC);
    }

    InstagramClient api() {
        return api;
    }

    record Connection(String account, String username, String token, OffsetDateTime expiresAt,
                      String businessId, String configId) {}
}
