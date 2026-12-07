package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.util.HtmlUtils;

@RestController
@RequestMapping("/api/work-site")
class WorkSiteController {
    private static final String PROOF = "X-Studio-Work-Proof";
    private static final String CONNECT = "studio.workSite.connection";
    private static final String REVIEW = "studio.workSite.approval";
    private static final String HTML = "text/html;charset=UTF-8";
    private static final DateTimeFormatter KOREA_TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss 'KST'")
            .withZone(ZoneId.of("Asia/Seoul"));
    private final WorkSiteIdentity identity;
    private final Accounts accounts;
    private final ContentStudio studio;
    private final WorkDrafts drafts;
    private final ContentWorkerClient worker;
    private final WorkInsights insights;
    private final WorkMediaLinks links;
    private final boolean publishingEnabled;

    WorkSiteController(WorkSiteIdentity identity, Accounts accounts, ContentStudio studio, WorkDrafts drafts,
                       ContentWorkerClient worker, WorkInsights insights, WorkMediaLinks links,
                       @Value("${STUDIO_PUBLISH_ENABLED:false}") boolean publishingEnabled) {
        this.identity = identity;
        this.accounts = accounts;
        this.studio = studio;
        this.drafts = drafts;
        this.worker = worker;
        this.insights = insights;
        this.links = links;
        this.publishingEnabled = publishingEnabled;
    }

    @GetMapping(value = "/connect", produces = HTML)
    String connectPage(HttpServletRequest request, @RequestParam String proof) {
        return browser(() -> {
            var claims = identity.verify(proof, "connect");
            UUID owner = StudioController.requireUser(request);
            String subject = claims.path("sub").asText();
            Connection linked = connection(subject);
            if (linked != null && !owner.equals(linked.owner())) {
                throw new StudioError(HttpStatus.CONFLICT, "work_site_linked_elsewhere");
            }
            var intent = new Form(UUID.randomUUID().toString(), owner, subject, null, null,
                    expiry(claims));
            request.getSession().setAttribute(CONNECT, intent);
            var options = new StringBuilder();
            for (var account : accounts.list(owner)) {
                options.append("<option value=\"").append(html(account.id())).append('"');
                if (linked != null && linked.account().equals(account.id())) options.append(" selected");
                options.append(">@").append(html(account.username())).append("</option>");
            }
            if (options.isEmpty()) return page("인스타그램 계정 연결", """
                    <p>Studio에서 사용할 인스타그램 계정을 먼저 연결해 주세요.</p>
                    <p><a href="/#studio">Studio 열기</a></p>
                    """);
            return page("ChatGPT Work 연결", """
                    <p>선택한 계정의 게시물과 성과 조회, 초안 저장을 삐야기 Studio 연결에 허용합니다.</p>
                    <p>실제 게시와 예약은 게시물마다 확인합니다.</p>
                    <form method="post" action="/api/work-site/connect">
                      <input type="hidden" name="nonce" value="%s">
                      <label>인스타그램 계정 <select name="account">%s</select></label>
                      <button name="action" value="allow">연결 허용</button>
                      %s
                    </form>
                    """.formatted(intent.nonce(), options, linked == null ? ""
                    : "<button name=\"action\" value=\"revoke\">연결 해제</button>"));
        });
    }

    @PostMapping(value = "/connect", consumes = MediaType.APPLICATION_FORM_URLENCODED_VALUE, produces = HTML)
    String connect(HttpServletRequest request, @RequestParam String nonce,
                   @RequestParam String action, @RequestParam String account) {
        return browser(() -> {
            Form form = consume(request, CONNECT, nonce);
            if ("revoke".equals(action)) {
                studio.db.update("DELETE FROM studio_work_site_connections WHERE site_subject=? AND owner_id=?",
                        form.subject(), form.owner());
                return page("연결 해제 완료", siteLink());
            }
            if (!"allow".equals(action)) throw ContentStudio.bad("unknown_action");
            int changed = studio.db.update("""
                    INSERT INTO studio_work_site_connections(site_subject,owner_id,account_id)
                    SELECT ?,owner_id,instagram_id FROM instagram_accounts WHERE instagram_id=? AND owner_id=?
                    ON CONFLICT (site_subject) DO UPDATE SET account_id=EXCLUDED.account_id,connected_at=now()
                    WHERE studio_work_site_connections.owner_id=EXCLUDED.owner_id
                    """, form.subject(), account, form.owner());
            if (changed != 1) throw new StudioError(HttpStatus.CONFLICT, "work_site_account_unavailable");
            return page("ChatGPT Work 연결 완료", "<p>이제 Work에서 초안을 저장하거나 인스타그램 성과를 조회할 수 있습니다.</p>" + siteLink());
        });
    }

