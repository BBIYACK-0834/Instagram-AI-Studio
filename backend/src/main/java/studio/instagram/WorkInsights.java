package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
class WorkInsights {
    private final SecureRandom random = new SecureRandom();
    private final ContentStudio studio;
    private final Accounts accounts;
    private final InstagramData data;
    private final boolean configured;

    WorkInsights(ContentStudio studio, Accounts accounts, InstagramData data,
                 @Value("${STUDIO_WORKER_KEY:}") String workerKey) {
        this.studio = studio;
        this.accounts = accounts;
        this.data = data;
        configured = !workerKey.isBlank();
    }

    WorkDrafts.Ticket issue(UUID owner, String account) {
        if (!configured) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "worker_not_configured");
        byte[] secret = new byte[24];
        random.nextBytes(secret);
        String code = "wir_" + Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
        OffsetDateTime expires = ContentStudio.now().plusMinutes(30);
        int changed = studio.db.update("""
                INSERT INTO studio_work_read_codes(account_id,owner_id,token_hash,expires_at)
                SELECT instagram_id,owner_id,?,? FROM instagram_accounts WHERE instagram_id=? AND owner_id=?
                ON CONFLICT (account_id) DO UPDATE SET owner_id=EXCLUDED.owner_id,
                   token_hash=EXCLUDED.token_hash,expires_at=EXCLUDED.expires_at
                """, digest(code), expires, account, owner);
        if (changed == 0) throw new StudioError(HttpStatus.NOT_FOUND, "account_not_found");
        return new WorkDrafts.Ticket(code, expires);
    }

    void revoke(UUID owner, String account) {
        accounts.verifyOwnership(owner, account);
        studio.db.update("DELETE FROM studio_work_read_codes WHERE account_id=? AND owner_id=?", account, owner);
    }

    @Scheduled(fixedDelayString = "PT1H")
    void pruneExpired() {
        studio.db.update("DELETE FROM studio_work_read_codes WHERE expires_at<=now()");
    }

    MediaList media(String code, String cursor, String format) {
        Target target = authorize(code);
        return media(target.owner(), target.account(), target.username(), cursor, format);
    }

    MediaList mediaPersonal(String accountHint, String cursor, String format) {
        Target target = primaryAccount(accountHint);
        return media(target.owner(), target.account(), target.username(), cursor, format);
    }

    Report reportPersonal(String accountHint, String mediaId) {
        Target target = primaryAccount(accountHint);
        return report(target.owner(), target.account(), mediaId);
    }

    private Target primaryAccount(String accountHint) {
        String hint = accountHint == null ? "" : accountHint.strip().replaceFirst("^@", "");
        if (!hint.isEmpty()) {
            return studio.db.query("""
                    SELECT owner_id,instagram_id,username FROM instagram_accounts
                    WHERE LOWER(username)=LOWER(?) OR instagram_id=? LIMIT 1
                    """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3)), hint, hint)
                    .stream().findFirst().orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "account_not_found"));
        }
        return studio.db.query("""
                SELECT owner_id,instagram_id,username FROM instagram_accounts ORDER BY username ASC LIMIT 1
                """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3)))
                .stream().findFirst().orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "account_not_found"));
    }

    MediaList media(UUID owner, String account, String username, String cursor, String format) {
        if (!List.of("all", "feed", "reels").contains(format)) throw ContentStudio.bad("invalid_media_filter");
        var page = data.media(owner, account, cursor);
        List<Media> items = new ArrayList<>();
        for (JsonNode item : page.items()) {
            String product = item.path("media_product_type").asText();
            if (!"all".equals(format) && !format.equalsIgnoreCase(product)) continue;
            String id = item.path("id").asText();
            if (!id.matches("[0-9]{1,40}")) continue;
            String type = item.path("media_type").asText();
            items.add(new Media(id, type, product, item.path("caption").asText(null),
                    item.path("timestamp").asText(null), link(item.path("permalink"), true),
                    link(item.path("VIDEO".equals(type) ? "thumbnail_url" : "media_url"), false)));
        }
        return new MediaList(username, items, page.nextCursor(), ContentStudio.now());
    }

    Report report(String code, String media) {
        Target target = authorize(code);
        return report(target.owner(), target.account(), media);
    }

    Report report(UUID owner, String account, String media) {
        accounts.verifyOwnership(owner, account);
        InstagramClient.requireId(media);
        var history = studio.db.query("""
                SELECT s.age_hours, s.collected_at, s.metrics::text
                  FROM studio_runs r LEFT JOIN studio_snapshots s ON s.run_id=r.id
                 WHERE r.owner_id=? AND r.account_id=? AND r.media_id=? AND r.published_at IS NOT NULL
                 ORDER BY s.age_hours
                """, (rs, row) -> new Snapshot(rs.getInt("age_hours"),
                        rs.getObject("collected_at", OffsetDateTime.class), studio.read(rs.getString("metrics"))),
                owner, account, media);
        boolean studioPublished = !history.isEmpty();
        var snapshots = history.stream().filter(item -> item.collectedAt() != null).toList();
        try {
            Map<String, InstagramData.Metric> metrics = data.insights(owner, account, media);
            return new Report(media, ContentStudio.now(), metrics, null, studioPublished, snapshots);
        } catch (StudioError ex) {
            if (!studioPublished) throw ex;
            return new Report(media, null, null, ex.code, true, snapshots);
        }
    }

    private Target authorize(String code) {
        var rejected = new StudioError(HttpStatus.FORBIDDEN, "invalid_work_read_code");
        if (!code.matches("wir_[A-Za-z0-9_-]{32}")) throw rejected;
        return studio.db.query("""
                SELECT c.owner_id,c.account_id,i.username FROM studio_work_read_codes c
                JOIN instagram_accounts i ON i.instagram_id=c.account_id AND i.owner_id=c.owner_id
                WHERE c.token_hash=? AND c.expires_at>now()
                """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3)),
                digest(code)).stream().findFirst().orElseThrow(() -> rejected);
    }

    private static String link(JsonNode field, boolean permalink) {
        String value = field.asText("");
        try {
            URI url = URI.create(value);
            String host = url.getHost();
            if (!"https".equalsIgnoreCase(url.getScheme()) || host == null || url.getUserInfo() != null) return null;
            if (permalink && !List.of("instagram.com", "www.instagram.com").contains(host)) return null;
            return value;
        } catch (IllegalArgumentException ex) {
            return null;
        }
    }

    private static byte[] digest(String code) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(code.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException(ex);
        }
    }

    record MediaList(String account, List<Media> items, String nextCursor, OffsetDateTime fetchedAt) {}
    record Media(String id, String mediaType, String productType, String caption, String publishedAt,
                 String permalink, String previewImageUrl) {}
    record Report(String mediaId, OffsetDateTime fetchedAt, Map<String, InstagramData.Metric> currentMetrics,
                  String currentError, boolean studioPublished, List<Snapshot> snapshots) {}
    record Snapshot(int ageHours, OffsetDateTime collectedAt, JsonNode metrics) {}
    private record Target(UUID owner, String account, String username) {}
}
