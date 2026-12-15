package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.*;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.*;
import java.util.*;
import java.util.function.BiFunction;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
class AutomationEngine {
    private static final Logger LOG = LoggerFactory.getLogger(AutomationEngine.class);
    private static final int[] HOURS = {1, 24, 72, 168};
    private final ContentStudio studio;
    private final ContentWorkerClient worker;
    private final InstagramData data;
    private final Accounts accounts;
    private final boolean publishEnabled;
    private final WorkMediaLinks links;
    @Value("${studio.legacy-ai.enabled:false}")
    private boolean legacyAi;
    private final long textCost;
    private final long imageCost;

    AutomationEngine(ContentStudio studio, ContentWorkerClient worker, InstagramData data, Accounts accounts,
            WorkMediaLinks links, @Value("${STUDIO_PUBLISH_ENABLED:false}") boolean publishEnabled,
            @Value("${STUDIO_TEXT_RESERVE_MICROUSD:100000}") long textCost,
            @Value("${STUDIO_IMAGE_RESERVE_MICROUSD:250000}") long imageCost) {
        if (textCost <= 0 || imageCost <= 0 || textCost > 100_000_000 || imageCost > 100_000_000) {
            throw new IllegalArgumentException("Invalid automation budget reserves");
        }
        this.studio = studio;
        this.worker = worker;
        this.data = data;
        this.accounts = accounts;
        this.links = links;
        this.publishEnabled = publishEnabled;
        this.textCost = textCost;
        this.imageCost = imageCost;
    }

    @Scheduled(fixedDelayString = "PT10S", initialDelayString = "${studio.automation.initial-delay:PT5S}")
    void tick() {
        if (legacyAi) queueRecurring();
        Job job = claim();
        if (job == null) return;
        try {
            if (!legacyAi && Set.of("PLAN", "RENDER", "REVIEW").contains(job.state())) {
                studio.transition(job.id(), job.state(), "FAILED", null, "work_import_required");
                return;
            }
            switch (job.state()) {
                case "PLAN" -> plan(job);
                case "RENDER" -> render(job);
                case "REVIEW" -> review(job);
                case "QUEUE_PUBLISH" -> container(job);
                case "WAIT_CONTAINER" -> ready(job);
                case "SENDING_PUBLISH" -> studio.transition(job.id(), job.state(), "PUBLISH_UNCERTAIN", null,
                        "publish_result_unknown");
                case "CONFIRM_PUBLISHED" -> verify(job);
                case "PUBLISHED" -> snapshot(job);
                default -> throw new IllegalStateException("Unexpected automation state");
            }
        } catch (StudioError ex) {
            if (!"run_state_changed".equals(ex.code)) failure(job, ex.code);
        } catch (RuntimeException ex) {
            LOG.error("Automation run {} failed in {} ({})", job.id(), job.state(), ex.getClass().getSimpleName());
            failure(job, "automation_error");
        }
    }

    private void queueRecurring() {
        studio.tx.executeWithoutResult(status -> {
            var rows = studio.db.queryForList("""
                    SELECT a.owner_id,a.account_id FROM studio_automation a
                    JOIN instagram_accounts i ON i.instagram_id=a.account_id AND i.owner_id=a.owner_id
                    WHERE a.next_run_at<=now() AND a.config->>'running'='true'
                      AND NOT i.needs_reconnect AND i.token_expires_at>now()
                    ORDER BY a.next_run_at LIMIT 10 FOR UPDATE OF a SKIP LOCKED
                    """);
            for (var item : rows) {
                UUID owner = (UUID) item.get("owner_id");
                String account = (String) item.get("account_id");
                ObjectNode settings = studio.config(owner, account, true);
                OffsetDateTime next = ContentStudio.now().plusHours(settings.path("everyHours").asInt());
                try {
                    studio.enqueue(owner, account, settings);
                } catch (StudioError ex) {
                    if (!"run_already_active".equals(ex.code)) throw ex;
                }
                studio.db.update("UPDATE studio_automation SET next_run_at=? WHERE owner_id=? AND account_id=?",
                        next, owner, account);
            }
        });
    }

