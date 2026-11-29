package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

final class PerformanceScore {
    private PerformanceScore() {}

    static Map<String, Object> evaluate(JsonNode current, List<JsonNode> peers, JsonNode weights) {
        Map<String, Object> result = new LinkedHashMap<>();
        Map<String, Object> available = new LinkedHashMap<>();
        double weighted = 0;
        int coverage = 0;
        for (String key : ContentStudio.WEIGHTS) {
            Double rate = rate(current, key);
            if (rate == null) continue;
            List<Double> comparable = peers.stream().map(peer -> rate(peer, key)).filter(Objects::nonNull).toList();
            if (comparable.size() < 3) continue;
            long lower = comparable.stream().filter(value -> value < rate).count();
            long tied = comparable.stream().filter(value -> Double.compare(value, rate) == 0).count();
            double normalized = 100.0 * (lower + tied / 2.0) / comparable.size();
            int weight = weights.path(key).asInt();
            available.put(key, Map.of("value", rate, "percentile", normalized, "sample", comparable.size()));
            weighted += normalized * weight;
            coverage += weight;
        }
        result.put("score", coverage == 0 ? null : Math.round(weighted / coverage * 10) / 10.0);
        result.put("configuredWeightCoverage", coverage);
        result.put("comparablePosts", peers.size());
        result.put("metrics", available);
        return result;
    }

    private static Double rate(JsonNode row, String key) {
        Double reach = value(row, "reach");
        if ("reach".equals(key)) return reach;
        if ("retention_rate".equals(key)) return value(row, key);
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
