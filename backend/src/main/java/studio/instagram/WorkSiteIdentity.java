package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;
import java.time.Instant;
import java.util.Base64;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
class WorkSiteIdentity {
    private final ObjectMapper json;
    private final String issuer;
    private final PublicKey key;

    WorkSiteIdentity(ObjectMapper json, @Value("${STUDIO_WORK_SITE_ORIGIN:}") String issuer,
                     @Value("${STUDIO_WORK_SITE_PUBLIC_KEY:}") String encoded) {
        this.json = json;
        this.issuer = issuer;
        if (issuer.isBlank() && encoded.isBlank()) {
            key = null;
        } else {
            try {
                var uri = java.net.URI.create(issuer);
                if (!"https".equals(uri.getScheme()) || uri.getHost() == null
                        || !issuer.equals("https://" + uri.getHost())) {
                    throw new IllegalArgumentException("Invalid Work Site origin");
                }
                key = KeyFactory.getInstance("EC").generatePublic(
                        new X509EncodedKeySpec(Base64.getDecoder().decode(encoded)));
            } catch (GeneralSecurityException | IllegalArgumentException ex) {
                throw new IllegalArgumentException("Invalid Work Site configuration", ex);
            }
        }
    }

    String issuer() {
        return issuer;
    }

    JsonNode verify(String proof, String scope) {
        if (key == null) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "work_site_not_configured");
        if (proof.length() > 4096 || !proof.matches("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]{86}")) throw invalid();
        int separator = proof.indexOf('.');
        String payload = proof.substring(0, separator);
        try {
            var verifier = Signature.getInstance("SHA256withECDSAinP1363Format");
            verifier.initVerify(key);
            verifier.update(payload.getBytes(StandardCharsets.US_ASCII));
            if (!verifier.verify(Base64.getUrlDecoder().decode(proof.substring(separator + 1)))) throw invalid();
            var claims = json.readTree(Base64.getUrlDecoder().decode(payload));
            long now = Instant.now().getEpochSecond();
            long expiry = claims.path("exp").asLong();
            if (!issuer.equals(claims.path("iss").asText()) || !"instagram-ai-studio".equals(claims.path("aud").asText())
                    || !scope.equals(claims.path("scope").asText()) || expiry <= now || expiry > now + 605
                    || !claims.path("sub").asText().matches("[A-Za-z0-9_.:@-]{1,255}")) throw invalid();
            return claims;
        } catch (GeneralSecurityException | IllegalArgumentException | IOException ex) {
            throw invalid();
        }
    }

    private static StudioError invalid() {
        return new StudioError(HttpStatus.FORBIDDEN, "invalid_work_site_proof");
    }
}
