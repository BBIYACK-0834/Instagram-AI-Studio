package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.junit.jupiter.api.Test;

class PerformanceScoreTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void onlyWeightsAvailableMetricsAgainstAdequateSamples() throws Exception {
        var weights = json.readTree("{\"reach\":15,\"saved\":25,\"shares\":25}");
        JsonNode current = metrics(20, 0);
        assertThat(PerformanceScore.evaluate(current, List.of(metrics(10, 1)), weights).get("score")).isNull();
        var result = PerformanceScore.evaluate(current, List.of(metrics(10, 1), metrics(20, 1), metrics(30, 1)), weights);
        assertThat(result.get("score")).isEqualTo(18.8);
        assertThat(result.get("configuredWeightCoverage")).isEqualTo(40);
    }

    @Test
    void reelFormatUsesWatchTimeAndSharesWeightsWhileCarouselPrioritizesSaves() throws Exception {
        var defaults = json.readTree("{\"shares\":25,\"saved\":25,\"follows\":20,\"reach\":15,\"retention_rate\":10,\"engagement\":5}");
        var reelPeers = List.of(
                reelMetrics(100, 1, 2, 4000),
                reelMetrics(100, 2, 2, 6000),
                reelMetrics(100, 3, 2, 8000));
        var strongReel = reelMetrics(100, 8, 2, 11000);
        var reelEval = PerformanceScore.evaluate(strongReel, reelPeers, defaults, "REEL");
        assertThat(reelEval.get("scoringProfile")).isEqualTo("REEL");
        assertThat(reelEval.get("configuredWeightCoverage")).isEqualTo(95);
        assertThat((Double) reelEval.get("score")).isGreaterThan(80.0);

        var feedEval = PerformanceScore.evaluate(strongReel, reelPeers, defaults, "CAROUSEL");
        assertThat(feedEval.get("scoringProfile")).isEqualTo("FEED");
        assertThat(feedEval.get("configuredWeightCoverage")).isEqualTo(75);
    }

    private JsonNode reelMetrics(int reach, int shares, int saves, int watchMs) throws Exception {
        return json.readTree("""
                {"reach":{"value":%d,"status":"available"},"shares":{"value":%d,"status":"available"},
                 "saved":{"value":%d,"status":"available"},"ig_reels_avg_watch_time":{"value":%d,"status":"available"},
                 "retention_rate":{"value":null,"status":"unsupported"}}
                """.formatted(reach, shares, saves, watchMs));
    }

    private JsonNode metrics(int reach, int saves) throws Exception {
        return json.readTree("""
                {"reach":{"value":%d,"status":"available"},"saved":{"value":%d,"status":"available"},
                 "shares":{"value":0,"status":"unavailable"}}
                """.formatted(reach, saves));
    }
}
