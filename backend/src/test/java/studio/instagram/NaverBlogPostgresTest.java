package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
class NaverBlogPostgresTest {
    @Autowired NaverBlog naver;
    @Autowired JdbcTemplate db;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @Test
    void approvalClaimsOnlyThePairedWorkspaceAndRecordsTheConfirmedReservation() {
        UUID owner = owner();
        UUID other = owner();
        var connection = naver.pair(owner, "test_blog");
        var otherConnection = naver.pair(other, "another_blog");
        UUID draft = naver.draft(owner, new NaverBlog.Draft("테스트 예약", "준비한 원고", null, null));
        OffsetDateTime at = OffsetDateTime.now(ZoneOffset.ofHours(9)).plusDays(1)
                .withMinute(20).withSecond(0).withNano(0);
        assertThat(naver.claim(connection.key())).isNull();
        assertThat(naver.list(other)).isEmpty();
        assertThatThrownBy(() -> naver.approve(other, draft, at)).hasMessage("naver_state_conflict");
        assertThatThrownBy(() -> naver.approve(owner, draft, at.withMinute(23))).hasMessage("invalid_naver_schedule");
        naver.approve(owner, draft, at);
        assertThat(naver.claim(otherConnection.key())).isNull();
        var job = naver.claim(connection.key());
        assertThat(job.id()).isEqualTo(draft);
        assertThat(job.body()).isEqualTo("준비한 원고");
        assertThat(job.publishAt().toInstant()).isEqualTo(at.toInstant());
        assertThat(naver.claim(connection.key())).isNull();
        assertThatThrownBy(() -> naver.result(connection.key(), draft, "reserved")).hasMessage("naver_state_conflict");
        assertThatThrownBy(() -> naver.begin(otherConnection.key(), draft)).hasMessage("naver_state_conflict");
        naver.begin(connection.key(), draft);
        assertThatThrownBy(() -> naver.begin(connection.key(), draft)).hasMessage("naver_state_conflict");
        naver.result(connection.key(), draft, "reserved");
        assertThat(naver.list(owner).getFirst().state()).isEqualTo("RESERVED");

        var updated = naver.pair(owner, "test_blog");
        assertThatThrownBy(() -> naver.claim(connection.key())).hasMessage("naver_pairing_invalid");
        assertThat(naver.claim(updated.key())).isNull();
    }

    @Test
    void anInterruptedJobIsNeverAutomaticallySubmittedAgain() {
        UUID owner = owner();
        String key = naver.pair(owner, "interrupted_blog").key();
        UUID draft = naver.draft(owner, new NaverBlog.Draft("중단 테스트", "원고", null, null));
        naver.approve(owner, draft, OffsetDateTime.now().plusDays(1).withMinute(30).withSecond(0).withNano(0));
        assertThat(naver.claim(key).id()).isEqualTo(draft);
        naver.begin(key, draft);
        db.update("UPDATE sns_naver_posts SET lease_until=now() WHERE id=?", draft);
        naver.expireJobs();
        assertThat(naver.list(owner).getFirst().state()).isEqualTo("CHECK_REQUIRED");
        assertThat(naver.claim(key)).isNull();
        assertThatThrownBy(() -> naver.result(key, draft, "reserved")).hasMessage("naver_state_conflict");
    }

    @Test
    void endpointsRequireAnOwnerOrPairedRunner() throws Exception {
        UUID owner = owner();
        var pair = naver.pair(owner, "mvc_blog");
        UUID id = naver.draft(owner, new NaverBlog.Draft("확인할 원고", "제목과 본문", null, null));
        String postPath = "/api/naver/posts/" + id;
        mvc.perform(get(postPath)).andExpect(status().isUnauthorized());
        mvc.perform(get(postPath).sessionAttr("studio.user", owner()))
                .andExpect(status().isNotFound());
        mvc.perform(get(postPath).sessionAttr("studio.user", owner))
                .andExpect(status().isOk()).andExpect(jsonPath("$.body").value("제목과 본문"));
        mvc.perform(post("/api/naver/runner/claim")).andExpect(status().isForbidden());

        var date = OffsetDateTime.now().plusDays(1).withMinute(40).withSecond(0).withNano(0);
        mvc.perform(post(postPath + "/approve").sessionAttr("studio.user", owner)
                .header("X-Studio-Request", "1").contentType("application/json")
                .content(json.createObjectNode().put("publishAt", date.toString()).toString()))
                .andExpect(status().isNoContent());
        mvc.perform(post("/api/naver/runner/claim").header("X-Naver-Runner", pair.key()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.id").value(id.toString()))
                .andExpect(jsonPath("$.blogId").value("mvc_blog"));
        mvc.perform(post("/api/naver/runner/" + id + "/begin").header("X-Naver-Runner", pair.key()))
                .andExpect(status().isNoContent());
        mvc.perform(post("/api/naver/runner/" + id + "/result").header("X-Naver-Runner", pair.key())
                .contentType("application/json").content("{\"outcome\":\"reserved\"}"))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/naver/posts").sessionAttr("studio.user", owner))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].state").value("RESERVED"));
    }

    private UUID owner() {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO studio_users(id,login_instagram_id) VALUES (?,?)", id, "test-" + id);
        return id;
    }
}
