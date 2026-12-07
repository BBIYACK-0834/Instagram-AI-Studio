package studio.instagram;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.charset.StandardCharsets;
import java.security.KeyPairGenerator;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.spec.ECGenParameterSpec;
import java.time.Instant;
import java.util.Base64;
import org.junit.jupiter.api.Test;

class WorkSiteIdentityTest {
    @Test
    void acceptsOnlySignedClaimsForThisSiteAndAction() throws Exception {
        var generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        var keys = generator.generateKeyPair();
        var stranger = generator.generateKeyPair();
        String origin = "https://work.example.test";
        var json = new ObjectMapper();
        var verifier = new WorkSiteIdentity(json, origin,
                Base64.getEncoder().encodeToString(keys.getPublic().getEncoded()));
        long now = Instant.now().getEpochSecond();
        var claims = json.createObjectNode().put("iss", origin).put("aud", "instagram-ai-studio")
                .put("sub", "site_user:abc").put("scope", "connect").put("exp", now + 120);
        String valid = sign(keys.getPrivate(), json.writeValueAsBytes(claims));

        assertEquals("site_user:abc", verifier.verify(valid, "connect").path("sub").asText());
        assertThrows(StudioError.class, () -> verifier.verify(valid, "publish"));
        assertThrows(StudioError.class, () -> verifier.verify(
                sign(stranger.getPrivate(), json.writeValueAsBytes(claims)), "connect"));
        assertThrows(StudioError.class, () -> verifier.verify(
                sign(keys.getPrivate(), json.writeValueAsBytes(claims.deepCopy().put("iss", "https://other.example.test"))), "connect"));
        assertThrows(StudioError.class, () -> verifier.verify(
                sign(keys.getPrivate(), json.writeValueAsBytes(claims.deepCopy().put("exp", now - 1))), "connect"));
    }

    private static String sign(PrivateKey key, byte[] claims) throws Exception {
        var encoding = Base64.getUrlEncoder().withoutPadding();
        String payload = encoding.encodeToString(claims);
        var signature = Signature.getInstance("SHA256withECDSAinP1363Format");
        signature.initSign(key);
        signature.update(payload.getBytes(StandardCharsets.US_ASCII));
        return payload + "." + encoding.encodeToString(signature.sign());
    }
}