    private Job claim() {
        return studio.tx.execute(status -> {
            List<Job> rows = studio.db.query("""
                    SELECT r.* FROM studio_runs r JOIN studio_automation a
                    ON a.owner_id=r.owner_id AND a.account_id=r.account_id
                    JOIN instagram_accounts i ON i.owner_id=r.owner_id AND i.instagram_id=r.account_id
                    WHERE r.next_at<=now() AND (r.lease_until IS NULL OR r.lease_until<=now())
                    AND (r.state NOT IN ('QUEUE_PUBLISH','WAIT_CONTAINER') OR a.config->>'paused' IS DISTINCT FROM 'true')
                    ORDER BY r.next_at LIMIT 1 FOR UPDATE OF r SKIP LOCKED
                    """, (rs, row) -> job(rs));
            if (rows.isEmpty()) return null;
            Job chosen = rows.getFirst();
            studio.db.update("UPDATE studio_runs SET lease_until=now()+interval '50 minutes',attempts=attempts+1 WHERE id=?",
                    chosen.id());
            return chosen;
        });
    }

    private Job job(ResultSet rs) throws SQLException {
        return new Job(rs.getObject("id", UUID.class), rs.getObject("owner_id", UUID.class), rs.getString("account_id"),
                rs.getString("format"), rs.getString("mode"), rs.getString("state"), rs.getString("source"), studio.read(rs.getString("brand")),
                studio.read(rs.getString("evidence")), studio.read(rs.getString("history")), studio.read(rs.getString("plan")),
                studio.read(rs.getString("assets")), studio.read(rs.getString("selected_pages")), rs.getString("container_id"),
                rs.getString("media_id"), rs.getObject("published_at", OffsetDateTime.class), rs.getInt("snapshot_index"),
                rs.getInt("attempts") + 1, rs.getInt("revision"));
    }

    private void plan(Job job) {
        ObjectNode payload = payload(job);
        ArrayNode history = (ArrayNode) payload.get("history");
        var latest = data.media(job.owner(), job.account(), null);
        for (JsonNode media : latest.items()) {
            if (history.size() >= 12) break;
            String caption = media.path("caption").asText("");
            var reference = history.addObject().put("caption", caption.substring(0, Math.min(500, caption.length())))
                    .put("format", media.path("media_product_type").asText(""));
            for (String field : List.of("like_count", "comments_count", "timestamp")) {
                if (media.hasNonNull(field)) reference.set(field, media.get(field));
            }
        }
        ArrayNode sources = job.evidence().deepCopy();
        try {
            Set<String> titles = new HashSet<>();
            sources.forEach(source -> titles.add(source.path("title").asText()));
            for (JsonNode item : worker.trends().path("items")) {
                if (sources.size() >= 30) break;
                if (titles.add(item.path("title").asText())) sources.add(item);
            }
        } catch (StudioError ex) {
            studio.event(job.id(), job.state(), "trends_unavailable");
        }
        payload.set("evidence", sources);
        try {
            payload.set("audience", studio.json.valueToTree(data.audience(job.owner(), job.account())));
        } catch (StudioError ex) {
            studio.event(job.id(), job.state(), "audience_unavailable");
        }
        long usage = reserve(job, textCost);
        JsonNode plan = worker.work("plan", payload);
        recordUsage(usage, plan);
        int count = Set.of("IMAGE", "THUMBNAIL").contains(job.format()) ? 1 : job.brand().path("pageCount").asInt();
        validatePlan(plan, count);
        studio.tx.executeWithoutResult(status -> {
            studio.db.update("UPDATE studio_runs SET evidence=?::jsonb,history=?::jsonb WHERE id=? AND state=?",
                    sources.toString(), history.toString(), job.id(), job.state());
            save(job, "plan", plan, job.mode().equals("MANUAL") ? "APPROVE_PLAN" : "RENDER");
        });
    }

