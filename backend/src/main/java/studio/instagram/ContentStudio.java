package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.net.URI;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class ContentStudio {
    static final Set<String> FORMATS = Set.of("IMAGE", "CAROUSEL", "COMIC", "REEL", "THUMBNAIL");
    static final Set<String> MODES = Set.of("MANUAL", "SEMI", "AUTO");
    static final List<String> WEIGHTS = List.of("shares", "saved", "follows", "reach", "retention_rate", "engagement");
    static final List<Integer> DEFAULT_WEIGHTS = List.of(25, 25, 20, 15, 10, 5);
    private static final String ACTIVE = """
            ('PLAN','APPROVE_PLAN','RENDER','APPROVE_MEDIA','REVIEW','REVIEW_REQUIRED',
             'APPROVE_PUBLISH','QUEUE_PUBLISH','WAIT_CONTAINER','SENDING_PUBLISH','CONFIRM_PUBLISHED','PUBLISH_UNCERTAIN')
            """;
    final JdbcTemplate db;
    final TransactionTemplate tx;
    final ObjectMapper json;
    private final Accounts accounts;
    private final ContentWorkerClient worker;
    @Value("${studio.legacy-ai.enabled:false}")
    private boolean legacyAi;
    @Value("${STUDIO_PUBLISH_ENABLED:false}")
    private boolean publishingEnabled;

    ContentStudio(JdbcTemplate db, TransactionTemplate tx, ObjectMapper json, Accounts accounts, ContentWorkerClient worker) {
        this.db = db;
        this.tx = tx;
        this.json = json;
        this.accounts = accounts;
        this.worker = worker;
    }

    JsonNode settings(UUID owner, String account) {
        own(owner, account);
        return publicConfig(config(owner, account, false));
    }

    JsonNode settings(UUID owner, String account, JsonNode input) {
        own(owner, account);
        return tx.execute(status -> {
            ObjectNode previous = config(owner, account, true);
            ObjectNode value = defaults();
            value.put("mode", choice(input, "mode", MODES));
            value.put("format", choice(input, "format", FORMATS));
            for (String field : List.of("goal", "audience", "categories", "style")) {
                value.put(field, bounded(input, field, field.equals("style") ? 3500 : 350, true));
            }
            String color = bounded(input, "color", 7, false);
            if (!color.matches("#[0-9a-fA-F]{6}")) throw bad("invalid_brand_color");
            value.put("color", color);
            value.put("transition", choice(input, "transition", Set.of("CUT", "FADE")));
            value.put("reelRatio", choice(input, "reelRatio", Set.of("9:16", "4:5", "1:1")));
            value.put("font", choice(input, "font", Set.of("NOTO", "SERIF")));
            value.put("subtitles", input.path("subtitles").asBoolean(true));
            numeric(input, value, "pageCount", 2, 8);
            numeric(input, value, "maxPostsDaily", 1, 25);
            numeric(input, value, "everyHours", 1, 168);
            numeric(input, value, "dailyBudgetCents", 0, 100_000);
            numeric(input, value, "monthlyBudgetCents", 0, 1_000_000);
            ObjectNode weights = json.createObjectNode();
            int total = 0;
            for (String key : WEIGHTS) {
                total += numeric(input.path("weights"), weights, key, 0, 100);
            }
            if (total != 100) throw bad("weights_must_total_100");
            value.set("weights", weights);
            String reference = input.has("referenceImage") ? bounded(input, "referenceImage", 1_400_000, true)
                    : previous.path("referenceImage").asText("");
            if (!reference.isEmpty() && !reference.matches("[A-Za-z0-9+/]++={0,2}")) throw bad("invalid_reference_image");
            value.put("referenceImage", reference);
            String clip = input.has("referenceVideo") ? bounded(input, "referenceVideo", 4_200_000, true)
                    : previous.path("referenceVideo").asText("");
            if (!clip.isEmpty() && !clip.matches("[A-Za-z0-9+/]++={0,2}")) throw bad("invalid_reference_video");
            value.put("referenceVideo", clip);
            value.put("running", previous.path("running").asBoolean());
            value.put("paused", previous.path("paused").asBoolean());
            db.update("UPDATE studio_automation SET config=?::jsonb WHERE owner_id=? AND account_id=?",
                    value.toString(), owner, account);
            return publicConfig(value);
        });
    }

    void running(UUID owner, String account, boolean enabled) {
        own(owner, account);
        tx.executeWithoutResult(status -> {
            ObjectNode settings = config(owner, account, true);
            settings.put("running", enabled && legacyAi);
            settings.put("paused", !enabled);
            db.update("UPDATE studio_automation SET config=?::jsonb, next_run_at=? WHERE owner_id=? AND account_id=?",
                    settings.toString(), enabled ? now() : null, owner, account);
        });
    }

    void addEvidence(UUID owner, String account, JsonNode input) {
        own(owner, account);
        insertEvidence(owner, account, input, Set.of("REFERENCE", "COMPETITOR", "POPULAR_REEL", "VERIFIED_SOURCE"));
    }

    int importTrends(UUID owner, String account) {
        own(owner, account);
        JsonNode items = worker.trends().path("items");
        if (!items.isArray() || items.isEmpty()) throw new StudioError(HttpStatus.BAD_GATEWAY, "trends_unavailable");
        for (JsonNode item : items) {
            insertEvidence(owner, account, item, Set.of("GOOGLE_KR"));
        }
        return items.size();
    }

    List<Map<String, Object>> evidence(UUID owner, String account, int offset) {
        own(owner, account);
        if (offset < 0 || offset > 10_000) throw bad("invalid_offset");
        return db.queryForList("""
                SELECT id,title,url,category,kind,notes,observed_at FROM studio_evidence
                 WHERE owner_id=? AND account_id=? ORDER BY observed_at DESC,id DESC LIMIT 21 OFFSET ?
                """, owner, account, offset);
    }

    void deleteEvidence(UUID owner, String account, UUID id) {
        own(owner, account);
        found(db.update("DELETE FROM studio_evidence WHERE owner_id=? AND account_id=? AND id=?", owner, account, id));
    }

    private void insertEvidence(UUID owner, String account, JsonNode input, Set<String> kinds) {
        String url = bounded(input, "url", 1800, false);
        try {
            URI uri = URI.create(url);
            if (!"https".equals(uri.getScheme()) || uri.getHost() == null || uri.getUserInfo() != null) {
                throw new IllegalArgumentException();
            }
        } catch (IllegalArgumentException ex) {
            throw bad("invalid_source_url");
        }
        db.update("""
                INSERT INTO studio_evidence(id,owner_id,account_id,title,url,category,kind,notes)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (account_id,owner_id,url,title)
                DO UPDATE SET notes=excluded.notes,category=excluded.category,kind=excluded.kind,observed_at=now()
                """, UUID.randomUUID(), owner, account, bounded(input, "title", 160, false), url,
                bounded(input, "category", 100, true), choice(input, "kind", kinds), bounded(input, "notes", 1600, true));
    }

    UUID create(UUID owner, String account) {
        if (!legacyAi) throw bad("work_import_required");
        own(owner, account);
        return tx.execute(status -> enqueue(owner, account, config(owner, account, true)));
    }

    UUID enqueue(UUID owner, String account, ObjectNode settings) {
        Integer active = db.queryForObject("SELECT count(*) FROM studio_runs WHERE owner_id=? AND account_id=? AND state IN " + ACTIVE,
                Integer.class, owner, account);
        if (active != null && active > 0) {
            throw new StudioError(HttpStatus.CONFLICT, "run_already_active");
        }
        UUID id = UUID.randomUUID();
        ArrayNode sources = json.valueToTree(db.queryForList("""
                SELECT title,url,category,kind,notes FROM studio_evidence
                 WHERE owner_id=? AND account_id=? ORDER BY observed_at DESC LIMIT 24
                """, owner, account));
        ArrayNode history = json.valueToTree(db.queryForList("""
                SELECT plan->>'topic' AS topic,plan->>'hook' AS hook,format,feedback::text AS feedback
                 FROM studio_runs WHERE owner_id=? AND account_id=? AND plan IS NOT NULL
                 ORDER BY (feedback IS NOT NULL) DESC,created_at DESC LIMIT 8
                """, owner, account));
        db.update("""
                INSERT INTO studio_runs(id,owner_id,account_id,format,mode,state,brand,evidence,history,next_at)
                VALUES (?,?,?,?,?,'PLAN',?::jsonb,?::jsonb,?::jsonb,now())
                """, id, owner, account, settings.path("format").asText(), settings.path("mode").asText(),
                settings.toString(), sources.toString(), history.toString());
        event(id, "PLAN", null);
        return id;
    }

    JsonNode linkSummary(UUID owner, String account) {
        String username = accounts.list(owner).stream()
                .filter(item -> item.id().equals(account))
                .map(Accounts.AccountView::username)
                .findFirst().orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "account_not_found"));
        return worker.linkSummary(username);
    }

    List<Map<String, Object>> runs(UUID owner, String account) {
        own(owner, account);
        return db.queryForList("""
                SELECT id,format,mode,state,source,plan->>'title' AS title,created_at,publish_at,published_at,media_id,error_code
                 FROM (
                    SELECT id,format,mode,state,source,plan,created_at,publish_at,published_at,media_id,error_code,
                           row_number() OVER (ORDER BY created_at DESC, id DESC) AS position
                    FROM studio_runs WHERE owner_id=? AND account_id=?
                 ) AS recent
                 WHERE position <= 40 OR state = 'WORK_DRAFT' OR state IN %s
                 ORDER BY position
                """.formatted(ACTIVE), owner, account);
    }

    Map<String, Object> run(UUID owner, String account, UUID id) {
        own(owner, account);
        Map<String, Object> row = row(id, owner, account);
        row.remove("container_id");
        for (String field : List.of("plan", "assets", "review", "feedback")) row.put(field, read(row.get(field)));
        row.put("events", db.queryForList("""
                SELECT state,detail,occurred_at FROM studio_run_events WHERE run_id=? ORDER BY id DESC LIMIT 80
                """, id));
        row.put("snapshots", db.queryForList("""
                SELECT age_hours,collected_at,metrics::text,evaluation::text FROM studio_snapshots
                 WHERE run_id=? ORDER BY age_hours
                """, id).stream().map(snapshot -> {
                    snapshot.put("metrics", read(snapshot.get("metrics")));
                    snapshot.put("evaluation", read(snapshot.get("evaluation")));
                    return snapshot;
                }).toList());
        return row;
    }

    void action(UUID owner, String account, UUID id, String action, JsonNode body) {
        own(owner, account);
        tx.executeWithoutResult(transaction -> {
            ObjectNode settings = config(owner, account, true);
            Map<String, Object> run = row(id, owner, account);
            String current = (String) run.get("state");
            switch (action) {
                case "approve-plan" -> {
                    requireState(current, "APPROVE_PLAN");
                    if (body.has("plan")) {
                        JsonNode plan = body.get("plan");
                        AutomationEngine.validatePlan(plan, read(run.get("plan")).path("scenes").size());
                        db.update("UPDATE studio_runs SET plan=?::jsonb WHERE id=?", plan.toString(), id);
                    }
                    transition(id, current, "RENDER", now(), null);
                }
                case "approve-media" -> {
                    requireState(current, "APPROVE_MEDIA");
                    transition(id, current, "REVIEW", now(), null);
                }
                case "revise" -> {
                    requireState(current, "APPROVE_MEDIA", "REVIEW_REQUIRED", "APPROVE_PUBLISH");
                    JsonNode pages = body.path("pages");
                    int count = read(run.get("plan")).path("scenes").size();
                    Set<Integer> unique = new LinkedHashSet<>();
                    pages.forEach(page -> {
                        if (!page.isIntegralNumber() || page.asInt() < 1 || page.asInt() > count) throw bad("invalid_page");
                        unique.add(page.asInt());
                    });
                    if (!pages.isArray() || unique.isEmpty() || ((Number) run.get("revision")).intValue() >= 6) {
                        throw bad("invalid_page_revision");
                    }
                    db.update("UPDATE studio_runs SET selected_pages=?::jsonb,revision=revision+1,review=NULL WHERE id=?",
                            json.valueToTree(unique).toString(), id);
                    transition(id, current, "RENDER", now(), null);
                }
                case "approve-publish" -> {
                    requireState(current, "APPROVE_PUBLISH", "REVIEW_REQUIRED", "WORK_DRAFT");
                    if (current.equals("REVIEW_REQUIRED") && !body.path("acknowledgeReview").asBoolean()) {
                        throw bad("review_acknowledgement_required");
                    }
                    if ("THUMBNAIL".equals(run.get("format"))) {
                        transition(id, current, "COMPLETE", null, null);
                        return;
                    }
                    boolean workDraft = current.equals("WORK_DRAFT");
                    if (workDraft && body.path("publishAt").asText().isBlank()) {
                        throw bad("publish_time_required");
                    }
                    OffsetDateTime at = now();
                    if (body.hasNonNull("publishAt") && !body.path("publishAt").asText().isBlank()) {
                        try {
                            at = OffsetDateTime.parse(body.path("publishAt").asText());
                        } catch (DateTimeException ex) {
                            throw bad("invalid_publish_time");
                        }
                        if ((workDraft ? !at.isAfter(now()) : at.isBefore(now().minusMinutes(1))) || at.isAfter(now().plusDays(90))) throw bad("invalid_publish_time");
                    }
                    queuePublication(id, current, at, null);
                }
                case "publish-now" -> {
                    requireState(current, "WORK_DRAFT");
                    if (!publishingEnabled) throw new StudioError(HttpStatus.CONFLICT, "publishing_disabled");
                    if (settings.path("paused").asBoolean()) throw new StudioError(HttpStatus.CONFLICT, "publishing_paused");
                    queuePublication(id, current, now(), "publish_now_requested");
                }
                case "update-caption" -> {
                    requireState(current, "WORK_DRAFT");
                    String caption = body.path("caption").asText();
                    if (caption.isBlank() || caption.codePointCount(0, caption.length()) > 2200) {
                        throw bad("invalid_work_caption");
                    }
                    ObjectNode existing = (ObjectNode) read(run.get("plan"));
                    existing.put("caption", caption);
                    db.update("UPDATE studio_runs SET plan=?::jsonb WHERE id=? AND state='WORK_DRAFT'",
                            existing.toString(), id);
                }
                case "retry" -> {
                    requireState(current, "FAILED");
                    String stage = (String) run.get("retry_stage");
                    if (stage == null) throw bad("retry_unavailable");
                    db.update("UPDATE studio_runs SET attempts=0 WHERE id=?", id);
                    transition(id, current, stage, now(), null);
                }
                case "cancel" -> {
                    if (run.get("media_id") != null || !Set.of("PLAN", "APPROVE_PLAN", "RENDER", "APPROVE_MEDIA", "REVIEW", "REVIEW_REQUIRED",
                            "APPROVE_PUBLISH", "QUEUE_PUBLISH", "WAIT_CONTAINER", "FAILED", "WORK_DRAFT").contains(current)) {
                        throw bad("invalid_run_state");
                    }
                    transition(id, current, "CANCELLED", null, null);
                }
                default -> throw bad("unknown_action");
            }
        });
    }

    void submitReconciliation(UUID owner, String account, UUID id, String mediaId) {
        own(owner, account);
        InstagramClient.requireId(mediaId);
        Map<String, Object> run = row(id, owner, account);
        requireState((String) run.get("state"), "PUBLISH_UNCERTAIN");
        accounts.withAccount(owner, account, (instagram, token) -> {
            JsonNode media = instagram.verifyPublishedMedia(mediaId, token);
            if (media.path("owner").path("id").asText().isBlank()) throw bad("media_not_owned");
            String expected = AutomationEngine.caption(read(run.get("plan")));
            if (!media.path("caption").asText().strip().equals(expected.strip())) throw bad("media_caption_mismatch");
            OffsetDateTime posted = AutomationEngine.parseTimestamp(media.path("timestamp").asText());
            OffsetDateTime started = db.queryForObject("SELECT created_at FROM studio_runs WHERE id=?",
                    (rs, index) -> rs.getObject(1, OffsetDateTime.class), id);
            if (posted.isBefore(started)) throw bad("media_timestamp_mismatch");
            tx.executeWithoutResult(status -> {
                db.update("UPDATE studio_runs SET media_id=?, published_at=? WHERE id=? AND state='PUBLISH_UNCERTAIN'",
                        mediaId, posted, id);
                transition(id, "PUBLISH_UNCERTAIN", "PUBLISHED", posted.plusHours(1), null);
            });
            return null;
        });
    }

    void dismissUnpublished(UUID owner, String account, UUID id) {
        own(owner, account);
        Map<String, Object> run = row(id, owner, account);
        requireState((String) run.get("state"), "PUBLISH_UNCERTAIN");
        String container = (String) run.get("container_id");
        String metaStatus = accounts.withAccount(owner, account, (instagram, token) -> instagram.containerStatus(container, token));
        if (!Set.of("ERROR", "EXPIRED").contains(metaStatus)) throw bad("container_not_confirmed_unpublished");
        tx.executeWithoutResult(status -> transition(id, "PUBLISH_UNCERTAIN", "CANCELLED", null, null));
    }

    String publishedLink(UUID owner, String account, UUID id) {
        own(owner, account);
        var run = row(id, owner, account);
        if (run.get("published_at") == null || !(run.get("media_id") instanceof String mediaId)) {
            throw new StudioError(HttpStatus.NOT_FOUND, "publication_not_confirmed");
        }
        return accounts.withAccount(owner, account, (instagram, token) -> {
            JsonNode media = instagram.mediaDetail(mediaId, token);
            String link = media.path("permalink").asText();
            if (mediaId.equals(media.path("id").asText())) {
                try {
                    URI uri = URI.create(link);
                    String host = uri.getHost();
                    if ("https".equalsIgnoreCase(uri.getScheme()) && uri.getUserInfo() == null
                            && (uri.getPort() == -1 || uri.getPort() == 443)
                            && ("www.instagram.com".equalsIgnoreCase(host) || "instagram.com".equalsIgnoreCase(host))) {
                        return link;
                    }
                } catch (IllegalArgumentException ignored) { }
            }
            throw new StudioError(HttpStatus.BAD_GATEWAY, "publication_link_unavailable");
        });
    }

    void verifyAsset(UUID owner, String account, UUID id, String file) {
        own(owner, account);
        if (!WorkDrafts.isImageFile(file) && !file.equals("reel.mp4")) throw bad("invalid_asset");
        boolean exists = false;
        for (JsonNode asset : read(row(id, owner, account).get("assets"))) {
            exists |= file.equals(asset.asText());
        }
        if (!exists) throw new StudioError(HttpStatus.NOT_FOUND, "asset_not_found");
    }

    Map<String, Object> usage(UUID owner, String account) {
        own(owner, account);
        return usageTotals(owner, account, now());
    }

    Map<String, Object> usageTotals(UUID owner, String account, OffsetDateTime date) {
        var local = date.atZoneSameInstant(ZoneId.of("Asia/Seoul")).toLocalDate();
        var startDay = local.atStartOfDay(ZoneId.of("Asia/Seoul")).toOffsetDateTime();
        var startMonth = local.withDayOfMonth(1).atStartOfDay(ZoneId.of("Asia/Seoul")).toOffsetDateTime();
        return db.queryForMap("""
                SELECT coalesce(sum(reserved_microusd) FILTER (WHERE created_at>=?),0) AS daily_reserved,
                       coalesce(sum(reserved_microusd),0) AS monthly_reserved,
                       coalesce(sum(input_tokens),0) AS monthly_input_tokens,
                       coalesce(sum(output_tokens),0) AS monthly_output_tokens,
                       coalesce(sum(image_count),0) AS monthly_images
                  FROM studio_usage WHERE owner_id=? AND account_id=? AND created_at>=?
                """, startDay, owner, account, startMonth);
    }

    ObjectNode config(UUID owner, String account, boolean lock) {
        String value = db.queryForObject("SELECT config::text FROM studio_automation WHERE owner_id=? AND account_id=?"
                + (lock ? " FOR UPDATE" : ""), String.class, owner, account);
        ObjectNode defaults = defaults();
        defaults.setAll((ObjectNode) read(value));
        return defaults;
    }

    private ObjectNode defaults() {
        ObjectNode node = json.createObjectNode();
        node.put("mode", "SEMI").put("format", "COMIC").put("goal", "").put("audience", "")
                .put("categories", "").put("style", "").put("font", "NOTO").put("color", "#302153")
                .put("transition", "CUT").put("reelRatio", "9:16").put("subtitles", true).put("pageCount", 4)
                .put("maxPostsDaily", 6).put("everyHours", 24).put("dailyBudgetCents", 0)
                .put("monthlyBudgetCents", 0).put("running", false).put("paused", false);
        ObjectNode weights = node.putObject("weights");
        for (int i = 0; i < WEIGHTS.size(); i++) weights.put(WEIGHTS.get(i), DEFAULT_WEIGHTS.get(i));
        return node;
    }

    private ObjectNode publicConfig(ObjectNode value) {
        value.put("hasReference", !value.path("referenceImage").asText("").isEmpty());
        value.remove("referenceImage");
        value.put("hasReferenceVideo", !value.path("referenceVideo").asText("").isEmpty());
        value.remove("referenceVideo");
        return value;
    }

    private void own(UUID owner, String account) {
        accounts.verifyOwnership(owner, account);
        db.update("INSERT INTO studio_automation(account_id,owner_id) VALUES (?,?) ON CONFLICT DO NOTHING", account, owner);
    }

    private Map<String, Object> row(UUID id, UUID owner, String account) {
        var rows = db.queryForList("""
                SELECT id,state,format,mode,source,plan::text,assets::text,review::text,feedback::text,media_id,container_id,
                       publish_at,published_at,created_at,finished_at,error_code,retry_stage,revision
                 FROM studio_runs WHERE id=? AND owner_id=? AND account_id=?
                """, id, owner, account);
        if (rows.isEmpty()) throw new StudioError(HttpStatus.NOT_FOUND, "run_not_found");
        return rows.getFirst();
    }

    private void queuePublication(UUID id, String state, OffsetDateTime at, String eventDetail) {
        db.update("UPDATE studio_runs SET publish_at=? WHERE id=?", at, id);
        transition(id, state, "QUEUE_PUBLISH", at, null, eventDetail);
    }

    void transition(UUID id, String from, String to, OffsetDateTime next, String error) {
        transition(id, from, to, next, error, error);
    }

    private void transition(UUID id, String from, String to, OffsetDateTime next, String error, String eventDetail) {
        var deadline = to.equals("COMPLETE") || to.equals("CANCELLED") ? now() : null;
        if (db.update("""
                UPDATE studio_runs SET state=?,next_at=?,lease_until=NULL,error_code=?,finished_at=?,
                       attempts=CASE WHEN state=? THEN attempts ELSE 0 END
                 WHERE id=? AND state=?
                """, to, next, error, deadline, to, id, from) == 0) {
            throw new StudioError(HttpStatus.CONFLICT, "run_state_changed");
        }
        event(id, to, eventDetail);
    }

    void event(UUID id, String state, String detail) {
        db.update("INSERT INTO studio_run_events(run_id,state,detail) VALUES (?,?,?)", id, state, detail);
    }

    JsonNode read(Object value) {
        if (value == null) return json.nullNode();
        try {
            return json.readTree(value.toString());
        } catch (java.io.IOException ex) {
            throw new IllegalStateException("Invalid stored studio data", ex);
        }
    }

    static OffsetDateTime now() { return OffsetDateTime.now(ZoneOffset.UTC); }

    static void requireState(String current, String... allowed) {
        if (!Arrays.asList(allowed).contains(current)) throw bad("invalid_run_state");
    }

    static StudioError bad(String code) { return new StudioError(HttpStatus.BAD_REQUEST, code); }

    private static void found(int count) {
        if (count == 0) throw new StudioError(HttpStatus.NOT_FOUND, "evidence_not_found");
    }

    private static String choice(JsonNode input, String key, Set<String> values) {
        String value = input.path(key).asText();
        if (!values.contains(value)) throw bad("invalid_" + key.toLowerCase(Locale.ROOT));
        return value;
    }

    private static String bounded(JsonNode input, String key, int max, boolean blank) {
        String value = input.path(key).asText("").strip();
        if (value.length() > max || (!blank && value.isEmpty())) throw bad("invalid_" + key.toLowerCase(Locale.ROOT));
        return value;
    }

    private static int numeric(JsonNode input, ObjectNode output, String key, int min, int max) {
        JsonNode value = input.path(key);
        if (!value.isIntegralNumber() || !value.canConvertToInt() || value.asInt() < min || value.asInt() > max) {
            throw bad("invalid_" + key.toLowerCase(Locale.ROOT));
        }
        output.put(key, value.asInt());
        return value.asInt();
    }
}