    @GetMapping("/connection")
    Map<String, String> status(@RequestHeader(PROOF) String proof) {
        var target = target(proof, "connection");
        return Map.of("username", target.username());
    }

    @PostMapping("/drafts")
    Map<String, Object> save(@RequestHeader(PROOF) String proof, @RequestBody JsonNode body) {
        var target = target(proof, "save");
        UUID id = drafts.saveAttachments(target.owner(), target.account(), body, worker);
        return state(target, id, false);
    }

    @GetMapping("/drafts/{id}")
    Map<String, Object> draft(@RequestHeader(PROOF) String proof, @PathVariable UUID id,
                              @RequestParam(defaultValue = "false") boolean downloads) {
        var target = target(proof, "draft");
        return state(target, id, downloads);
    }

    @GetMapping("/posts")
    WorkInsights.MediaList posts(@RequestHeader(PROOF) String proof,
                                 @RequestParam(required = false) String cursor,
                                 @RequestParam(defaultValue = "all") String format) {
        var target = target(proof, "posts");
        return insights.media(target.owner(), target.account(), target.username(), cursor, format);
    }

    @GetMapping("/posts/{id}/insights")
    WorkInsights.Report metrics(@RequestHeader(PROOF) String proof, @PathVariable String id) {
        var target = target(proof, "insights");
        return insights.report(target.owner(), target.account(), id);
    }

    @GetMapping(value = "/publish/review", produces = HTML)
    String review(HttpServletRequest request, @RequestParam String proof) {
        return browser(() -> {
            var claims = identity.verify(proof, "publish");
            String subject = claims.path("sub").asText();
            UUID owner = StudioController.requireUser(request);
            Connection linked = requireConnection(subject);
            if (!owner.equals(linked.owner())) throw unavailable();
            UUID id;
            OffsetDateTime requested;
            try {
                id = UUID.fromString(claims.path("draft").asText());
                String when = claims.path("when").asText();
                requested = when.isBlank() ? null : OffsetDateTime.parse(when);
            } catch (IllegalArgumentException | java.time.DateTimeException ex) {
                throw ContentStudio.bad("invalid_work_site_publish_request");
            }
            var run = workRun(linked, id);
            ContentStudio.requireState((String) run.get("state"), "WORK_DRAFT");
            requirePublishing(linked, requested);
            var form = new Form(UUID.randomUUID().toString(), owner, subject, id,
                    new Publication(linked.account(), requested), expiry(claims));
            request.getSession().setAttribute(REVIEW, form);
            var plan = (JsonNode) run.get("plan");
            String at = requested == null ? "즉시 게시" : KOREA_TIME.format(requested);
            return page("Instagram 게시 확인", """
                    <p>계정 <strong>@%s</strong></p>
                    <p>게시 시각 <strong>%s</strong></p>
                    <pre>%s</pre>
                    %s
                    <form method="post" action="/api/work-site/publish/review">
                      <input type="hidden" name="nonce" value="%s">
                      <button>%s</button>
                    </form>
                    """.formatted(html(linked.username()), html(at), html(plan.path("caption").asText()),
                    images(linked.account(), id, (JsonNode) run.get("assets")), form.nonce(),
                    requested == null ? "확인하고 지금 게시" : "확인하고 예약"));
        });
    }

    @PostMapping(value = "/publish/review", consumes = MediaType.APPLICATION_FORM_URLENCODED_VALUE, produces = HTML)
    ResponseEntity<String> approve(HttpServletRequest request, @RequestParam String nonce) {
        try {
            Form form = consume(request, REVIEW, nonce);
            Publication publication = form.publication();
            studio.tx.executeWithoutResult(status -> {
                accounts.verifyOwnership(form.owner(), publication.account());
                studio.config(form.owner(), publication.account(), true);
                var linked = requireConnection(form.subject(), true);
                if (!form.owner().equals(linked.owner()) || !publication.account().equals(linked.account())) {
                    throw unavailable();
                }
                workRun(linked, form.draft());
                requirePublishing(linked, publication.when());
                var body = studio.json.createObjectNode();
                if (publication.when() != null) body.put("publishAt", publication.when().toString());
                studio.action(form.owner(), publication.account(), form.draft(),
                        publication.when() == null ? "publish-now" : "approve-publish", body);
            });
            return ResponseEntity.status(HttpStatus.SEE_OTHER)
                    .location(URI.create(browserPath(publication.account(), form.draft()))).build();
        } catch (StudioError ex) {
            return ResponseEntity.status(ex.status).contentType(MediaType.parseMediaType(HTML)).body(browserError(ex));
        }
    }

