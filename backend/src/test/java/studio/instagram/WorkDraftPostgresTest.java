package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "STUDIO_WORKER_KEY=work-draft-test-key", "STUDIO_PUBLISH_ENABLED=true",
        "studio.automation.initial-delay=PT1H", "STUDIO_PUBLIC_ORIGIN=https://studio.example.test"
})
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
@EnabledIfEnvironmentVariable(named = "STUDIO_WORK_TEST_IMAGE", matches = ".+")
class WorkDraftPostgresTest {
    @LocalServerPort int port;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate db;
    @Autowired AutomationEngine engine;
    @MockitoBean InstagramClient instagram;
    @MockitoBean ContentWorkerClient worker;
    private final HttpClient client = HttpClient.newBuilder()
            .cookieHandler(new CookieManager()).connectTimeout(Duration.ofSeconds(5)).build();

    @Test
    void recentHistoryKeepsOlderDraftsAndScheduledPosts() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        signIn(account);
        request("GET", root + "/settings", null, 200);
        db.update("""
                INSERT INTO studio_runs(id,account_id,owner_id,format,mode,state,brand,evidence,history,created_at)
                SELECT gen_random_uuid(),account_id,owner_id,'IMAGE','SEMI',
                       CASE n WHEN 42 THEN 'WORK_DRAFT' WHEN 43 THEN 'QUEUE_PUBLISH' ELSE 'COMPLETE' END,
                       '{}','[]','[]',now()-n*interval '1 minute'
                FROM studio_automation CROSS JOIN generate_series(1,43) AS series(n) WHERE account_id=?
                """, account);
        var runs = json.readTree(request("GET", root + "/runs", null, 200).body());
        assertThat(runs.size()).isEqualTo(42);
        assertThat(runs.get(40).path("state").asText()).isEqualTo("WORK_DRAFT");
        assertThat(runs.get(41).path("state").asText()).isEqualTo("QUEUE_PUBLISH");
    }

    @Test
    void mcpSavesAnUnscheduledImageThatOnlyItsOwnerCanPreviewAndSchedule() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        signIn(account);
        when(instagram.media(eq(account), eq("test-token"), isNull())).thenReturn(json.createObjectNode().set("data", json.createArrayNode()));

        request("POST", "/internal/work-drafts/check", "{}", 404);
        String code = json.readTree(request("POST", root + "/work-code", null, 200).body()).path("code").asText();
        String caption = "일을 잘했더니 주문이 한꺼번에 들어온 날.\n오늘도 수고했어요! 🐥";
        String id = sendThroughMcp(code, caption, false);
        String draftPath = root + "/runs/" + id;
        var list = json.readTree(request("GET", root + "/runs", null, 200).body());
        assertThat(list.size()).isEqualTo(1);
        var draft = json.readTree(request("GET", draftPath, null, 200).body());
        assertThat(draft.path("state").asText()).isEqualTo("WORK_DRAFT");
        assertThat(draft.path("source").asText()).isEqualTo("WORK");
        assertThat(draft.path("publish_at").isNull()).isTrue();
        assertThat(AutomationEngine.caption(draft.path("plan"))).isEqualTo(caption);
        assertThat(draft.path("events").size()).isEqualTo(1);
        var preview = request("GET", draftPath + "/assets/page-1.jpg", null, 200);
        assertThat(preview.headers().firstValue("Content-Type")).contains("image/jpeg");
        assertThat(preview.body().length).isGreaterThan(10_000);
        browserPreview(draftPath, id, caption);

        int signedOut = HttpClient.newHttpClient().send(HttpRequest.newBuilder(
                URI.create(origin() + draftPath + "/assets/page-1.jpg")).GET().build(),
                HttpResponse.BodyHandlers.discarding()).statusCode();
        assertThat(signedOut).isEqualTo(401);
        engine.tick();
        request("POST", draftPath + "/actions/approve-publish", "{}", 400);
        String future = ContentStudio.now().plusDays(1).toString();
        request("POST", draftPath + "/actions/approve-publish",
                json.createObjectNode().put("publishAt", future).toString(), 204);
        engine.tick();
        assertThat(json.readTree(request("GET", draftPath, null, 200).body()).path("state").asText())
                .isEqualTo("QUEUE_PUBLISH");
        String approvalCode = json.readTree(request("POST", root + "/work-code?allowPublish=true", null, 200).body())
                .path("code").asText();
        String scheduledId = sendThroughMcp(approvalCode, caption, true);
        var scheduledDraft = json.readTree(request("GET", root + "/runs/" + scheduledId, null, 200).body());
        assertThat(scheduledDraft.path("state").asText()).isEqualTo("QUEUE_PUBLISH");
        assertThat(scheduledDraft.path("format").asText()).isEqualTo("CAROUSEL");
        assertThat(scheduledDraft.path("publish_at").asText()).isNotBlank();
        assertThat(scheduledDraft.path("events").get(0).path("state").asText()).isEqualTo("QUEUE_PUBLISH");
        engine.tick();
        verify(instagram, never()).createContainer(any(), anyMap(), any());
        verify(instagram, never()).publish(any(), any(), any());
    }

    @Test
    void savesAndPreviewsADirectUploadWhoseEncodedImageExceedsJacksonDefault() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        signIn(account);

        var bitmap = new ByteArrayOutputStream();
        assertThat(ImageIO.write(new BufferedImage(2600, 2600, BufferedImage.TYPE_INT_RGB), "BMP", bitmap)).isTrue();
        var jpeg = new ByteArrayOutputStream();
        assertThat(ImageIO.write(new BufferedImage(320, 320, BufferedImage.TYPE_INT_RGB), "JPEG", jpeg)).isTrue();
        var encoder = Base64.getEncoder();
        String encodedBitmap = encoder.encodeToString(bitmap.toByteArray());
        assertThat(encodedBitmap.length()).isGreaterThan(20_000_000).isLessThan(WorkDrafts.MAX_DIRECT_UPLOAD_BASE64_LENGTH);
        when(worker.normalizeDraftImage(encodedBitmap)).thenReturn(encoder.encodeToString(jpeg.toByteArray()));

        var body = json.createObjectNode().put("image", encodedBitmap).put("caption", "대용량 이미지 초안");
        var draft = request("POST", root + "/work-drafts", body.toString(), 201);
        String draftPath = root + "/runs/" + json.readTree(draft.body()).path("draftId").asText();
        assertThat(json.readTree(request("GET", draftPath, null, 200).body()).path("state").asText()).isEqualTo("WORK_DRAFT");
        var preview = request("GET", draftPath + "/assets/page-1.jpg", null, 200);
        assertThat(preview.headers().firstValue("Content-Type")).contains("image/jpeg");
        assertThat(preview.body()).containsExactly(jpeg.toByteArray());
    }

    @Test
    void carouselUsesOrderedSignedDownloadsWithoutCloudStorage() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        signIn(account);
        byte[] first = jpeg(320);
        byte[] second = jpeg(400);
        var body = json.createObjectNode().put("caption", "삐야기 두 장");
        body.putArray("images").add("first input").add("second input");
        var encoder = Base64.getEncoder();
        when(worker.normalizeDraftImage("first input")).thenReturn(encoder.encodeToString(first));
        when(worker.normalizeDraftImage("second input")).thenReturn(encoder.encodeToString(second));

        var saved = request("POST", root + "/work-drafts", body.toString(), 201);
        UUID id = UUID.fromString(json.readTree(saved.body()).path("draftId").asText());
        String path = root + "/runs/" + id;
        assertThat(request("GET", path + "/assets/page-1.jpg", null, 200).body()).containsExactly(first);
        assertThat(request("GET", path + "/assets/page-2.jpg", null, 200).body()).containsExactly(second);
        var links = json.readTree(request("POST", path + "/download-links", null, 200).body());
        assertThat(links).hasSize(2);
        assertThat(publicDownload(links.get(0).path("url").asText(), 200)).containsExactly(first);
        String secondLink = links.get(1).path("url").asText();
        assertThat(publicDownload(secondLink, 200)).containsExactly(second);
        publicDownload(secondLink.replace("page-2.jpg", "page-1.jpg"), 404);
        publicDownload(secondLink.replaceFirst("expires=[0-9]+", "expires=1"), 404);
        publicDownload(secondLink.split("\\?")[0], 404);
        assertThat(HttpClient.newHttpClient().send(HttpRequest.newBuilder(URI.create(origin() + path + "/download-links"))
                .header("X-Studio-Request", "1").POST(HttpRequest.BodyPublishers.noBody()).build(),
                HttpResponse.BodyHandlers.discarding()).statusCode()).isEqualTo(401);
        verify(instagram, never()).createContainer(any(), anyMap(), any());

        request("POST", path + "/actions/approve-publish", json.createObjectNode()
                .put("publishAt", ContentStudio.now().plusDays(1).toString()).toString(), 204);
        db.update("UPDATE studio_runs SET next_at=now(),publish_at=now() WHERE id=?", id);
        when(instagram.createContainer(eq(account), anyMap(), eq("test-token"))).thenAnswer(call -> {
            java.util.Map<String,String> parameters = call.getArgument(1);
            if (parameters.containsKey("children")) return "parent";
            return parameters.get("image_url").contains("page-1.jpg") ? "first" : "second";
        });
        engine.tick();
        var ordered = inOrder(instagram);
        ordered.verify(instagram).createContainer(eq(account), argThat(params ->
                "true".equals(params.get("is_carousel_item")) && params.get("image_url").contains("page-1.jpg")), eq("test-token"));
        ordered.verify(instagram).createContainer(eq(account), argThat(params ->
                "true".equals(params.get("is_carousel_item")) && params.get("image_url").contains("page-2.jpg")), eq("test-token"));
        ordered.verify(instagram).createContainer(eq(account), argThat(params ->
                "CAROUSEL".equals(params.get("media_type")) && "first,second".equals(params.get("children"))), eq("test-token"));
        verify(worker, never()).delivery(any(), anyString());
        verify(instagram, never()).publish(any(), any(), any());
        assertThat(json.readTree(request("GET", path, null, 200).body()).path("state").asText()).isEqualTo("WAIT_CONTAINER");
    }

    @Test
    void explicitlyPublishingNowQueuesTheDraftOnceWithoutAScheduledTime() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        signIn(account);
        when(worker.normalizeDraftImage("selected")).thenReturn(Base64.getEncoder().encodeToString(jpeg(320)));
        var body = json.createObjectNode().put("caption", "즉시 게시 테스트").put("image", "selected");
        var saved = request("POST", root + "/work-drafts", body.toString(), 201);
        UUID id = UUID.fromString(json.readTree(saved.body()).path("draftId").asText());
        String path = root + "/runs/" + id;

        request("POST", root + "/running?enabled=false", null, 204);
        var paused = request("POST", path + "/actions/publish-now", "{}", 409);
        assertThat(json.readTree(paused.body()).path("error").asText()).isEqualTo("publishing_paused");
        request("POST", root + "/running?enabled=true", null, 204);

        OffsetDateTime before = ContentStudio.now().minusSeconds(1);
        request("POST", path + "/actions/publish-now", "{}", 204);
        request("POST", path + "/actions/publish-now", "{}", 400);
        var queued = json.readTree(request("GET", path, null, 200).body());
        assertThat(queued.path("state").asText()).isEqualTo("QUEUE_PUBLISH");
        assertThat(queued.path("error_code").isNull()).isTrue();
        assertThat(OffsetDateTime.parse(queued.path("publish_at").asText()))
                .isBetween(before, ContentStudio.now());
        assertThat(queued.path("events").get(0).path("detail").asText()).isEqualTo("publish_now_requested");
        assertThat(queued.path("events").size()).isEqualTo(2);
        assertThat(db.queryForObject("SELECT next_at<=now() FROM studio_runs WHERE id=?", Boolean.class, id)).isTrue();
        verify(instagram, never()).publish(any(), any(), any());
        request("POST", path + "/actions/cancel", "{}", 204);
    }

    private byte[] jpeg(int width) throws IOException {
        var output = new ByteArrayOutputStream();
        assertThat(ImageIO.write(new BufferedImage(width, 320, BufferedImage.TYPE_INT_RGB), "JPEG", output)).isTrue();
        return output.toByteArray();
    }

    private byte[] publicDownload(String link, int expected) throws IOException, InterruptedException {
        assertThat(link).startsWith("https://studio.example.test");
        var response = HttpClient.newHttpClient().send(HttpRequest.newBuilder(URI.create(
                link.replace("https://studio.example.test", origin()))).GET().build(), HttpResponse.BodyHandlers.ofByteArray());
        assertThat(response.statusCode()).isEqualTo(expected);
        assertThat(response.headers().firstValue("Cache-Control")).contains("no-store");
        return response.body();
    }

    @Test
    void mcpReadsScopedMediaAndRealStoredSnapshots() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        String internal = "/internal/work-drafts/media-list";
        signIn(account);
        when(instagram.media(account, "test-token", null)).thenReturn(json.readTree("""
                {"data":[{"id":"9001","media_type":"VIDEO","caption":"삐야기",
                          "thumbnail_url":"https://cdn.example.com/reel.jpg","permalink":"https://www.instagram.com/reel/example/"},
                         {"id":"9002","media_product_type":"FEED","media_type":"IMAGE"}],
                 "paging":{"next":"https://graph.instagram.com/media?access_token=private","cursors":{"after":"next-page"}}}
                """));
        when(instagram.media(account, "test-token", "next-page")).thenReturn(json.readTree("""
                {"data":[{"id":"9004","media_product_type":"REELS","media_type":"VIDEO"}]}
                """));
        for (String id : new String[]{"9001", "9002", "9003"}) {
            var media = json.createObjectNode();
            if ("9002".equals(id)) {
                media.put("owner", account).put("permalink", "https://www.instagram.com/p/example/");
            } else {
                media.put("permalink", "https://www.instagram.com/reel/example/")
                        .putObject("owner").put("id", "9003".equals(id) ? "42" : account);
            }
            when(instagram.mediaDetail(id, "test-token")).thenReturn(media);
        }
        when(instagram.insight(anyString(), anyString(), eq("test-token"))).thenReturn(json.readTree("""
                {"data":[{"name":"views","values":[{"value":50}]},{"name":"shares","values":[{"value":0}]}]}
                """));
        request("GET", root + "/settings", null, 200);
        UUID run = UUID.randomUUID();
        db.update("""
                INSERT INTO studio_runs(id,account_id,owner_id,format,mode,state,brand,evidence,history,media_id,published_at)
                SELECT ?,account_id,owner_id,'REEL','SEMI','COMPLETE','{}','[]','[]','9001',now()-interval '2 days'
                FROM studio_automation WHERE account_id=?
                """, run, account);
        db.update("""
                INSERT INTO studio_snapshots(run_id,age_hours,metrics,evaluation)
                VALUES (?,24,'{"views":{"value":17,"status":"available"}}','{}')
                """, run);
        String readPath = root + "/work-read-code";
        String previous = json.readTree(request("POST", readPath, null, 200).body()).path("code").asText();
        String code = json.readTree(request("POST", readPath, null, 200).body()).path("code").asText();
        request("POST", internal, json.createObjectNode().put("code", code).toString(), 404);
        assertThat(mcp("--insights", code + "\n" + previous + "\n")).contains("MCP insights and snapshots passed");

        String reportPath = root + "/media/9001/performance";
        var payload = json.readTree(request("GET", reportPath, null, 200).body());
        assertThat(payload.path("snapshots").get(0).path("metrics").path("views").path("value").asInt()).isEqualTo(17);
        request("GET", root + "/media/9003/performance", null, 404);
        assertThat(HttpClient.newHttpClient().send(HttpRequest.newBuilder(URI.create(origin() + reportPath)).GET().build(),
                HttpResponse.BodyHandlers.discarding()).statusCode()).isEqualTo(401);
        assertThat(internalList(code).statusCode()).isEqualTo(200);
        assertThat(internalList(code).body()).doesNotContain("access_token", "test-token", code);
        db.update("UPDATE studio_work_read_codes SET expires_at=now() WHERE account_id=?", account);
        assertThat(internalList(code).statusCode()).isEqualTo(403);
        String revoked = json.readTree(request("POST", readPath, null, 200).body()).path("code").asText();
        request("DELETE", readPath, null, 204);
        assertThat(internalList(revoked).statusCode()).isEqualTo(403);
        verify(instagram, never()).insight(eq("9003"), anyString(), anyString());
        verify(instagram, never()).publish(any(), any(), any());
    }

    private HttpResponse<String> internalList(String code) throws Exception {
        return client.send(HttpRequest.newBuilder(URI.create(origin() + "/internal/work-drafts/media-list"))
                .timeout(Duration.ofSeconds(15)).header("X-Studio-Worker", "work-draft-test-key")
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json.createObjectNode().put("code", code).toString())).build(),
                HttpResponse.BodyHandlers.ofString());
    }

    private void signIn(String account) throws Exception {
        when(instagram.authorize(anyString(), eq(true))).thenAnswer(call ->
                URI.create("https://www.instagram.com/oauth/authorize?state=" + call.getArgument(0)));
        when(instagram.exchange("work-draft-test")).thenReturn(new InstagramClient.Token("test-token", 3600));
        when(instagram.profile("test-token")).thenReturn(json.createObjectNode()
                .put("user_id", account).put("username", "yagi_bbi"));
        String state = URI.create(json.readTree(request("POST", "/api/oauth/instagram/start", null, 200).body())
                .path("url").asText()).getQuery().replaceFirst("state=", "");
        var callback = request("GET", "/api/oauth/instagram/callback?code=work-draft-test&state=" + state, null, 303);
        assertThat(callback.headers().firstValue("Location").orElse("")).contains("connected");
    }

    private void browserPreview(String draftPath, String id, String caption) throws Exception {
        String script = System.getenv("STUDIO_WORK_BROWSER_TEST");
        if (script == null) return;
        var processBuilder = new ProcessBuilder("node", script);
        processBuilder.environment().put("STUDIO_TEST_ORIGIN", origin());
        processBuilder.environment().put("STUDIO_TEST_DRAFT", draftPath);
        processBuilder.environment().put("STUDIO_TEST_ID", id);
        processBuilder.environment().put("STUDIO_TEST_CAPTION", caption);
        var cookies = (CookieManager) client.cookieHandler().orElseThrow();
        processBuilder.environment().put("STUDIO_TEST_COOKIE", cookies.getCookieStore().getCookies()
                .stream().findFirst().map(cookie -> cookie.getName() + "=" + cookie.getValue()).orElseThrow());
        Process process = processBuilder.redirectErrorStream(true).start();
        assertThat(process.waitFor(45, TimeUnit.SECONDS)).isTrue();
        String result = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertThat(process.exitValue()).as(result).isZero();
        System.out.println(result);
    }

    private String sendThroughMcp(String code, String caption, boolean approve) throws Exception {
        return mcp(approve ? "--approve-carousel" : "--upload-only", code + "\n" + caption)
                .lines().filter(line -> line.matches("[0-9a-f-]{36}")).findFirst().orElseThrow();
    }

    private String mcp(String mode, String input) throws Exception {
        var builder = new ProcessBuilder("python3", "work_mcp_smoke.py", mode)
                .directory(Path.of("..", "ai").toFile()).redirectErrorStream(true);
        builder.environment().put("STUDIO_BACKEND_URL", origin());
        builder.environment().put("STUDIO_WORKER_KEY", "work-draft-test-key");
        Process process = builder.start();
        try (var data = process.getOutputStream()) {
            data.write(input.getBytes(StandardCharsets.UTF_8));
        }
        assertThat(process.waitFor(35, TimeUnit.SECONDS)).isTrue();
        String result = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertThat(process.exitValue()).as(result).isZero();
        return result;
    }

    private String origin() { return "http://127.0.0.1:" + port; }

    private HttpResponse<byte[]> request(String method, String path, String payload, int expected)
            throws IOException, InterruptedException {
        var response = client.send(HttpRequest.newBuilder(URI.create(origin() + path))
                .timeout(Duration.ofSeconds(15)).header("X-Studio-Request", "1")
                .header("Content-Type", "application/json").method(method, payload == null ?
                        HttpRequest.BodyPublishers.noBody() : HttpRequest.BodyPublishers.ofString(payload)).build(),
                HttpResponse.BodyHandlers.ofByteArray());
        assertThat(response.statusCode()).as("%s %s %s", method, path, response.statusCode() >= 400
                ? new String(response.body(), StandardCharsets.UTF_8) : "").isEqualTo(expected);
        return response;
    }
}
