package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest(properties = {"STUDIO_PUBLISH_ENABLED=true", "studio.legacy-ai.enabled=true", "studio.automation.initial-delay=PT1H"})
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
@Transactional
class AutomationPostgresTest {
    @Autowired Accounts accounts;
    @Autowired ContentStudio studio;
    @Autowired AutomationEngine engine;
    @Autowired JdbcTemplate db;
    @Autowired ObjectMapper json;
    @MockitoBean InstagramClient instagram;
    @MockitoBean ContentWorkerClient worker;

    @Test
    void semiAutoRunsThroughApprovalPublishingAndAllSnapshots() throws Exception {
        UUID owner = account("4001");
        setup(owner, "4001", "SEMI");
        mockWorker();
        UUID id = studio.create(owner, "4001");
        assertThatThrownBy(() -> studio.create(owner, "4001")).hasMessage("run_already_active");
        tick(id, "PLAN", "RENDER");
        tick(id, "RENDER", "REVIEW");
        tick(id, "REVIEW", "APPROVE_PUBLISH");
        verify(instagram, never()).publish(any(), any(), any());

        studio.action(owner, "4001", id, "approve-publish", json.createObjectNode());
        when(worker.delivery(id, "page-1.jpg")).thenReturn("https://storage.example/signed");
        when(instagram.createContainer(eq("4001"), argThat(values -> values.containsKey("image_url")), any()))
                .thenReturn("9001");
        when(instagram.containerStatus("9001", "long")).thenReturn("FINISHED");
        when(instagram.publish("4001", "9001", "long")).thenReturn("9002");
        when(instagram.verifyPublishedMedia("9002", "long")).thenReturn(json.readTree("""
                {"id":"9002","owner":{"id":"4001"},"timestamp":"%s","permalink":"https://www.instagram.com/p/test/"}
                """.formatted(ContentStudio.now().toString())));
        studio.running(owner, "4001", false);
        engine.tick();
        assertThat(state(id)).isEqualTo("QUEUE_PUBLISH");
        assertThatThrownBy(() -> studio.action(owner, "4001", id, "approve-publish", json.createObjectNode()))
                .hasMessage("invalid_run_state");
        studio.running(owner, "4001", true);
        tick(id, "QUEUE_PUBLISH", "WAIT_CONTAINER");
        tick(id, "WAIT_CONTAINER", "CONFIRM_PUBLISHED");
        assertThatThrownBy(() -> studio.publishedLink(owner, "4001", id)).hasMessage("publication_not_confirmed");
        verify(instagram, never()).mediaDetail("9002", "long");
        tick(id, "CONFIRM_PUBLISHED", "PUBLISHED");
        verify(instagram, times(1)).publish("4001", "9001", "long");

        when(instagram.mediaDetail("9002", "long")).thenReturn(json.readTree("""
                {"id":"9002","owner":{"id":"4001"},"media_product_type":"FEED","permalink":"https://www.instagram.com/p/test/"}
                """));
        assertThat(studio.publishedLink(owner, "4001", id)).isEqualTo("https://www.instagram.com/p/test/");
        when(instagram.insight(eq("9002"), anyString(), eq("long")))
                .thenReturn(json.readTree("{\"data\":[{\"name\":\"reach\",\"values\":[{\"value\":12}]}]}"));
        for (int age : new int[]{1, 24, 72, 168}) {
            db.update("UPDATE studio_runs SET published_at=? WHERE id=?", ContentStudio.now().minusHours(age), id);
            tick(id, "PUBLISHED", age == 168 ? "COMPLETE" : "PUBLISHED");
        }
        var detail = studio.run(owner, "4001", id);
        assertThat((java.util.List<?>) detail.get("snapshots")).hasSize(4);
        assertThat(((com.fasterxml.jackson.databind.JsonNode) detail.get("feedback")).path("summary").asText())
                .isEqualTo("표본 부족");
        assertThat(studio.publishedLink(owner, "4001", id)).isEqualTo("https://www.instagram.com/p/test/");
    }

