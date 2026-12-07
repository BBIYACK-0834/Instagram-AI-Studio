package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.UUID;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = {"STUDIO_PUBLISH_ENABLED=true", "studio.automation.initial-delay=PT1H",
        "STUDIO_PUBLIC_ORIGIN=https://studio.example.test"})
@AutoConfigureMockMvc
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
class WorkSitePostgresTest {
    private static final String ROOT = "/api/work-site";
    private static final String HEADER = "X-Studio-Work-Proof";
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate db;
    @Autowired ObjectMapper json;
    @MockitoBean WorkSiteIdentity identity;
    @MockitoBean ContentWorkerClient worker;

    @Test
    void persistentPairingAndCarouselStillRequireOwnerApprovalBeforeQueuing() throws Exception {
        UUID owner = UUID.randomUUID();
        String account = "81102344915";
        String subject = "site-account-" + owner;
        db.update("INSERT INTO studio_users(id,login_instagram_id) VALUES (?,?)", owner, account);
        db.update("""
                INSERT INTO instagram_accounts(instagram_id,owner_id,username,token_ciphertext,token_issued_at,token_expires_at)
                VALUES (?,?,'test_account','unused',now(),now()+interval '1 day')
                """, account, owner);
        var claims = json.createObjectNode().put("sub", subject).put("exp", Instant.now().plusSeconds(300).getEpochSecond());
        when(identity.issuer()).thenReturn("https://work.example.test");
        when(identity.verify("connect", "connect")).thenReturn(claims);
        when(identity.verify("connection", "connection")).thenReturn(claims);
        when(identity.verify("save", "save")).thenReturn(claims);
        when(identity.verify("draft", "draft")).thenReturn(claims);
        var session = new MockHttpSession();
        session.setAttribute("studio.user", owner);

        mvc.perform(get(ROOT + "/connection").header(HEADER, "connection")).andExpect(status().isForbidden());
        var connectPage = mvc.perform(get(ROOT + "/connect").param("proof", "connect").session(session))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        mvc.perform(post(ROOT + "/connect").session(session).contentType(MediaType.APPLICATION_FORM_URLENCODED)
                .param("nonce", nonce(connectPage)).param("action", "allow").param("account", account))
                .andExpect(status().isOk()).andExpect(content().string(org.hamcrest.Matchers.containsString("연결 완료")));
        mvc.perform(get(ROOT + "/connection").header(HEADER, "connection"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.username").value("test_account"));

        when(worker.importWorkAttachments(any())).thenReturn(json.createArrayNode().add("/9j/2Q==").add("/9j/2Q=="));
        var saved = mvc.perform(post(ROOT + "/drafts").header(HEADER, "save").contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"caption":"삐야기 두 장 <확인>","urls":["https://a.oaiusercontent.com/1","https://a.oaiusercontent.com/2"]}
                        """)).andExpect(status().isOk()).andExpect(jsonPath("$.state").value("WORK_DRAFT"))
                .andExpect(jsonPath("$.imageCount").value(2)).andReturn();
        String id = json.readTree(saved.getResponse().getContentAsByteArray()).path("draftId").asText();
        OffsetDateTime scheduled = ContentStudio.now().plusDays(1);
        when(identity.verify("review", "publish")).thenReturn(claims.deepCopy().put("draft", id).put("when", scheduled.toString()));
        String reviewPage = mvc.perform(get(ROOT + "/publish/review").param("proof", "review").session(session))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        assertThat(reviewPage).contains("page-1.jpg", "page-2.jpg", "삐야기 두 장 &lt;확인&gt;", "KST");
        mvc.perform(get(ROOT + "/drafts/" + id).header(HEADER, "draft").param("downloads", "true"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.state").value("WORK_DRAFT"))
                .andExpect(jsonPath("$.downloads[1].file").value("page-2.jpg"));

        mvc.perform(post(ROOT + "/publish/review").session(session).contentType(MediaType.APPLICATION_FORM_URLENCODED)
                .param("nonce", "invalid")).andExpect(status().isForbidden());
        mvc.perform(post(ROOT + "/publish/review").session(session).contentType(MediaType.APPLICATION_FORM_URLENCODED)
                .param("nonce", nonce(reviewPage))).andExpect(status().isSeeOther());
        mvc.perform(post(ROOT + "/publish/review").session(session).contentType(MediaType.APPLICATION_FORM_URLENCODED)
                .param("nonce", nonce(reviewPage))).andExpect(status().isForbidden());
        mvc.perform(get(ROOT + "/drafts/" + id).header(HEADER, "draft"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.state").value("QUEUE_PUBLISH"))
                .andExpect(jsonPath("$.publish_at").exists()).andExpect(jsonPath("$.published_at").doesNotExist());

        String revokePage = mvc.perform(get(ROOT + "/connect").param("proof", "connect").session(session))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        mvc.perform(post(ROOT + "/connect").session(session).contentType(MediaType.APPLICATION_FORM_URLENCODED)
                .param("nonce", nonce(revokePage)).param("action", "revoke").param("account", account))
                .andExpect(status().isOk());
        mvc.perform(get(ROOT + "/connection").header(HEADER, "connection")).andExpect(status().isForbidden());
    }

    private static String nonce(String page) {
        var match = Pattern.compile("name=\"nonce\" value=\"([a-f0-9-]+)\"").matcher(page);
        assertThat(match.find()).isTrue();
        return match.group(1);
    }
}
