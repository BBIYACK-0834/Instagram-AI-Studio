package studio.instagram;

import jakarta.servlet.http.HttpServletRequest;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.List;
import java.util.UUID;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.CacheControl;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

@RestController
class WorkMediaLinks {
    private static final String PATH = "/api/studio/publish-media/";
    private static final Duration LIFETIME = Duration.ofHours(2);
    private final WorkDrafts drafts;
    private final ContentWorkerClient worker;
    private final String origin;
    private final SecretKeySpec signingKey;

    WorkMediaLinks(WorkDrafts drafts, ContentWorkerClient worker,
                   @Value("${STUDIO_PUBLIC_ORIGIN:}") String publicOrigin,
                   @Value("${INSTAGRAM_REDIRECT_URI:}") String redirectUri,
                   @Value("${TOKEN_ENCRYPTION_KEY:}") String encodedKey) {
        this.drafts = drafts;
        this.worker = worker;
        if (publicOrigin.isBlank()) {
            origin = httpsOrigin(redirectUri, false);
        } else {
            origin = httpsOrigin(publicOrigin, true);
            if (origin == null) throw new IllegalArgumentException("STUDIO_PUBLIC_ORIGIN must be an HTTPS origin");
        }
        var root = new SecretKeySpec(Base64.getDecoder().decode(encodedKey), "HmacSHA256");
        signingKey = new SecretKeySpec(hmac(root, "studio-work-media-link-v1"), "HmacSHA256");
    }

    static boolean isSupportedAsset(String file) {
        return WorkDrafts.isImageFile(file) || "reel.mp4".equals(file);
    }

    Link issue(UUID id, String file) {
        if (origin == null) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "studio_public_origin_required");
        if (!isSupportedAsset(file)) throw ContentStudio.bad("invalid_asset");
        Instant expires = Instant.ofEpochSecond(Instant.now().plus(LIFETIME).getEpochSecond());
        String path = PATH + id + "/" + file;
        return new Link(file, origin + path + "?expires=" + expires.getEpochSecond()
                + "&signature=" + sign(path, expires.getEpochSecond()), expires);
    }

    @GetMapping(PATH + "{id}/{file}")
    ResponseEntity<StreamingResponseBody> download(HttpServletRequest request,
                                                   @PathVariable UUID id, @PathVariable String file,
                                                   @RequestParam(defaultValue = "0") long expires,
                                                   @RequestParam(defaultValue = "") String signature,
                                                   @RequestHeader(value = "Range", required = false) String range) {
        ResponseEntity.BodyBuilder missing = ResponseEntity.status(HttpStatus.NOT_FOUND).cacheControl(CacheControl.noStore());
        if (!isSupportedAsset(file) || expires <= Instant.now().getEpochSecond()
                || !signature.matches("[A-Za-z0-9_-]{43}")) return missing.build();
        String expected = sign(PATH + id + "/" + file, expires);
        if (!MessageDigest.isEqual(expected.getBytes(StandardCharsets.US_ASCII), signature.getBytes(StandardCharsets.US_ASCII))) {
            return missing.build();
        }
        if ("reel.mp4".equals(file)) {
            var response = worker.asset(id, file, range);
            var builder = ResponseEntity.status(response.statusCode()).cacheControl(CacheControl.noStore());
            for (String header : List.of("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")) {
                response.headers().firstValue(header).ifPresent(value -> builder.header(header, value));
            }
            if ("HEAD".equalsIgnoreCase(request.getMethod())) {
                try { response.body().close(); } catch (java.io.IOException ignored) { }
                return builder.build();
            }
            return builder.body(output -> {
                try (var source = response.body()) {
                    source.transferTo(output);
                }
            });
        }
        byte[] jpeg = drafts.image(id, file);
        if (jpeg == null) return missing.build();
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.IMAGE_JPEG)
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment().filename(file).build().toString())
                .contentLength(jpeg.length).body(output -> output.write(jpeg));
    }

    private String sign(String path, long expires) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(hmac(signingKey, path + "\n" + expires));
    }

    private static byte[] hmac(SecretKeySpec key, String value) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(key);
            return mac.doFinal(value.getBytes(StandardCharsets.UTF_8));
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("Unable to sign Work media links", ex);
        }
    }

    private static String httpsOrigin(String value, boolean originOnly) {
        try {
            URI uri = URI.create(value.strip());
            if ("https".equalsIgnoreCase(uri.getScheme()) && uri.getHost() != null && uri.getUserInfo() == null
                    && uri.getQuery() == null && uri.getFragment() == null
                    && (!originOnly || uri.getPath().isEmpty() || uri.getPath().equals("/"))) {
                return "https://" + uri.getRawAuthority();
            }
        } catch (IllegalArgumentException ignored) { }
        return null;
    }

    record Link(String file, String url, Instant expiresAt) {}
}
