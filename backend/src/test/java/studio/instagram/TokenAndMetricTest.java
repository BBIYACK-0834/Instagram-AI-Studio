package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.Base64;
import org.junit.jupiter.api.Test;

class TokenAndMetricTest {
    @Test
    void encryptsWithRandomNonceAndBindsCiphertextToAccount() {
        TokenCipher cipher = new TokenCipher(Base64.getEncoder().encodeToString(new byte[32]));
        String one = cipher.encrypt("123", "instagram-token");
        String two = cipher.encrypt("123", "instagram-token");
        assertThat(one).isNotEqualTo(two).doesNotContain("instagram-token");
        assertThat(cipher.decrypt("123", one)).isEqualTo("instagram-token");
        assertThatThrownBy(() -> cipher.decrypt("124", one)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void acceptsAnExplicitZeroButKeepsMissingMetricsUnavailable() throws Exception {
        var response = new ObjectMapper().readTree("""
                {"data":[{"name":"views","values":[{"value":0}]},
                {"name":"reach","total_value":{"value":8}},{"name":"shares","values":[]}]}
                """);
        assertThat(InstagramData.readMetric(response, "views").value().asInt(-1)).isZero();
        assertThat(InstagramData.readMetric(response, "reach").value().asInt()).isEqualTo(8);
        assertThat(InstagramData.readMetric(response, "shares")).isEqualTo(new InstagramData.Metric(null, "unavailable"));
    }
}