    static void validatePlan(JsonNode plan, int count) {
        for (String field : List.of("title", "topic", "hook", "caption", "cta")) {
            String value = plan.path(field).asText("");
            if (value.isBlank() || value.length() > (field.equals("caption") ? 1800 : 350)) {
                throw ContentStudio.bad("invalid_plan");
            }
        }
        for (String field : List.of("sources", "claims", "hashtags")) {
            if (!plan.path(field).isArray() || plan.path(field).size() > 30) throw ContentStudio.bad("invalid_plan");
            for (JsonNode item : plan.path(field)) {
                if (!item.isTextual() || item.asText().length() > 1600) throw ContentStudio.bad("invalid_plan");
            }
        }
        if (count < 1 || count > 8 || !plan.path("scenes").isArray() || plan.path("scenes").size() != count
                || caption(plan).isBlank() || caption(plan).codePointCount(0, caption(plan).length()) > 2200) {
            throw ContentStudio.bad("invalid_plan");
        }
        for (JsonNode scene : plan.path("scenes")) {
            if (!scene.path("visual").isTextual() || scene.path("visual").asText().isBlank()
                    || scene.path("visual").asText().length() > 1800 || !scene.path("script").isTextual()
                    || scene.path("script").asText().length() > 170 || !scene.path("seconds").isIntegralNumber()
                    || scene.path("seconds").asInt() < 2 || scene.path("seconds").asInt() > 12) {
                throw ContentStudio.bad("invalid_plan");
            }
        }
    }

    static String caption(JsonNode plan) {
        if (!plan.has("cta")) return plan.path("caption").asText();
        StringJoiner tags = new StringJoiner(" ");
        for (JsonNode item : plan.path("hashtags")) {
            String tag = item.asText().replaceFirst("^#", "");
            if (tag.matches("[\\p{L}\\p{M}\\p{N}_]{1,60}")) tags.add("#" + tag);
        }
        return (plan.path("caption").asText() + "\n\n" + plan.path("cta").asText() + "\n\n" + tags).strip();
    }

    private void render(Job job) {
        int count = job.pages().isEmpty() ? job.plan().path("scenes").size() : job.pages().size();
        long usage = reserve(job, imageCost * count);
        ObjectNode payload = payload(job);
        payload.set("brand", job.brand());
        JsonNode result = worker.work("render", payload);
        recordUsage(usage, result);
        JsonNode files = result.path("files");
        if (!files.isArray() || files.size() != job.plan().path("scenes").size() + (job.format().equals("REEL") ? 1 : 0)) {
            throw ContentStudio.bad("invalid_render_output");
        }
        for (JsonNode file : files) {
            if (!file.asText().matches("(page-[1-8]\\.jpg|reel\\.mp4)")) throw ContentStudio.bad("invalid_render_output");
        }
        save(job, "assets", files, job.mode().equals("MANUAL") ? "APPROVE_MEDIA" : "REVIEW");
    }

