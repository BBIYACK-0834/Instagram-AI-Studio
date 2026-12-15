package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

final class PerformanceScore {
    private PerformanceScore() {}

    private static final Map<String, Integer> REEL_WEIGHTS = Map.of(
            "shares", 40, "retention_rate", 30, "saved", 15, "reach", 10, "engagement", 5, "follows", 0);
    private static final Map<String, Integer> FEED_WEIGHTS = Map.of(
            "saved", 35, "shares", 25, "follows", 20, "reach", 15, "engagement", 5, "retention_rate", 0);

    static Map<String, Object> evaluate(JsonNode current, List<JsonNode> peers, JsonNode weights) {
        return evaluate(current, peers, weights, null);
    }

    static Map<String, Object> evaluate(JsonNode current, List<JsonNode> peers, JsonNode weights, String format) {
        Map<String, Object> result = new LinkedHashMap<>();
        Map<String, Object> available = new LinkedHashMap<>();
        Map<String, Integer> effectiveWeights = resolveWeights(weights, format);
        double weighted = 0;
        int coverage = 0;
        for (String key : ContentStudio.WEIGHTS) {
            int weight = effectiveWeights.getOrDefault(key, 0);
            if (weight <= 0) continue;
            Double rate = rate(current, key);
            if (rate == null) continue;
            List<Double> comparable = peers.stream().map(peer -> rate(peer, key)).filter(Objects::nonNull).toList();
            if (comparable.size() < 3) continue;
            long lower = comparable.stream().filter(value -> value < rate).count();
            long tied = comparable.stream().filter(value -> Double.compare(value, rate) == 0).count();
            double normalized = 100.0 * (lower + tied / 2.0) / comparable.size();
            available.put(key, Map.of("value", rate, "percentile", normalized, "sample", comparable.size()));
            weighted += normalized * weight;
            coverage += weight;
        }
        result.put("score", coverage == 0 ? null : Math.round(weighted / coverage * 10) / 10.0);
        result.put("configuredWeightCoverage", coverage);
        result.put("comparablePosts", peers.size());
        result.put("scoringProfile", format == null ? "CUSTOM" : isDefaultWeights(weights)
                ? ("REEL".equalsIgnoreCase(format) ? "REEL" : "FEED") : "CUSTOM");
        result.put("metrics", available);
        return result;
    }

    private static boolean isDefaultWeights(JsonNode weights) {
        if (weights == null || !weights.isObject()) return true;
        for (int i = 0; i < ContentStudio.WEIGHTS.size(); i++) {
            String key = ContentStudio.WEIGHTS.get(i);
            if (!weights.has(key) || weights.path(key).asInt(-1) != ContentStudio.DEFAULT_WEIGHTS.get(i)) {
                return false;
            }
        }
        return true;
    }

    private static Map<String, Integer> resolveWeights(JsonNode weights, String format) {
        if (format != null && !format.isBlank() && isDefaultWeights(weights)) {
            return "REEL".equalsIgnoreCase(format) ? REEL_WEIGHTS : FEED_WEIGHTS;
        }
        Map<String, Integer> custom = new LinkedHashMap<>();
        for (String key : ContentStudio.WEIGHTS) {
            custom.put(key, weights == null ? 0 : weights.path(key).asInt(0));
        }
        return custom;
    }

    private static Double rate(JsonNode row, String key) {
        Double reach = value(row, "reach");
        if ("reach".equals(key)) return reach;
        if ("retention_rate".equals(key)) {
            Double direct = value(row, key);
            return direct != null ? direct : value(row, "ig_reels_avg_watch_time");
        }
        if (reach == null || reach <= 0) return null;
        if ("engagement".equals(key)) {
            Double likes = value(row, "likes");
            Double comments = value(row, "comments");
            return likes == null || comments == null ? null : (likes + comments) / reach;
        }
        Double raw = value(row, key);
        return raw == null ? null : raw / reach;
    }

    private static Double value(JsonNode row, String key) {
        JsonNode metric = row.path(key);
        JsonNode value = metric.path("value");
        return "available".equals(metric.path("status").asText()) && value.isNumber() && value.asDouble() >= 0
                ? value.asDouble() : null;
    }
}
