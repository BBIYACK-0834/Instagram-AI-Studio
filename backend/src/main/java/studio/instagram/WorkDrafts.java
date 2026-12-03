package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
class WorkDrafts {
    private final ContentStudio studio;
    private final String workerKey;
    private final SecureRandom random = new SecureRandom();

    WorkDrafts(ContentStudio studio, @Value("${STUDIO_WORKER_KEY:}") String workerKey) {
        this.studio = studio;
        this.workerKey = workerKey;
    }

    Ticket issue(UUID owner, String account) {
        if (workerKey.isBlank()) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "worker_not_configured");
        studio.settings(owner, account);
        return studio.tx.execute(status -> {
            studio.config(owner, account, true);
            studio.db.update("DELETE FROM studio_work_codes WHERE owner_id=? AND account_id=?", owner, account);
            byte[] secret = new byte[24];
            random.nextBytes(secret);
            String code = Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
            OffsetDateTime expires = ContentStudio.now().plusMinutes(10);
            studio.db.update("""
                    INSERT INTO studio_work_codes(token_hash,owner_id,account_id,expires_at) VALUES (?,?,?,?)
                    """, digest(code), owner, account, expires);
            return new Ticket(code, expires);
        });
    }

    void authenticate(String provided) {
        if (workerKey.isBlank() || !MessageDigest.isEqual(workerKey.getBytes(StandardCharsets.UTF_8),
                provided.getBytes(StandardCharsets.UTF_8))) {
            throw new StudioError(HttpStatus.NOT_FOUND, "not_found");
        }
    }

    void check(String code) {
        target(code, false);
    }

    UUID save(String code, JsonNode body) {
        Target initial = target(code, false);
        return studio.tx.execute(status -> {
            studio.config(initial.owner(), initial.account(), true);
            Target account = target(code, true);
            UUID id = insert(account, body);
            studio.db.update("UPDATE studio_work_codes SET consumed_at=now() WHERE token_hash=?", digest(code));
            return id;
        });
    }

    UUID saveSelected(UUID owner, String account, JsonNode body, ContentWorkerClient worker) {
        studio.settings(owner, account);
        String selected = body.path("image").asText();
        if (selected.isEmpty() || selected.length() > 5_592_408) throw ContentStudio.bad("invalid_work_image");
        String normalized = worker.normalizeDraftImage(selected);
        var fields = studio.json.createObjectNode().put("caption", body.path("caption").asText(""))
                .put("title", body.path("title").asText("")).put("jpeg", normalized);
        return studio.tx.execute(status -> {
            studio.config(owner, account, true);
            studio.settings(owner, account);
            return insert(new Target(owner, account), fields);
        });
    }

    private UUID insert(Target account, JsonNode body) {
        String caption = body.path("caption").asText();
        String title = body.path("title").asText().strip();
        if (caption.isBlank() || caption.codePointCount(0, caption.length()) > 2200 || title.length() > 150) {
            throw ContentStudio.bad("invalid_work_caption");
        }
        String encoded = body.path("jpeg").asText();
        if (encoded.length() > 5_592_408) throw ContentStudio.bad("invalid_work_image");
        byte[] jpeg;
        try {
            jpeg = Base64.getDecoder().decode(encoded);
        } catch (IllegalArgumentException ex) {
            throw ContentStudio.bad("invalid_work_image");
        }
        if (jpeg.length < 4 || jpeg.length > 4_194_304 || jpeg[0] != (byte) 0xff || jpeg[1] != (byte) 0xd8) {
            throw ContentStudio.bad("invalid_work_image");
        }
        UUID id = UUID.randomUUID();
        var plan = studio.json.createObjectNode().put("title", title.isBlank() ? "Work 이미지 초안" : title)
                .put("caption", caption);
        plan.putArray("hashtags");
        plan.putArray("scenes").addObject().put("script", "").put("seconds", 3);
        plan.putArray("sources");
        studio.db.update("""
                INSERT INTO studio_runs(id,owner_id,account_id,format,mode,state,brand,evidence,history,
                                        plan,assets,source)
                VALUES (?,?,?,'IMAGE','MANUAL','WORK_DRAFT','{}','[]','[]',?::jsonb,'["page-1.jpg"]','WORK')
                """, id, account.owner(), account.account(), plan.toString());
        studio.db.update("INSERT INTO studio_work_images(run_id,jpeg) VALUES (?,?)", id, jpeg);
        studio.event(id, "WORK_DRAFT", "work_image_received");
        return id;
    }

    byte[] image(UUID id) {
        return studio.db.query("SELECT jpeg FROM studio_work_images WHERE run_id=?",
                (rs, row) -> rs.getBytes(1), id).stream().findFirst().orElse(null);
    }

    @Scheduled(fixedDelayString = "PT1H")
    void pruneCodes() {
        studio.db.update("DELETE FROM studio_work_codes WHERE expires_at<=now()");
    }

    private Target target(String code, boolean lock) {
        if (!code.matches("[A-Za-z0-9_-]{32}")) throw invalidCode();
        return studio.db.query("""
                SELECT c.owner_id,c.account_id FROM studio_work_codes c
                JOIN instagram_accounts i ON i.owner_id=c.owner_id AND i.instagram_id=c.account_id
                WHERE c.token_hash=? AND c.expires_at>now() AND c.consumed_at IS NULL
                """ + (lock ? " FOR UPDATE OF c, i" : ""),
                (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2)), digest(code))
                .stream().findFirst().orElseThrow(this::invalidCode);
    }

    private StudioError invalidCode() {
        return new StudioError(HttpStatus.FORBIDDEN, "invalid_work_code");
    }

    private static byte[] digest(String code) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(code.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException(ex);
        }
    }

    record Ticket(String code, OffsetDateTime expiresAt) {}
    private record Target(UUID owner, String account) {}
}