    private void review(Job job) {
        long usage = reserve(job, textCost);
        JsonNode output = worker.work("review", payload(job));
        recordUsage(usage, output);
        if (!output.path("passed").isBoolean() || !output.path("issues").isArray() || !output.path("revisePages").isArray()) {
            throw ContentStudio.bad("invalid_review_output");
        }
        ObjectNode review = (ObjectNode) output;
        ArrayNode issues = (ArrayNode) review.get("issues");
        Set<String> verified = new HashSet<>();
        job.evidence().forEach(source -> {
            if ("VERIFIED_SOURCE".equals(source.path("kind").asText())) verified.add(source.path("url").asText());
        });
        List<String> claimedSources = new ArrayList<>();
        job.plan().path("sources").forEach(source -> claimedSources.add(source.asText()));
        boolean sourceCheck = job.plan().path("claims").isEmpty()
                || (!claimedSources.isEmpty() && verified.containsAll(claimedSources));
        if (!sourceCheck) issues.add("사실 주장을 뒷받침하는 검증 출처를 운영자가 확인해야 합니다.");
        String topic = job.plan().path("topic").asText().replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
        boolean duplicate = false;
        for (JsonNode past : job.history()) {
            String pastTopic = past.path("topic").asText().replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
            String pastCaption = past.path("caption").asText().replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
            if (topic.equals(pastTopic) || (topic.length() >= 12 && pastCaption.contains(topic))) duplicate = true;
        }
        if (duplicate) issues.add("보관함에 동일한 주제가 있습니다.");
        boolean claimsSupported = job.plan().path("claims").isEmpty() || review.path("claimsSupported").asBoolean();
        if (!claimsSupported) issues.add("출처 메모가 사실 주장을 충분히 뒷받침하는지 확인해야 합니다.");
        boolean passed = review.path("passed").asBoolean() && sourceCheck && claimsSupported && !duplicate;
        review.put("passed", passed);
        List<Integer> pages = new ArrayList<>();
        review.path("revisePages").forEach(page -> {
            if (page.isIntegralNumber() && page.asInt() > 0 && page.asInt() <= job.plan().path("scenes").size()
                    && !pages.contains(page.asInt())) pages.add(page.asInt());
        });
        if (!passed && sourceCheck && !duplicate && !pages.isEmpty() && job.revision() == 0 && !job.mode().equals("MANUAL")) {
            studio.tx.executeWithoutResult(status -> {
                studio.db.update("UPDATE studio_runs SET selected_pages=?::jsonb,revision=revision+1 WHERE id=? AND state=?",
                        studio.json.valueToTree(pages).toString(), job.id(), job.state());
                save(job, "review", review, "RENDER");
            });
            return;
        }
        String next = !passed ? "REVIEW_REQUIRED" : !job.mode().equals("AUTO") ? "APPROVE_PUBLISH"
                : job.format().equals("THUMBNAIL") ? "COMPLETE" : "QUEUE_PUBLISH";
        save(job, "review", review, next);
    }

    private void container(Job job) {
        if (!publishEnabled) throw ContentStudio.bad("publishing_disabled");
        if (!postingAllowed(job)) return;
        String caption = caption(job.plan());
        String id = withToken(job, (instagram, token) -> switch (job.format()) {
            case "REEL" -> instagram.createContainer(job.account(), Map.of(
                    "media_type", "REELS", "video_url", delivery(job, "reel.mp4"),
                    "caption", caption, "share_to_feed", "WORK".equals(job.source()) ? "false" : "true"), token);
            case "IMAGE" -> instagram.createContainer(job.account(), Map.of(
                    "image_url", delivery(job, "page-1.jpg"), "caption", caption), token);
            case "CAROUSEL", "COMIC" -> {
                var children = new ArrayList<String>();
                for (JsonNode asset : job.assets()) {
                    children.add(instagram.createContainer(job.account(), Map.of("is_carousel_item", "true",
                            "image_url", delivery(job, asset.asText())), token));
                }
                yield instagram.createContainer(job.account(), Map.of("media_type", "CAROUSEL",
                        "children", String.join(",", children), "caption", caption), token);
            }
            default -> throw ContentStudio.bad("invalid_publish_type");
        });
        studio.tx.executeWithoutResult(status -> {
            studio.db.update("UPDATE studio_runs SET container_id=?,publish_at=coalesce(publish_at,now()) WHERE id=? AND state=?", id, job.id(), job.state());
            studio.transition(job.id(), job.state(), "WAIT_CONTAINER", ContentStudio.now().plusSeconds(20), null);
        });
    }

    private String delivery(Job job, String file) {
        return "WORK".equals(job.source()) ? links.issue(job.id(), file).url() : worker.delivery(job.id(), file);
    }

    private void ready(Job job) {
        if (!publishEnabled) throw ContentStudio.bad("publishing_disabled");
        if (!postingAllowed(job)) return;
        String status = withToken(job, (instagram, token) -> instagram.containerStatus(job.container(), token));
        switch (status) {
            case "FINISHED" -> send(job);
            case "IN_PROGRESS" -> {
                if (job.attempts() >= 25) throw ContentStudio.bad("container_processing_timeout");
                studio.transition(job.id(), job.state(), job.state(), ContentStudio.now().plusSeconds(45), null);
            }
            case "PUBLISHED" -> studio.transition(job.id(), job.state(), "PUBLISH_UNCERTAIN", null, "publish_result_unknown");
            case "ERROR", "EXPIRED" -> throw ContentStudio.bad("container_" + status.toLowerCase(Locale.ROOT));
            default -> throw ContentStudio.bad("container_unknown_status");
        }
    }