    @GetMapping(value = "/drafts/{id}/view", produces = HTML)
    String draftPage(HttpServletRequest request, @PathVariable UUID id, @RequestParam String account) {
        return browser(() -> {
            UUID owner = StudioController.requireUser(request);
            var owned = accounts.list(owner).stream().filter(candidate -> candidate.id().equals(account)).findFirst()
                    .orElseThrow(WorkSiteController::unavailable);
            var linked = new Connection(owner, account, owned.username());
            var status = state(linked, id, false);
            String state = (String) status.get("state");
            String label = status.get("published_at") != null ? "게시 완료" : switch (state) {
                case "WORK_DRAFT" -> "초안 저장됨";
                case "QUEUE_PUBLISH" -> "게시 대기";
                case "WAIT_CONTAINER", "SENDING_PUBLISH", "CONFIRM_PUBLISHED" -> "게시 처리 중";
                case "PUBLISH_UNCERTAIN" -> "게시 결과 확인 필요";
                case "FAILED" -> "게시 실패";
                case "CANCELLED" -> "취소됨";
                default -> state;
            };
            String link = status.get("permalink") instanceof String url
                    ? "<p><a href=\"" + html(url) + "\">인스타그램 게시물 열기</a></p>" : "";
            return page(label, "<p>계정 <strong>@" + html(owned.username()) + "</strong></p>"
                    + time("예약·요청 시각", status.get("publish_at"))
                    + time("실제 게시 시각", status.get("published_at"))
                    + link + "<p><a href=\"/#studio\">Studio 열기</a> · <a href=\""
                    + html(browserPath(account, id)) + "\">상태 새로고침</a></p>");
        });
    }

    private Map<String, Object> state(Connection target, UUID id, boolean downloads) {
        var run = workRun(target, id);
        var result = new LinkedHashMap<String, Object>();
        result.put("draftId", id);
        result.put("username", target.username());
        result.put("viewPath", browserPath(target.account(), id));
        for (String field : List.of("state", "format", "publish_at", "published_at", "media_id", "error_code")) {
            if (run.get(field) != null) result.put(field, run.get(field));
        }
        var assets = (JsonNode) run.get("assets");
        result.put("imageCount", assets.size());
        if (downloads) {
            var files = new ArrayList<WorkMediaLinks.Link>();
            for (var file : assets) files.add(links.issue(id, file.asText()));
            result.put("downloads", files);
        }
        if (run.get("published_at") != null) {
            try {
                result.put("permalink", studio.publishedLink(target.owner(), target.account(), id));
            } catch (StudioError ex) {
                result.put("permalinkError", ex.code);
            }
        }
        return result;
    }

    private Map<String, Object> workRun(Connection target, UUID id) {
        var run = studio.run(target.owner(), target.account(), id);
        if (!"WORK".equals(run.get("source"))) throw new StudioError(HttpStatus.NOT_FOUND, "run_not_found");
        return run;
    }

    private void requirePublishing(Connection target, OffsetDateTime requested) {
        if (!publishingEnabled) throw new StudioError(HttpStatus.CONFLICT, "publishing_disabled");
        if (studio.settings(target.owner(), target.account()).path("paused").asBoolean()) {
            throw new StudioError(HttpStatus.CONFLICT, "publishing_paused");
        }
        OffsetDateTime now = ContentStudio.now();
        if (requested != null && (!requested.isAfter(now) || requested.isAfter(now.plusDays(90)))) {
            throw ContentStudio.bad("invalid_publish_time");
        }
    }

    private Connection target(String proof, String scope) {
        return requireConnection(identity.verify(proof, scope).path("sub").asText());
    }

    private Connection requireConnection(String subject) {
        return requireConnection(subject, false);
    }

    private Connection requireConnection(String subject, boolean lock) {
        var result = connection(subject, lock);
        if (result == null) throw unavailable();
        return result;
    }

    private Connection connection(String subject) {
        return connection(subject, false);
    }

