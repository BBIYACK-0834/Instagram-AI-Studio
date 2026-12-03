package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
class ContentWorkerClient {
    private final ObjectMapper json;
    private final String origin;
    private final String key;
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();

    ContentWorkerClient(ObjectMapper json, @Value("${STUDIO_WORKER_URL:http://ai:8000}") String origin,
            @Value("${STUDIO_WORKER_KEY:}") String key) {
        this.json = json;
        this.origin = origin;
        this.key = key;
    }

    JsonNode work(String stage, JsonNode payload) {
        return call("/work/" + stage, payload.toString());
    }

    JsonNode trends() {
        return call("/trends", null);
    }

    String normalizeDraftImage(String selected) {
        var request = json.createObjectNode().put("image", selected);
        return call("/normalize-work-image", request.toString()).path("jpeg").asText();
    }

    String delivery(UUID run, String file) {
        return deliveryRequest(run, file, "{}");
    }

    String delivery(UUID run, String file, byte[] jpeg) {
        if (jpeg == null) throw failure("asset_not_found");
        String body = json.createObjectNode().put("jpeg", java.util.Base64.getEncoder().encodeToString(jpeg)).toString();
        return deliveryRequest(run, file, body);
    }

    private String deliveryRequest(UUID run, String file, String body) {
        String url = call("/delivery/" + run + "/" + file, body).path("url").asText();
        if (!url.startsWith("https://")) {
            throw failure("gcs_delivery_failed");
        }
        return url;
    }

    HttpResponse<InputStream> asset(UUID run, String file, String range) {
        HttpRequest.Builder builder = request("/assets/" + run + "/" + file).GET();
        if (range != null && range.matches("bytes=[0-9]*-[0-9]*")) {
            builder.header("Range", range);
        }
        try {
            HttpResponse<InputStream> response = client.send(builder.build(), HttpResponse.BodyHandlers.ofInputStream());
            if (response.statusCode() == 200 || response.statusCode() == 206 || response.statusCode() == 416) {
                return response;
            }
            response.body().close();
            throw new StudioError(HttpStatus.NOT_FOUND, "asset_not_found");
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw failure("worker_unreachable");
        } catch (IOException ex) {
            throw failure("worker_unreachable");
        }
    }

    private JsonNode call(String path, String body) {
        var builder = request(path);
        if (body == null) {
            builder.GET();
        } else {
            builder.header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body));
        }
        try {
            HttpResponse<String> response = client.send(builder.build(), HttpResponse.BodyHandlers.ofString());
            JsonNode result = json.readTree(response.body());
            if (response.statusCode() >= 400) {
                String code = result.path("detail").asText("worker_request_failed");
                throw failure(code.matches("[a-z_]{1,60}") ? code : "worker_request_failed");
            }
            return result;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw failure("worker_unreachable");
        } catch (IOException ex) {
            throw failure("worker_unreachable");
        }
    }

    private HttpRequest.Builder request(String path) {
        if (key.isBlank()) {
            throw failure("worker_not_configured");
        }
        return HttpRequest.newBuilder(URI.create(origin + path)).timeout(Duration.ofMinutes(45))
                .header("X-Studio-Worker", key);
    }

    private StudioError failure(String code) {
        return new StudioError(HttpStatus.BAD_GATEWAY, code);
    }
}
