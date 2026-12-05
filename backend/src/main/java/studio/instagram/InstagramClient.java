package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
class InstagramClient {
    private static final Logger LOG = LoggerFactory.getLogger(InstagramClient.class);
    private static final String AUTH_URL = "https://www.instagram.com/oauth/authorize";
    private static final String SCOPES = "instagram_business_basic,instagram_business_manage_insights";
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    private final ObjectMapper json;
    private final String appId;
    private final String secret;
    private final String redirectUri;
    private final String version;
    private final URI graph;
    private final URI tokenEndpoint;
    @Value("${STUDIO_PUBLISH_ENABLED:false}")
    private boolean publishEnabled;

    @Autowired
    InstagramClient(ObjectMapper json, @Value("${INSTAGRAM_APP_ID:}") String appId,
            @Value("${INSTAGRAM_APP_SECRET:}") String secret,
            @Value("${INSTAGRAM_REDIRECT_URI:}") String redirectUri,
            @Value("${INSTAGRAM_GRAPH_VERSION:v25.0}") String version) {
        this(json, appId, secret, redirectUri, version, URI.create("https://graph.instagram.com"),
                URI.create("https://api.instagram.com/oauth/access_token"));
    }

    InstagramClient(ObjectMapper json, String appId, String secret, String redirectUri, String version, URI graph,
            URI tokenEndpoint) {
        if (!version.matches("v[0-9]+\\.[0-9]+")) {
            throw new IllegalArgumentException("INSTAGRAM_GRAPH_VERSION must have the form v25.0");
        }
        this.json = json;
        this.appId = appId;
        this.secret = secret;
        this.redirectUri = redirectUri;
        this.version = version;
        this.graph = graph;
        this.tokenEndpoint = tokenEndpoint;
    }

    boolean configured() {
        return appId.matches("[0-9]+") && !secret.isBlank() && publicCallbackUrl() != null;
    }

    String publicCallbackUrl() {
        return callbackUrl(redirectUri);
    }

    static String callbackUrl(String redirectUri) {
        try {
            URI uri = URI.create(redirectUri);
            boolean valid = "https".equals(uri.getScheme()) && uri.getHost() != null
                    && uri.getRawQuery() == null && uri.getRawFragment() == null && uri.getRawUserInfo() == null
                    && "/api/oauth/instagram/callback".equals(uri.getRawPath());
            return valid ? redirectUri : null;
        } catch (IllegalArgumentException ex) {
            return null;
        }
    }

