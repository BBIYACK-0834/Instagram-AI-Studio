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

    private JsonNode metrics(int reach, int saves) throws Exception {
        return json.readTree("""
                {"reach":{"value":%d,"status":"available"},"saved":{"value":%d,"status":"available"},
                 "shares":{"value":0,"status":"unavailable"}}
                """.formatted(reach, saves));
    }
}