    private void send(Job job) {
        withToken(job, (instagram, token) -> {
            boolean sending = Boolean.TRUE.equals(studio.tx.execute(status -> {
                ObjectNode config = studio.config(job.owner(), job.account(), true);
                if (config.path("paused").asBoolean()) {
                    studio.transition(job.id(), job.state(), job.state(), ContentStudio.now().plusSeconds(30), null);
                    return false;
                }
                studio.transition(job.id(), job.state(), "SENDING_PUBLISH", ContentStudio.now().plusMinutes(10), null);
                return true;
            }));
            if (!sending) return null;
            try {
                String id = instagram.publish(job.account(), job.container(), token);
                studio.tx.executeWithoutResult(status -> {
                    studio.db.update("UPDATE studio_runs SET media_id=? WHERE id=? AND state='SENDING_PUBLISH'", id, job.id());
                    studio.transition(job.id(), "SENDING_PUBLISH", "CONFIRM_PUBLISHED", ContentStudio.now(), null);
                });
            } catch (StudioError ex) {
                if (Set.of("instagram_permission_missing", "instagram_reconnect_required", "instagram_rate_limited").contains(ex.code)) {
                    studio.tx.executeWithoutResult(status -> {
                        studio.db.update("UPDATE studio_runs SET retry_stage='WAIT_CONTAINER' WHERE id=?", job.id());
                        studio.transition(job.id(), "SENDING_PUBLISH", "FAILED", null, ex.code);
                    });
                } else {
                    studio.transition(job.id(), "SENDING_PUBLISH", "PUBLISH_UNCERTAIN", null, ex.code);
                }
            }
            return null;
        });
    }

    private void verify(Job job) {
        JsonNode media = withToken(job, (instagram, token) -> instagram.verifyPublishedMedia(job.media(), token));
        if (!job.media().equals(media.path("id").asText()) || media.path("permalink").asText("").isBlank()
                || media.path("owner").path("id").asText("").isBlank()) {
            throw ContentStudio.bad("published_media_not_confirmed");
        }
        OffsetDateTime posted = parseTimestamp(media.path("timestamp").asText());
        studio.tx.executeWithoutResult(status -> {
            studio.db.update("UPDATE studio_runs SET published_at=? WHERE id=?", posted, job.id());
            studio.transition(job.id(), job.state(), "PUBLISHED", posted.plusHours(1), null);
        });
    }

    private boolean postingAllowed(Job job) {
        return Boolean.TRUE.equals(studio.tx.execute(status -> {
            ObjectNode cfg = studio.config(job.owner(), job.account(), true);
            if (cfg.path("paused").asBoolean()) {
                studio.transition(job.id(), job.state(), job.state(), ContentStudio.now().plusSeconds(30), null);
                return false;
            }
            ZoneId zone = ZoneId.of("Asia/Seoul");
            var start = ContentStudio.now().atZoneSameInstant(zone).toLocalDate().atStartOfDay(zone);
            Integer posted = studio.db.queryForObject("""
                    SELECT count(*) FROM studio_runs WHERE owner_id=? AND account_id=? AND
                   (published_at>=? OR (media_id IS NOT NULL AND published_at IS NULL)
                       OR state IN ('SENDING_PUBLISH','CONFIRM_PUBLISHED','PUBLISH_UNCERTAIN'))
                    """, Integer.class, job.owner(), job.account(), start.toOffsetDateTime());
            if (!"WORK".equals(job.source()) && posted != null && posted >= cfg.path("maxPostsDaily").asInt()) {
                studio.transition(job.id(), job.state(), "QUEUE_PUBLISH", start.plusDays(1).toOffsetDateTime(), "daily_post_limit");
                return false;
            }
            return true;
        }));
    }

