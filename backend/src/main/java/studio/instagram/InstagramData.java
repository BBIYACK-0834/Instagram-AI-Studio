package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.net.URI;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

@Service
class InstagramData {
    private static final List<String> COMMON = List.of("views", "reach", "likes", "comments", "shares", "saved");
    private static final List<String> FEED = List.of("follows", "profile_visits");
    private static final List<String> REEL = List.of("ig_reels_avg_watch_time");
    private final Accounts accounts;
    private final InstagramClient instagram;

    InstagramData(Accounts accounts, InstagramClient instagram) {
        this.accounts = accounts;
        this.instagram = instagram;
    }

    JsonNode profile(UUID owner, String account) {
        return accounts.withAccount(owner, account, instagram::profile);
    }

    MediaPage media(UUID owner, String account, String after) {
        if (after != null && (after.isBlank() || after.length() > 2048)) {
            throw new StudioError(HttpStatus.BAD_REQUEST, "invalid_cursor");
        }
        return accounts.withAccount(owner, account, token -> {
            JsonNode response = instagram.media(account, token, after);
            JsonNode items = response.path("data");
            if (!items.isArray()) {
                throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
            }
            for (JsonNode item : items) {
                String type = productType(item);
                if (item instanceof ObjectNode object && !type.isEmpty()) object.put("media_product_type", type);
            }
            JsonNode paging = response.path("paging");
            String next = paging.hasNonNull("next") ? paging.path("cursors").path("after").asText(null) : null;
            // The upstream paging URL can contain credentials. Only return the cursor.
            return new MediaPage(items, next);
        });
    }

    Map<String, Metric> insights(UUID owner, String account, String mediaId) {
        return accounts.withAccount(owner, account, token -> {
            JsonNode media = instagram.mediaDetail(mediaId, token);
            JsonNode creator = media.path("owner");
            if (!account.equals(creator.path("id").asText(creator.asText()))) {
                throw new StudioError(HttpStatus.NOT_FOUND, "media_not_owned");
            }
            String type = productType(media);
            List<String> supported = new ArrayList<>(COMMON);
            switch (type) {
                case "REELS" -> supported.addAll(REEL);
                case "FEED" -> supported.addAll(FEED);
                default -> throw new StudioError(HttpStatus.BAD_REQUEST, "media_type_unsupported");
            }
            Map<String, Metric> result = new LinkedHashMap<>();
            try {
                JsonNode response = instagram.insight(mediaId, String.join(",", supported), token);
                for (String metric : supported) {
                    result.put(metric, readMetric(response, metric));
                }
            } catch (StudioError ex) {
                if (!"instagram_invalid_parameter".equals(ex.code)) {
                    throw ex;
                }
                // Old posts or version-specific metric restrictions can reject the entire batch.
                for (String metric : supported) {
                    try {
                        result.put(metric, readMetric(instagram.insight(mediaId, metric, token), metric));
                    } catch (StudioError single) {
                        if (!"instagram_invalid_parameter".equals(single.code)) {
                            throw single;
                        }
                        result.put(metric, new Metric(null, "unavailable"));
                    }
                }
            }
            REEL.forEach(metric -> result.putIfAbsent(metric, new Metric(null, "unsupported")));
            FEED.forEach(metric -> result.putIfAbsent(metric, new Metric(null, "unsupported")));
            result.put("retention_rate", new Metric(null, "unsupported"));
            return result;
        });
    }

    private static String productType(JsonNode media) {
        String type = media.path("media_product_type").asText();
        if (!type.isBlank()) return type;
        try {
            URI permalink = URI.create(media.path("permalink").asText());
            String host = permalink.getHost();
            if (!"instagram.com".equals(host) && !"www.instagram.com".equals(host)) return "";
            String path = permalink.getPath();
            if (path.startsWith("/reel/") || path.startsWith("/reels/")) return "REELS";
            if (path.startsWith("/p/")) return "FEED";
        } catch (IllegalArgumentException ignored) { }
        return "";
    }

    Map<String, Long> audience(UUID owner, String account) {
        return accounts.withAccount(owner, account, token -> {
            Map<String, Long> buckets = new java.util.TreeMap<>();
            JsonNode response = instagram.audience(account, token);
            for (JsonNode metric : response.path("data")) {
                if (!"follower_demographics".equals(metric.path("name").asText())) continue;
                for (JsonNode breakdown : metric.path("total_value").path("breakdowns")) {
                    if (!"age".equals(breakdown.path("dimension_keys").path(0).asText())) continue;
                    for (JsonNode item : breakdown.path("results")) {
                        String age = item.path("dimension_values").path(0).asText();
                        JsonNode value = item.path("value");
                        if (age.matches("[0-9]{1,3}(-[0-9]{1,3}|[+])") && value.isIntegralNumber() && value.asLong() >= 0) {
                            buckets.put(age, value.asLong());
                        }
                    }
                }
            }
            return buckets;
        });
    }

    static Metric readMetric(JsonNode response, String name) {
        JsonNode data = response.path("data");
        if (!data.isArray()) {
            throw new StudioError(HttpStatus.BAD_GATEWAY, "instagram_invalid_response");
        }
        for (JsonNode metric : data) {
            if (name.equals(metric.path("name").asText())) {
                JsonNode value = metric.path("total_value").path("value");
                if (!value.isNumber()) {
                    value = metric.path("values").path(0).path("value");
                }
                if (value.isNumber()) {
                    return new Metric(value, "available");
                }
            }
        }
        return new Metric(null, "unavailable");
    }

    record MediaPage(JsonNode items, String nextCursor) {}
    record Metric(JsonNode value, String status) {}
}