    private Connection connection(String subject, boolean lock) {
        return studio.db.query("""
                SELECT c.owner_id,c.account_id,i.username FROM studio_work_site_connections c
                JOIN instagram_accounts i ON i.instagram_id=c.account_id AND i.owner_id=c.owner_id
                WHERE c.site_subject=?
                """ + (lock ? " FOR UPDATE OF c" : ""), (rs, row) -> new Connection(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3)),
                subject).stream().findFirst().orElse(null);
    }

    private static Form consume(HttpServletRequest request, String name, String nonce) {
        UUID current = StudioController.requireUser(request);
        var session = request.getSession(false);
        synchronized (session) {
            Object stored = session.getAttribute(name);
            if (!(stored instanceof Form form) || !current.equals(form.owner()) || !form.expiry().isAfter(Instant.now())
                    || !MessageDigest.isEqual(form.nonce().getBytes(StandardCharsets.US_ASCII),
                            nonce.getBytes(StandardCharsets.US_ASCII))) {
                throw new StudioError(HttpStatus.FORBIDDEN, "work_site_form_expired");
            }
            session.removeAttribute(name);
            return form;
        }
    }

    private static String images(String account, UUID id, JsonNode assets) {
        StringBuilder result = new StringBuilder("<div class=\"images\">");
        int page = 0;
        for (var asset : assets) {
            String file = asset.asText();
            if (!WorkDrafts.isImageFile(file)) continue;
            result.append("<img width=\"260\" loading=\"lazy\" alt=\"이미지 ").append(++page)
                    .append("\" src=\"/api/accounts/").append(html(account)).append("/studio/runs/")
                    .append(id).append("/assets/").append(file).append("\">");
        }
        return result.append("</div>").toString();
    }

    private static String time(String label, Object value) {
        if (value instanceof java.sql.Timestamp time) value = time.toInstant();
        if (value instanceof OffsetDateTime time) value = time.toInstant();
        return value instanceof Instant time ? "<p>" + label + " <strong>" + KOREA_TIME.format(time) + "</strong></p>" : "";
    }

    private static String browserPath(String account, UUID id) {
        return "/api/work-site/drafts/" + id + "/view?account=" + account;
    }

    private static Instant expiry(JsonNode claims) {
        return Instant.ofEpochSecond(claims.path("exp").asLong());
    }

    private static StudioError unavailable() {
        return new StudioError(HttpStatus.FORBIDDEN, "work_site_connection_required");
    }

    private String siteLink() {
        return "<p><a href=\"" + html(identity.issuer()) + "\">삐야기 Studio 연결로 돌아가기</a></p>";
    }

    private String browserError(StudioError ex) {
        String detail = switch (ex.code) {
            case "login_required" -> "이 브라우저에서 Studio에 로그인한 뒤 Work 링크를 다시 열어 주세요.";
            case "invalid_work_site_proof", "work_site_form_expired" -> "요청 시간이 지났습니다. Work에서 링크를 다시 열어 주세요.";
            case "publishing_disabled" -> "Studio 서버의 Instagram 발행 설정을 켜 주세요.";
            case "publishing_paused" -> "Studio에서 발행을 재개한 뒤 다시 요청해 주세요.";
            case "invalid_publish_time" -> "현재 이후 90일 이내로 예약 시간을 지정해 주세요.";
            case "invalid_run_state" -> "이 초안은 이미 처리됐습니다. Studio에서 게시 상태를 확인해 주세요.";
            default -> "Studio에서 연결 상태 또는 초안을 확인해 주세요.";
        };
        return page("요청을 처리할 수 없습니다", "<p>" + detail + "</p><p><a href=\"/#studio\">Studio 열기</a></p>" + siteLink());
    }

    private String browser(java.util.function.Supplier<String> render) {
        try {
            return render.get();
        } catch (StudioError ex) {
            return browserError(ex);
        }
    }

    @ModelAttribute
    void headers(HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        response.setHeader("Referrer-Policy", "no-referrer");
        response.setHeader("Content-Security-Policy",
                "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
    }

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String, String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).body(Map.of("error", ex.code));
    }

    private static String html(String value) {
        return HtmlUtils.htmlEscape(value);
    }

    private static String page(String title, String body) {
        return """
                <!doctype html><html lang="ko"><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <title>%s</title><style>
                body{margin:2rem auto;padding:0 1.2rem;max-width:44rem;font:1rem/1.65 system-ui,sans-serif;color:#27223a;background:#fbf9ff}
                a{color:#4c2bb1} button,select{font:inherit;padding:.55rem .8rem;margin:.35rem;border-radius:.55rem;border:1px solid #b7a7dd}
                button{background:#562fc1;color:white;cursor:pointer} pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;padding:1rem;background:white}
                .images{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0} img{max-width:100%%;height:auto;object-fit:contain;align-self:flex-start}
                </style></head><body><main><h1>%s</h1>%s</main></body></html>
                """.formatted(html(title), html(title), body);
    }

    private record Connection(UUID owner, String account, String username) {}
    private record Publication(String account, OffsetDateTime when) {}
    private record Form(String nonce, UUID owner, String subject, UUID draft, Publication publication, Instant expiry) {}
}
