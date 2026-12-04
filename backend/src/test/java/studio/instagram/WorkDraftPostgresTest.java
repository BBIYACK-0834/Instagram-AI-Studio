package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "STUDIO_WORKER_KEY=work-draft-test-key", "STUDIO_PUBLISH_ENABLED=true",
        "studio.automation.initial-delay=PT1H"
})
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
@EnabledIfEnvironmentVariable(named = "STUDIO_WORK_TEST_IMAGE", matches = ".+")
class WorkDraftPostgresTest {
    @LocalServerPort int port;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate db;
    @Autowired AutomationEngine engine;
    @MockitoBean InstagramClient instagram;
    private final HttpClient client = HttpClient.newBuilder()
            .cookieHandler(new CookieManager()).connectTimeout(Duration.ofSeconds(5)).build();

    @Test
    void mcpSavesAnUnscheduledImageThatOnlyItsOwnerCanPreviewAndSchedule() throws Exception {
        String account = Long.toString(System.currentTimeMillis());
        String root = "/api/accounts/" + account + "/studio";
        when(instagram.authorize(anyString(), eq(true))).thenAnswer(call ->
                URI.create("https://www.instagram.com/oauth/authorize?state=" + call.getArgument(0)));
        when(instagram.media(eq(account), eq("test-token"), isNull())).thenReturn(json.createObjectNode().set("data", json.createArrayNode()));
        when(instagram.exchange("work-draft-test")).thenReturn(new InstagramClient.Token("test-token", 3600));
        when(instagram.profile("test-token")).thenReturn(json.createObjectNode()
                .put("user_id", account).put("username", "yagi_bbi"));
        String state = URI.create(json.readTree(request("POST", "/api/oauth/instagram/start", null, 200).body())
                .path("url").asText()).getQuery().replaceFirst("state=", "");
        var callback = request("GET", "/api/oauth/instagram/callback?code=work-draft-test&state=" + state, null, 303);
        assertThat(callback.headers().firstValue("Location").orElse("")).contains("connected");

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
        assertThat(scheduledDraft.path("publish_at").asText()).isNotBlank();
        assertThat(scheduledDraft.path("events").get(0).path("state").asText()).isEqualTo("QUEUE_PUBLISH");
        engine.tick();
        verify(instagram, never()).createContainer(any(), anyMap(), any());
        verify(instagram, never()).publish(any(), any(), any());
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
        var builder = new ProcessBuilder("python3", "work_mcp_smoke.py", approve ? "--approve" : "--upload-only")
                .directory(Path.of("..", "ai").toFile()).redirectErrorStream(true);
        builder.environment().put("STUDIO_BACKEND_URL", origin());
        builder.environment().put("STUDIO_WORKER_KEY", "work-draft-test-key");
        Process process = builder.start();
        try (var data = process.getOutputStream()) {
            data.write((code + "\n" + caption).getBytes(StandardCharsets.UTF_8));
        }
        assertThat(process.waitFor(35, TimeUnit.SECONDS)).isTrue();
        String result = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertThat(process.exitValue()).as(result).isZero();
        return result.lines().filter(line -> line.matches("[0-9a-f-]{36}")).findFirst().orElseThrow();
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
