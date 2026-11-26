package studio.instagram;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
class TokenCipher {
    private final SecretKeySpec key;
    private final SecureRandom random = new SecureRandom();

    TokenCipher(@Value("${TOKEN_ENCRYPTION_KEY:}") String encodedKey) {
        byte[] bytes = Base64.getDecoder().decode(encodedKey);
        if (bytes.length != 32) {
            throw new IllegalArgumentException("TOKEN_ENCRYPTION_KEY must encode 32 random bytes");
        }
        key = new SecretKeySpec(bytes, "AES");
    }

    String encrypt(String accountId, String token) {
        byte[] nonce = new byte[12];
        random.nextBytes(nonce);
        byte[] encrypted = transform(Cipher.ENCRYPT_MODE, accountId, nonce, token.getBytes(StandardCharsets.UTF_8));
        return Base64.getEncoder().encodeToString(ByteBuffer.allocate(nonce.length + encrypted.length)
                .put(nonce).put(encrypted).array());
    }

    String decrypt(String accountId, String value) {
        ByteBuffer input = ByteBuffer.wrap(Base64.getDecoder().decode(value));
        byte[] nonce = new byte[12];
        input.get(nonce);
        byte[] encrypted = new byte[input.remaining()];
        input.get(encrypted);
        return new String(transform(Cipher.DECRYPT_MODE, accountId, nonce, encrypted), StandardCharsets.UTF_8);
    }

    private byte[] transform(int mode, String accountId, byte[] nonce, byte[] input) {
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(mode, key, new GCMParameterSpec(128, nonce));
            cipher.updateAAD(accountId.getBytes(StandardCharsets.UTF_8));
            return cipher.doFinal(input);
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("Instagram token encryption or decryption failed");
        }
    }
}