    private void snapshot(Job job) {
        int age = HOURS[job.snapshotIndex()];
        int latestDue = job.snapshotIndex();
        while (latestDue + 1 < HOURS.length && !job.posted().plusHours(HOURS[latestDue + 1]).isAfter(ContentStudio.now())) latestDue++;
        if (latestDue != job.snapshotIndex()) {
            advanceSnapshot(job, "snapshot_missed_while_offline");
            return;
        }
        JsonNode metrics = studio.json.valueToTree(data.insights(job.owner(), job.account(), job.media()));
        List<JsonNode> peers = studio.db.queryForList("""
                SELECT s.metrics::text AS metrics FROM studio_snapshots s JOIN studio_runs r ON r.id=s.run_id
                 WHERE r.owner_id=? AND r.account_id=? AND r.format=? AND r.id<>? AND s.age_hours=?
                   AND s.collected_at BETWEEN r.published_at + (? * interval '1 hour') - interval '15 minutes'
                                          AND r.published_at + (? * interval '1 hour') + interval '2 hours'
                 ORDER BY r.published_at DESC LIMIT 30
                """, job.owner(), job.account(), job.format(), job.id(), age, age, age).stream()
                .map(row -> studio.read(row.get("metrics"))).toList();
        if (ContentStudio.now().isAfter(job.posted().plusHours(age).plusHours(2))) peers = List.of();
        JsonNode evaluation = studio.json.valueToTree(PerformanceScore.evaluate(metrics, peers,
                studio.settings(job.owner(), job.account()).path("weights"), job.format()));
        studio.db.update("""
                INSERT INTO studio_snapshots(run_id,age_hours,metrics,evaluation) VALUES (?,?,?::jsonb,?::jsonb)
                ON CONFLICT(run_id,age_hours) DO NOTHING
                """, job.id(), age, metrics.toString(), evaluation.toString());
        if (age >= 24 && legacyAi && !"WORK".equals(job.source())) {
            try {
                long usage = reserve(job, textCost);
                ObjectNode payload = payload(job);
                ObjectNode input = payload.putObject("metrics");
                input.put("ageHours", age).put("format", job.format()).put("publishedAt", job.posted().toString())
                        .put("pageCount", job.plan().path("scenes").size());
                input.put("delayMinutes", Math.max(0, Duration.between(job.posted().plusHours(age), ContentStudio.now()).toMinutes()));
                input.set("snapshot", metrics);
                input.set("evaluation", evaluation);
                input.set("content", job.plan());
                JsonNode feedback = worker.work("feedback", payload);
                recordUsage(usage, feedback);
                studio.db.update("UPDATE studio_runs SET feedback=?::jsonb WHERE id=?", feedback.toString(), job.id());
            } catch (StudioError ex) {
                studio.event(job.id(), job.state(), ex.code);
            }
        }
        advanceSnapshot(job, null);
    }

    private void advanceSnapshot(Job job, String error) {
        studio.tx.executeWithoutResult(status -> {
            int index = job.snapshotIndex() + 1;
            studio.db.update("UPDATE studio_runs SET snapshot_index=?,attempts=0 WHERE id=?", index, job.id());
            studio.transition(job.id(), job.state(), index == HOURS.length ? "COMPLETE" : "PUBLISHED",
                    index == HOURS.length ? null : job.posted().plusHours(HOURS[index]), error);
        });
    }

    private long reserve(Job job, long cost) {
        return studio.tx.execute(status -> {
            ObjectNode cfg = studio.config(job.owner(), job.account(), true);
            var totals = studio.usageTotals(job.owner(), job.account(), ContentStudio.now());
            if (((Number) totals.get("daily_reserved")).longValue() + cost > cfg.path("dailyBudgetCents").asLong() * 10000
                    || ((Number) totals.get("monthly_reserved")).longValue() + cost > cfg.path("monthlyBudgetCents").asLong() * 10000) {
                throw ContentStudio.bad("budget_exceeded");
            }
            return studio.db.queryForObject("""
                    INSERT INTO studio_usage(owner_id,account_id,run_id,stage,reserved_microusd)
                    VALUES (?,?,?,?,?) RETURNING id
                    """, Long.class, job.owner(), job.account(), job.id(), job.state(), cost);
        });
    }

