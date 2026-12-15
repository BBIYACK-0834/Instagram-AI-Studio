package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.DateTimeException;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
class WorkDrafts {
    static final int MAX_IMAGES = 10;
    private static final int MAX_TOTAL_UPLOAD_BYTES = 40 * 1024 * 1024;
    private static final int MAX_DIRECT_UPLOAD_BYTES = 20 * 1024 * 1024;
    static final int MAX_DIRECT_UPLOAD_BASE64_LENGTH = ((MAX_DIRECT_UPLOAD_BYTES + 2) / 3) * 4;
    private final ContentStudio studio;
    private final String workerKey;
    private final boolean publishingEnabled;
    private final SecureRandom random = new SecureRandom();

    WorkDrafts(ContentStudio studio, @Value("${STUDIO_WORKER_KEY:}") String workerKey,
               @Value("${STUDIO_PUBLISH_ENABLED:false}") boolean publishingEnabled) {
        this.studio = studio;
        this.workerKey = workerKey;
        this.publishingEnabled = publishingEnabled;
    }

    Ticket issue(UUID owner, String account, boolean allowPublish) {
        if (workerKey.isBlank()) throw new StudioError(HttpStatus.SERVICE_UNAVAILABLE, "worker_not_configured");
        studio.settings(owner, account);
        return studio.tx.execute(status -> {
            studio.config(owner, account, true);
            studio.db.update("DELETE FROM studio_work_codes WHERE owner_id=? AND account_id=?", owner, account);
            String code = randomCode();
            OffsetDateTime expires = ContentStudio.now().plusMinutes(10);
            studio.db.update("""
                    INSERT INTO studio_work_codes(token_hash,owner_id,account_id,expires_at,allow_publish) VALUES (?,?,?,?,?)
                    """, digest(code), owner, account, expires, allowPublish);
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

    void checkPersonal(String accountHint) {
        primaryTarget(accountHint);
    }

    UUID save(String code, JsonNode body) {
        Target initial = target(code, false);
        return studio.tx.execute(status -> {
            studio.config(initial.owner(), initial.account(), true);
            Target account = target(code, true);
            UUID id = insert(account, body, false).draftId();
            studio.db.update("UPDATE studio_work_codes SET consumed_at=now(),draft_id=? WHERE token_hash=?", id, digest(code));
            return id;
        });
    }

    record SavedDraft(UUID draftId, String status, OffsetDateTime publishAt) {}

    SavedDraft savePersonal(String accountHint, JsonNode body) {
        Target account = primaryTarget(accountHint);
        return studio.tx.execute(status -> {
            studio.config(account.owner(), account.account(), true);
            return insert(account, body, true);
        });
    }

    UUID saveReel(String code, JsonNode body) {
        Target initial = target(code, false);
        return studio.tx.execute(status -> {
            studio.config(initial.owner(), initial.account(), true);
            Target account = target(code, true);
            UUID id = insertReel(account, body, false).draftId();
            studio.db.update("UPDATE studio_work_codes SET consumed_at=now(),draft_id=? WHERE token_hash=?", id, digest(code));
            return id;
        });
    }

    SavedDraft savePersonalReel(String accountHint, JsonNode body) {
        Target account = primaryTarget(accountHint);
        return studio.tx.execute(status -> {
            studio.config(account.owner(), account.account(), true);
            return insertReel(account, body, true);
        });
    }

    UUID resolveOwner(String code, boolean personal, String accountHint) {
        return personal ? primaryTarget(accountHint).owner() : target(code, false).owner();
    }

    List<AccountSummary> listPersonalAccounts() {
        return studio.db.query("""
                SELECT instagram_id,username FROM instagram_accounts ORDER BY username ASC
                """, (rs, row) -> new AccountSummary(rs.getString(1), rs.getString(2)));
    }

    java.util.Map<String, Object> growthBrief(String accountHint) {
        Target target = primaryTarget(accountHint);
        return growthBriefFor(target.owner(), target.account());
    }

    java.util.Map<String, Object> growthBriefFor(UUID owner, String accountId) {
        Target target = new Target(owner, accountId);
        String username = studio.db.query("""
                SELECT username FROM instagram_accounts WHERE owner_id=? AND instagram_id=?
                """, (rs, row) -> rs.getString(1), target.owner(), target.account()).stream().findFirst().orElse("");
        var settings = studio.settings(target.owner(), target.account());
        var evidence = studio.db.queryForList("""
                SELECT title,url,category,kind,notes FROM studio_evidence
                 WHERE owner_id=? AND account_id=? ORDER BY observed_at DESC LIMIT 12
                """, target.owner(), target.account());
        var recentPosts = studio.db.query("""
                SELECT r.id, r.format, r.state, r.published_at, r.plan->>'title' AS title,
                       LEFT(COALESCE(r.plan->>'caption',''), 160) AS caption_preview,
                       (SELECT s.evaluation->>'score' FROM studio_snapshots s
                         WHERE s.run_id=r.id ORDER BY s.age_hours DESC LIMIT 1) AS latest_score,
                       (SELECT s.metrics FROM studio_snapshots s
                         WHERE s.run_id=r.id ORDER BY s.age_hours DESC LIMIT 1) AS latest_metrics
                  FROM studio_runs r
                 WHERE r.owner_id=? AND r.account_id=? AND r.state NOT IN ('CANCELLED','FAILED')
                 ORDER BY COALESCE(r.published_at, r.created_at) DESC LIMIT 10
                """, (rs, row) -> {
            var item = new java.util.LinkedHashMap<String, Object>();
            item.put("title", rs.getString("title"));
            item.put("format", rs.getString("format"));
            item.put("state", rs.getString("state"));
            item.put("publishedAt", rs.getObject("published_at", OffsetDateTime.class));
            item.put("captionPreview", rs.getString("caption_preview"));
            String score = rs.getString("latest_score");
            item.put("performanceScore", score == null ? null : Double.valueOf(score));
            String metricsRaw = rs.getString("latest_metrics");
            if (metricsRaw != null) {
                try { item.put("metrics", studio.json.readTree(metricsRaw)); }
                catch (Exception ignored) { }
            }
            return item;
        }, target.owner(), target.account());

        var result = new java.util.LinkedHashMap<String, Object>();
        result.put("account", username);
        result.put("goal", settings.path("goal").asText(""));
        result.put("audience", settings.path("audience").asText(""));
        result.put("categories", settings.path("categories").asText(""));
        result.put("style", settings.path("style").asText(""));
        result.put("savedReferences", evidence);
        result.put("recentAndTopPosts", recentPosts);
        if ("yagi_bbi".equalsIgnoreCase(username)) {
            // The ten most recent posts include Reels and drafts. Neither advances the series.
            result.put("seriesPosts", studio.db.query("""
                    SELECT COALESCE(plan->>'title', '') AS title,
                           LEFT(COALESCE(plan->>'caption', ''), 240) AS caption_preview,
                           state, published_at
                      FROM studio_runs
                     WHERE owner_id=? AND account_id=? AND format <> 'REEL'
                       AND state NOT IN ('FAILED', 'CANCELLED', 'WORK_DRAFT')
                       AND (plan->>'title' LIKE '%청춘일기%' OR plan->>'caption' LIKE '%청춘일기%')
                    """, (rs, row) -> {
                var post = new java.util.LinkedHashMap<String, Object>();
                post.put("title", rs.getString("title"));
                post.put("captionPreview", rs.getString("caption_preview"));
                post.put("state", rs.getString("state"));
                post.put("publishedAt", rs.getObject("published_at", OffsetDateTime.class));
                return post;
            }, target.owner(), target.account()));
        }
        return result;
    }

    UUID saveSelected(UUID owner, String account, JsonNode body, ContentWorkerClient worker) {
        studio.settings(owner, account);
        var selected = imageInputs(body, "images", "image");
        int totalBytes = 0;
        for (JsonNode item : selected) {
            String encoded = item.textValue();
            if (encoded.length() > MAX_DIRECT_UPLOAD_BASE64_LENGTH) throw ContentStudio.bad("work_image_too_large");
            int padding = encoded.endsWith("==") ? 2 : encoded.endsWith("=") ? 1 : 0;
            int bytes = encoded.length() * 3 / 4 - padding;
            if (bytes > MAX_DIRECT_UPLOAD_BYTES) throw ContentStudio.bad("work_image_too_large");
            totalBytes += bytes;
            if (totalBytes > MAX_TOTAL_UPLOAD_BYTES) throw ContentStudio.bad("work_images_total_too_large");
        }
        var fields = studio.json.createObjectNode().put("caption", body.path("caption").asText(""))
                .put("title", body.path("title").asText(""));
        var normalized = fields.putArray("jpegs");
        selected.forEach(item -> normalized.add(worker.normalizeDraftImage(item.textValue())));
        return studio.tx.execute(status -> {
            studio.config(owner, account, true);
            studio.settings(owner, account);
            return insert(new Target(owner, account), fields, false).draftId();
        });
    }

    UUID saveAttachments(UUID owner, String account, JsonNode body, ContentWorkerClient worker) {
        studio.settings(owner, account);
        var urls = imageInputs(body, "urls", "url");
        for (JsonNode url : urls) {
            if (url.textValue().length() > 8192) throw ContentStudio.bad("invalid_work_image");
        }
        var fields = studio.json.createObjectNode().put("caption", body.path("caption").asText(""))
                .put("title", body.path("title").asText(""));
        fields.set("jpegs", worker.importWorkAttachments(urls));
        return studio.tx.execute(status -> {
            studio.config(owner, account, true);
            studio.settings(owner, account);
            return insert(new Target(owner, account), fields, false).draftId();
        });
    }

    private JsonNode imageInputs(JsonNode body, String multiple, String single) {
        JsonNode inputs = body.has(multiple) ? body.get(multiple) : studio.json.createArrayNode().add(body.path(single));
        if (!inputs.isArray() || inputs.isEmpty() || inputs.size() > MAX_IMAGES) {
            throw ContentStudio.bad("invalid_work_image_count");
        }
        for (JsonNode input : inputs) {
            if (!input.isTextual() || input.textValue().isEmpty()) throw ContentStudio.bad("invalid_work_image");
        }
        return inputs;
    }

    private OffsetDateTime resolveAutoPublishAt(Target account, JsonNode body, boolean allowAutoPublish) {
        if (!allowAutoPublish || !publishingEnabled || !body.path("autoPublish").asBoolean(false)) {
            return null;
        }
        var cfg = studio.config(account.owner(), account.account(), false);
        if (cfg.path("paused").asBoolean()) {
            return null;
        }
        OffsetDateTime now = ContentStudio.now();
        String rawAt = body.path("publishAt").asText("").strip();
        if (!rawAt.isEmpty()) {
            try {
                OffsetDateTime parsed = OffsetDateTime.parse(rawAt);
                if (parsed.isAfter(now.plusDays(90))) throw ContentStudio.bad("invalid_publish_time");
                return parsed.isAfter(now.plusSeconds(5)) ? parsed : now.plusSeconds(10);
            } catch (DateTimeException ex) {
                throw ContentStudio.bad("invalid_publish_time");
            }
        }
        int delayMinutes = Math.max(0, Math.min(43200, body.path("delayMinutes").asInt(0)));
        return delayMinutes > 0 ? now.plusMinutes(delayMinutes) : now.plusSeconds(10);
    }

    private SavedDraft insert(Target account, JsonNode body, boolean allowAutoPublish) {
        String caption = body.path("caption").asText();
        String title = body.path("title").asText().strip();
        if (caption.isBlank() || caption.codePointCount(0, caption.length()) > 2200 || title.length() > 150) {
            throw ContentStudio.bad("invalid_work_caption");
        }
        var images = imageInputs(body, "jpegs", "jpeg");
        List<byte[]> jpegs = new ArrayList<>(images.size());
        var assets = studio.json.createArrayNode();
        for (JsonNode image : images) {
            jpegs.add(decodeJpeg(image.textValue()));
            assets.add("page-" + jpegs.size() + ".jpg");
        }
        UUID id = UUID.randomUUID();
        var plan = studio.json.createObjectNode().put("title", title.isBlank() ? "Work 이미지 초안" : title)
                .put("caption", caption);
        plan.putArray("hashtags");
        plan.putArray("scenes").addObject().put("script", "").put("seconds", 3);
        plan.putArray("sources");
        String format = jpegs.size() == 1 ? "IMAGE" : "CAROUSEL";
        OffsetDateTime publishAt = resolveAutoPublishAt(account, body, allowAutoPublish);
        String state = publishAt != null ? "QUEUE_PUBLISH" : "WORK_DRAFT";
        studio.db.update("""
                INSERT INTO studio_runs(id,owner_id,account_id,format,mode,state,brand,evidence,history,
                                        plan,assets,source,publish_at,next_at)
                VALUES (?,?,?,?,'MANUAL',?,'{}','[]','[]',?::jsonb,?::jsonb,'WORK',?,?)
                """, id, account.owner(), account.account(), format, state, plan.toString(), assets.toString(), publishAt, publishAt);
        for (int index = 0; index < jpegs.size(); index++) {
            studio.db.update("INSERT INTO studio_work_images(run_id,page,jpeg) VALUES (?,?,?)", id, index + 1, jpegs.get(index));
        }
        String event = "work_image_received";
        if (publishAt != null) {
            boolean scheduled = body.path("delayMinutes").asInt() > 0 || !body.path("publishAt").asText("").isBlank();
            event = scheduled ? "auto_feed_publish_scheduled" : "publish_now_requested";
        }
        studio.event(id, state, event);
        return new SavedDraft(id, state, publishAt);
    }

    private SavedDraft insertReel(Target account, JsonNode body, boolean allowAutoPublish) {
        String caption = body.path("caption").asText();
        String title = body.path("title").asText().strip();
        if (caption.isBlank() || caption.codePointCount(0, caption.length()) > 2200 || title.length() > 150) {
            throw ContentStudio.bad("invalid_work_caption");
        }
        UUID id;
        String rawId = body.path("draftId").asText("").strip();
        try {
            id = rawId.isEmpty() ? UUID.randomUUID() : UUID.fromString(rawId);
        } catch (IllegalArgumentException ex) {
            throw ContentStudio.bad("invalid_work_reel");
        }
        var assets = studio.json.createArrayNode().add("reel.mp4");
        var plan = studio.json.createObjectNode().put("title", title.isBlank() ? "Work 릴스 초안" : title)
                .put("caption", caption);
        plan.putArray("hashtags");
        plan.putArray("scenes").addObject().put("script", "").put("seconds", 3);
        plan.putArray("sources");
        OffsetDateTime publishAt = resolveAutoPublishAt(account, body, allowAutoPublish);
        String state = publishAt != null ? "QUEUE_PUBLISH" : "WORK_DRAFT";
        studio.db.update("""
                INSERT INTO studio_runs(id,owner_id,account_id,format,mode,state,brand,evidence,history,
                                        plan,assets,source,publish_at,next_at)
                VALUES (?,?,?,'REEL','MANUAL',?,'{}','[]','[]',?::jsonb,?::jsonb,'WORK',?,?)
                """, id, account.owner(), account.account(), state, plan.toString(), assets.toString(), publishAt, publishAt);
        studio.event(id, state, publishAt != null ? "auto_reel_publish_scheduled" : "work_reel_received");
        return new SavedDraft(id, state, publishAt);
    }

    private static byte[] decodeJpeg(String encoded) {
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
        return jpeg;
    }

    PublishPreview prepare(String code, String when) {
        requireCodeFormat(code);
        OffsetDateTime at = when.isBlank() ? null : parsePublishTime(when);
        return studio.tx.execute(status -> {
            PublishGrant first = grant("token_hash", code, false);
            studio.config(first.owner(), first.account(), true);
            PublishGrant current = grant("token_hash", code, true);
            var run = studio.run(current.owner(), current.account(), current.draft());
            ContentStudio.requireState((String) run.get("state"), "WORK_DRAFT");
            JsonNode plan = (JsonNode) run.get("plan");
            String nonce = randomCode();
            studio.db.update("""
                    UPDATE studio_work_codes
                       SET approval_hash=?, approval_expires_at=least(expires_at, now()+interval '5 minutes'),
                           requested_publish_at=?
                     WHERE token_hash=?
                    """, digest(nonce), at, digest(code));
            return new PublishPreview(current.draft(), current.username(), plan.path("caption").asText(), at,
                    nonce, studio.db.query("SELECT jpeg FROM studio_work_images WHERE run_id=? ORDER BY page",
                            (rs, row) -> Base64.getEncoder().encodeToString(rs.getBytes(1)), current.draft()), publishingEnabled);
        });
    }

    PublishReceipt confirm(String nonce) {
        if (!publishingEnabled) throw new StudioError(HttpStatus.CONFLICT, "publishing_disabled");
        requireCodeFormat(nonce);
        PublishGrant first = grant("approval_hash", nonce, false);
        return studio.tx.execute(status -> {
            studio.config(first.owner(), first.account(), true);
            PublishGrant current = grant("approval_hash", nonce, true);
            OffsetDateTime at = current.requested() == null ? ContentStudio.now().plusSeconds(5)
                    : parsePublishTime(current.requested().toString());
            studio.action(current.owner(), current.account(), current.draft(), "approve-publish",
                    studio.json.createObjectNode().put("publishAt", at.toString()));
            studio.db.update("""
                    UPDATE studio_work_codes SET approval_hash=NULL,approval_expires_at=NULL
                     WHERE approval_hash=?
                    """, digest(nonce));
            return new PublishReceipt(current.draft(), current.username(), at, "QUEUE_PUBLISH");
        });
    }

    private PublishGrant grant(String field, String code, boolean lock) {
        String predicate = switch (field) {
            case "token_hash" -> "c.token_hash=?";
            case "approval_hash" -> "c.approval_hash=? AND c.approval_expires_at>now()";
            default -> throw new IllegalArgumentException("Unsupported grant");
        };
        return studio.db.query("""
                SELECT c.owner_id,c.account_id,c.draft_id,i.username,c.requested_publish_at
                FROM studio_work_codes c JOIN instagram_accounts i
                    ON i.owner_id=c.owner_id AND i.instagram_id=c.account_id
                WHERE c.expires_at>now() AND c.allow_publish AND c.draft_id IS NOT NULL AND
                """ + predicate + (lock ? " FOR UPDATE OF c, i" : ""),
                (rs, row) -> new PublishGrant(rs.getObject(1, UUID.class), rs.getString(2),
                        rs.getObject(3, UUID.class), rs.getString(4), rs.getObject(5, OffsetDateTime.class)),
                digest(code)).stream().findFirst()
                .orElseThrow(() -> new StudioError(HttpStatus.FORBIDDEN, "work_publish_grant_invalid"));
    }

    private OffsetDateTime parsePublishTime(String value) {
        try {
            OffsetDateTime at = OffsetDateTime.parse(value);
            OffsetDateTime now = ContentStudio.now();
            if (at.isAfter(now) && !at.isAfter(now.plusDays(90))) return at;
        } catch (DateTimeException ignored) { }
        throw ContentStudio.bad("invalid_publish_time");
    }

    private String randomCode() {
        byte[] secret = new byte[24];
        random.nextBytes(secret);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
    }

    private void requireCodeFormat(String code) {
        if (!code.matches("[A-Za-z0-9_-]{32}")) throw invalidCode();
    }

    static boolean isImageFile(String file) {
        return file.matches("page-(?:[1-9]|10)\\.jpg");
    }

    byte[] image(UUID id, String file) {
        if (!isImageFile(file)) return null;
        int page = Integer.parseInt(file.substring(5, file.length() - 4));
        return studio.db.query("SELECT jpeg FROM studio_work_images WHERE run_id=? AND page=?",
                (rs, row) -> rs.getBytes(1), id, page).stream().findFirst().orElse(null);
    }

    @Scheduled(fixedDelayString = "PT1H")
    void pruneCodes() {
        studio.db.update("DELETE FROM studio_work_codes WHERE expires_at<=now()");
    }

    private Target primaryTarget(String accountHint) {
        String hint = accountHint == null ? "" : accountHint.strip().replaceFirst("^@", "");
        if (!hint.isEmpty()) {
            return studio.db.query("""
                    SELECT owner_id,instagram_id FROM instagram_accounts
                    WHERE LOWER(username)=LOWER(?) OR instagram_id=? LIMIT 1
                    """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2)), hint, hint)
                    .stream().findFirst().orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "account_not_found"));
        }
        return studio.db.query("""
                SELECT owner_id,instagram_id FROM instagram_accounts ORDER BY username ASC LIMIT 1
                """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2)))
                .stream().findFirst().orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "account_not_found"));
    }

    private Target target(String code, boolean lock) {
        requireCodeFormat(code);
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

    record AccountSummary(String instagramId, String username) {}
    record Ticket(String code, OffsetDateTime expiresAt) {}
    record PublishPreview(UUID draftId, String account, String caption, OffsetDateTime publishAt,
                          String approvalCode, List<String> jpegs, boolean publishingEnabled) {}
    record PublishReceipt(UUID draftId, String account, OffsetDateTime publishAt, String status) {}
    private record PublishGrant(UUID owner, String account, UUID draft, String username, OffsetDateTime requested) {}
    private record Target(UUID owner, String account) {}
}