    URI authorize(String state, boolean forceReauth) {
        if (!configured()) {
            throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "meta_not_configured");
        }
        return withQuery(URI.create(AUTH_URL), Map.of("client_id", appId, "redirect_uri", redirectUri,
                "response_type", "code", "scope", publishEnabled ? SCOPES + ",instagram_business_content_publishing" : SCOPES, "state", state, "enable_fb_login", "false",
                "force_reauth", Boolean.toString(forceReauth)));
    }

    Token exchange(String code) {
        String form = query(Map.of("client_id", appId, "client_secret", secret, "grant_type", "authorization_code",
                "redirect_uri", redirectUri, "code", code));
        JsonNode response = send(HttpRequest.newBuilder(tokenEndpoint)
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString(form)));
        JsonNode shortLived = response.path("data").isArray() ? response.path("data").path(0) : response;
        return token(get(graph.resolve("/access_token"), Map.of("grant_type", "ig_exchange_token",
                "client_secret", secret, "access_token", required(shortLived, "access_token")), null));
    }

    Token refresh(String token) {
        return token(get(graph.resolve("/refresh_access_token"),
                Map.of("grant_type", "ig_refresh_token", "access_token", token), null));
    }

    JsonNode profile(String token) {
        return graph("me", Map.of("fields",
                "user_id,username,name,profile_picture_url,followers_count,follows_count,media_count"), token);
    }

    JsonNode profile(String account, String token) {
        requireId(account);
        return graph(account, Map.of("fields",
                "id,username,name,profile_picture_url,followers_count,follows_count,media_count"), token);
    }

    JsonNode media(String instagramId, String token, String after) {
        String fields = "id,media_type,media_url,thumbnail_url,permalink,timestamp,like_count,comments_count";
        Map<String,String> params = new LinkedHashMap<>();
        params.put("fields", fields);
        params.put("limit", "24");
        if (after != null) params.put("after", after);
        return mediaFields(instagramId + "/media", params, "caption,media_product_type", token);
    }

    JsonNode mediaDetail(String id, String token) {
        requireId(id);
        return mediaFields(id, Map.of("fields", "id,owner,media_type,permalink"), "media_product_type", token);
    }

    private JsonNode mediaFields(String path, Map<String,String> fields, String optional, String token) {
        Map<String,String> expanded = new LinkedHashMap<>(fields);
        expanded.put("fields", fields.get("fields") + "," + optional);
        try {
            return graph(path, expanded, token);
        } catch (StudioError ex) {
            if (!"instagram_invalid_parameter".equals(ex.code)) throw ex;
            // Instagram Login can reject fields that are only available through Facebook Login.
            return graph(path, fields, token);
        }
    }

    JsonNode insight(String mediaId, String metric, String token) {
        return graph(mediaId + "/insights", Map.of("metric", metric), token);
    }

    JsonNode audience(String account, String token) {
        return graph(account + "/insights", Map.of("metric", "follower_demographics", "metric_type", "total_value",
                "period", "lifetime", "timeframe", "last_30_days", "breakdown", "age"), token);
    }

    String createContainer(String account, Map<String, String> parameters, String token) {
        return responseId(post(account + "/media", parameters, token));
    }

    String containerStatus(String id, String token) {
        requireId(id);
        return required(graph(id, Map.of("fields", "status_code"), token), "status_code");
    }

    String publish(String account, String containerId, String token) {
        return responseId(post(account + "/media_publish", Map.of("creation_id", containerId), token));
    }

    JsonNode verifyPublishedMedia(String id, String token) {
        requireId(id);
        return graph(id, Map.of("fields", "id,owner,permalink,timestamp,caption,media_product_type"), token);
    }

    private String responseId(JsonNode response) {
        String id = required(response, "id");
        requireId(id);
        return id;
    }

    private JsonNode post(String path, Map<String, String> params, String token) {
        return send(HttpRequest.newBuilder(graph.resolve("/" + version + "/" + path))
                .header("Authorization", "Bearer " + token)
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString(query(params))));
    }

    JsonNode graph(String path, Map<String, String> params, String token) {
        return get(graph.resolve("/" + version + "/" + path), params, token);
    }

    JsonNode unifiedGraph(String path, Map<String, String> params, String token) {
        return get(graph.resolve("/" + version + "/" + path), params, token, path);
    }

    private JsonNode get(URI uri, Map<String, String> params, String token) {
        return get(uri, params, token, null);
    }

    private JsonNode get(URI uri, Map<String, String> params, String token, String operation) {
        HttpRequest.Builder request = HttpRequest.newBuilder(withQuery(uri, params)).GET();
        if (token != null) {
            request.header("Authorization", "Bearer " + token);
        }
        return send(request, operation);
    }

    private JsonNode send(HttpRequest.Builder request) {
        return send(request, null);
    }

    private JsonNode send(HttpRequest.Builder request, String operation) {
        try {
            HttpResponse<String> response = http.send(request.timeout(Duration.ofSeconds(12)).build(),
                    HttpResponse.BodyHandlers.ofString());
            JsonNode body = json.readTree(response.body());
            if (body == null || !body.isObject()) {
                throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
            }
            if (response.statusCode() >= 400 || body.has("error") || body.has("error_type")) {
                JsonNode error = body.path("error");
                int code = error.path("code").asInt(body.path("code").asInt());
                if (operation != null) {
                    String trace = error.path("fbtrace_id").asText();
                    LOG.warn("Instagram Unified Login: operation={} http={} metaCode={} metaSubcode={} trace={}",
                            operation, response.statusCode(), code, error.path("error_subcode").asInt(),
                            trace.matches("[A-Za-z0-9_-]{8,64}") ? trace : "unavailable");
                    if ("oauth/access_token".equals(operation)) {
                        String message = error.path("message").asText().toLowerCase(Locale.ROOT);
                        if (message.contains("error validating client secret") || message.contains("invalid client secret")) {
                            throw new StudioError(HttpStatus.BAD_GATEWAY, "meta_oauth_credentials_invalid");
                        }
                        if (message.contains("redirect_uri") || message.contains("redirect uri")) {
                            throw new StudioError(HttpStatus.BAD_GATEWAY, "meta_oauth_redirect_invalid");
                        }
                    }
                }
                if (code == 190 || code == 102 || response.statusCode() == 401) {
                    throw new StudioError(HttpStatus.CONFLICT, "instagram_reconnect_required");
                }
                if (code == 10 || code == 200 || response.statusCode() == 403) {
                    throw new StudioError(HttpStatus.FORBIDDEN, "instagram_permission_missing");
                }
                if (code == 4 || code == 17 || code == 32 || code == 613 || response.statusCode() == 429) {
                    throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "instagram_rate_limited");
                }
                if (code == 100) {
                    throw new StudioError(HttpStatus.BAD_REQUEST, "instagram_invalid_parameter");
                }
                throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_request_failed");
            }
            return body;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "instagram_unreachable");
        } catch (IOException ex) {
            throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_unreachable");
        }
    }

    static String required(JsonNode node, String field) {
        String value = node.path(field).asText();
        if (value.isBlank()) {
            throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
        }
        return value;
    }

    static void requireId(String value) {
        if (!value.matches("[0-9]{1,40}")) {
            throw new StudioError(HttpStatus.BAD_REQUEST, "invalid_instagram_id");
        }
    }

    private Token token(JsonNode response) {
        long seconds = response.path("expires_in").asLong();
        if (seconds <= 0) {
            throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
        }
        return new Token(required(response, "access_token"), seconds);
    }

    static URI withQuery(URI uri, Map<String, String> params) {
        return URI.create(uri + "?" + query(params));
    }

    private static String query(Map<String, String> params) {
        return params.entrySet().stream().map(entry -> encode(entry.getKey()) + "=" + encode(entry.getValue()))
                .collect(Collectors.joining("&"));
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }

    record Token(String value, long expiresIn) {}
}