    private void recordUsage(long id, JsonNode result) {
        studio.db.update("UPDATE studio_usage SET input_tokens=?,output_tokens=?,image_count=? WHERE id=?",
                result.path("inputTokens").asInt(), result.path("outputTokens").asInt(), result.path("generatedImages").asInt(), id);
    }

    private ObjectNode payload(Job job) {
        ObjectNode result = studio.json.createObjectNode().put("run_id", job.id().toString()).put("format", job.format());
        ObjectNode brand = job.brand().deepCopy();
        brand.remove(List.of("referenceImage", "referenceVideo"));
        result.set("brand", brand);
        result.set("evidence", job.evidence());
        result.set("history", job.history());
        result.set("plan", job.plan().isObject() ? job.plan() : studio.json.createObjectNode());
        result.set("pages", job.pages());
        return result;
    }

    private void save(Job job, String column, JsonNode result, String next) {
        studio.tx.executeWithoutResult(status -> {
            studio.db.update("UPDATE studio_runs SET " + column + "=?::jsonb WHERE id=? AND state=?",
                    result.toString(), job.id(), job.state());
            studio.transition(job.id(), job.state(), next,
                    Set.of("RENDER", "REVIEW", "QUEUE_PUBLISH").contains(next) ? ContentStudio.now() : null, null);
        });
    }

    private <T> T withToken(Job job, BiFunction<InstagramClient, String, T> operation) {
        return accounts.withAccount(job.owner(), job.account(), operation);
    }

    private void failure(Job job, String code) {
        studio.tx.executeWithoutResult(status -> {
            String current = studio.db.query("SELECT state FROM studio_runs WHERE id=?", (rs, index) -> rs.getString(1),
                    job.id()).stream().findFirst().orElse("");
            if (!job.state().equals(current)) return;
            boolean temporary = Set.of("instagram_unreachable", "instagram_rate_limited", "worker_unreachable",
                    "openai_unreachable", "gcs_delivery_failed").contains(code);
            if (job.state().equals("PUBLISHED") && (job.attempts() >= 3 || !temporary)) {
                advanceSnapshot(job, code);
            } else if (job.attempts() < 3 && (temporary || job.state().equals("CONFIRM_PUBLISHED"))) {
                studio.transition(job.id(), current, current, ContentStudio.now().plusMinutes(job.attempts()), code);
            } else if ("WORK".equals(job.source()) && current.equals("WAIT_CONTAINER")
                    && Set.of("container_error", "container_expired", "container_processing_timeout").contains(code)
                    && job.revision() < 2) {
                studio.db.update("UPDATE studio_runs SET revision=revision+1,container_id=NULL WHERE id=?", job.id());
                studio.transition(job.id(), current, "QUEUE_PUBLISH", ContentStudio.now().plusSeconds(45), code);
            } else {
                String retry = switch (current) {
                    case "WAIT_CONTAINER" -> Set.of("container_error", "container_expired", "container_processing_timeout")
                            .contains(code) ? "QUEUE_PUBLISH" : current;
                    default -> current;
                };
                studio.db.update("UPDATE studio_runs SET retry_stage=? WHERE id=?", retry, job.id());
                studio.transition(job.id(), current, "FAILED", null, code);
            }
        });
    }

    static OffsetDateTime parseTimestamp(String raw) {
        try {
            return OffsetDateTime.parse(raw.replaceFirst("([+-]\\d{2})(\\d{2})$", "$1:$2"));
        } catch (DateTimeException ex) {
            throw ContentStudio.bad("invalid_media_timestamp");
        }
    }

    private record Job(UUID id, UUID owner, String account, String format, String mode, String state, String source,
                       JsonNode brand, JsonNode evidence, JsonNode history, JsonNode plan, JsonNode assets,
                       JsonNode pages, String container, String media, OffsetDateTime posted, int snapshotIndex,
                       int attempts, int revision) {}
}