    @Test
    void lostPublishResponseEntersReconciliationWithoutSendingAgain() throws Exception {
        UUID owner = account("4002");
        setup(owner, "4002", "AUTO");
        mockWorker();
        UUID id = studio.create(owner, "4002");
        tick(id, "PLAN", "RENDER");
        tick(id, "RENDER", "REVIEW");
        tick(id, "REVIEW", "QUEUE_PUBLISH");
        when(worker.delivery(id, "page-1.jpg")).thenReturn("https://storage.example/signed");
        when(instagram.createContainer(eq("4002"), anyMap(), eq("long"))).thenReturn("8001");
        when(instagram.containerStatus("8001", "long")).thenReturn("FINISHED");
        when(instagram.publish("4002", "8001", "long"))
                .thenThrow(new StudioError(org.springframework.http.HttpStatus.BAD_GATEWAY, "instagram_unreachable"));
        tick(id, "QUEUE_PUBLISH", "WAIT_CONTAINER");
        tick(id, "WAIT_CONTAINER", "PUBLISH_UNCERTAIN");
        engine.tick();
        assertThat(state(id)).isEqualTo("PUBLISH_UNCERTAIN");
        verify(instagram, times(1)).publish("4002", "8001", "long");
        assertThatThrownBy(() -> studio.action(owner, "4002", id, "retry", json.createObjectNode()))
                .hasMessage("invalid_run_state");
    }

    @Test
    void unsupportedClaimsRequireReviewInAutomaticMode() throws Exception {
        UUID owner = account("4004");
        setup(owner, "4004", "AUTO");
        mockWorker();
        ObjectNode plan = (ObjectNode) worker.work("plan", json.createObjectNode()).deepCopy();
        plan.putArray("sources").add("https://example.com/unchecked");
        plan.putArray("claims").add("확인하지 않은 수치");
        when(worker.work(eq("plan"), any())).thenReturn(plan);
        UUID id = studio.create(owner, "4004");
        tick(id, "PLAN", "RENDER");
        tick(id, "RENDER", "REVIEW");
        tick(id, "REVIEW", "REVIEW_REQUIRED");
        assertThatThrownBy(() -> studio.action(owner, "4004", id, "approve-publish", json.createObjectNode()))
                .hasMessage("review_acknowledgement_required");
        verify(instagram, never()).publish(any(), any(), any());
    }

    @Test
    void zeroBudgetPreventsPaidCallsAndDisconnectPreservesHistory() throws Exception {
        UUID owner = account("4003");
        UUID id = studio.create(owner, "4003");
        tick(id, "PLAN", "FAILED");
        assertThat(studio.run(owner, "4003", id).get("error_code")).isEqualTo("budget_exceeded");
        verify(worker, never()).work(anyString(), any());
        accounts.disconnect(owner, "4003");
        assertThat(db.queryForObject("SELECT count(*) FROM studio_runs WHERE id=?", Integer.class, id)).isOne();
        assertThatThrownBy(() -> studio.run(owner, "4003", id)).hasMessage("account_not_found");
    }

    private UUID account(String id) throws Exception {
        when(instagram.exchange(id)).thenReturn(new InstagramClient.Token("long", 5184000));
        when(instagram.profile("long")).thenReturn(json.readTree("{\"user_id\":\"" + id + "\",\"username\":\"creator\"}"));
        when(instagram.media(eq(id), eq("long"), isNull())).thenReturn(json.readTree("{\"data\":[]}"));
        when(instagram.audience(eq(id), eq("long"))).thenReturn(json.readTree("{\"data\":[]}"));
        when(worker.trends()).thenReturn(json.readTree("{\"items\":[]}"));
        return accounts.connect(id, null, null);
    }

    private void setup(UUID owner, String account, String mode) {
        ObjectNode settings = (ObjectNode) studio.settings(owner, account);
        settings.put("mode", mode).put("format", "IMAGE").put("dailyBudgetCents", 500).put("monthlyBudgetCents", 1500);
        studio.settings(owner, account, settings);
    }

    private void mockWorker() throws Exception {
        when(worker.work(eq("plan"), any())).thenReturn(json.readTree("""
                {"title":"콘텐츠","topic":"주제","hook":"훅","caption":"설명","cta":"댓글에 의견을 남겨주세요",
                 "hashtags":["테스트"],"claims":[],"sources":[],"scenes":[{"visual":"닭","script":"안녕","seconds":3}]}
                """));
        when(worker.work(eq("render"), any())).thenReturn(json.readTree("{\"files\":[\"page-1.jpg\"],\"generatedImages\":1}"));
        when(worker.work(eq("review"), any())).thenReturn(json.readTree("""
                {"passed":true,"claimsSupported":true,"issues":[],"revisePages":[]}
                """));
        when(worker.work(eq("feedback"), any())).thenReturn(json.readTree("""
                {"summary":"표본 부족","keep":[],"experiments":[],"caveats":["표본이 3개 미만입니다"]}
                """));
    }

    private String state(UUID id) {
        return db.queryForObject("SELECT state FROM studio_runs WHERE id=?", String.class, id);
    }

    private void tick(UUID id, String before, String after) {
        assertThat(state(id)).isEqualTo(before);
        db.update("UPDATE studio_runs SET next_at=now() WHERE id=?", id);
        engine.tick();
        assertThat(state(id)).isEqualTo(after);
    }
}
