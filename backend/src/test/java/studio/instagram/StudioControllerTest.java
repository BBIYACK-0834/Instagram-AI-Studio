package studio.instagram;

import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import java.net.URI;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class StudioControllerTest {
    private final InstagramClient instagram = mock(InstagramClient.class);
    private final Accounts accounts = mock(Accounts.class);
    private final InstagramData data = mock(InstagramData.class);
    private final MockMvc mvc = MockMvcBuilders.standaloneSetup(new StudioController(instagram, accounts, data, mock(UnifiedInstagram.class))).build();

    @BeforeEach
    void configureLogin() {
        when(instagram.authorize(anyString(), anyBoolean())).thenAnswer(call ->
                URI.create("https://www.instagram.com/oauth/authorize?state=" + call.getArgument(0)));
    }

    @Test
    void setupStatusExposesOnlyPublicCallbackAndReadiness() throws Exception {
        when(instagram.publicCallbackUrl()).thenReturn("https://studio.example/api/oauth/instagram/callback");
        when(instagram.configured()).thenReturn(false);
        mvc.perform(get("/api/session"))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.signedIn").value(false))
                .andExpect(jsonPath("$.instagramConfigured").value(false))
                .andExpect(jsonPath("$.instagramCallbackUrl").value("https://studio.example/api/oauth/instagram/callback"))
                .andExpect(jsonPath("$.appId").doesNotExist())
                .andExpect(jsonPath("$.appSecret").doesNotExist());
    }

    @Test
    void oauthRejectsWrongStateAndConsumesValidStateOnlyOnce() throws Exception {
        var response = mvc.perform(post("/api/oauth/instagram/start").header("X-Studio-Request", "1"))
                .andExpect(status().isOk()).andReturn();
        MockHttpSession session = (MockHttpSession) response.getRequest().getSession();
        String originalSessionId = session.getId();
        String state = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response.getResponse().getContentAsString())
                .path("url").asText().split("state=")[1];

        mvc.perform(get("/api/oauth/instagram/callback").param("state", "wrong").param("code", "code").session(session))
                .andExpect(status().isSeeOther()).andExpect(redirectedUrl("/?instagram=oauth_state_invalid#studio"));
        verifyNoInteractions(accounts);
        when(accounts.connect("code", null, null)).thenReturn(UUID.randomUUID());
        mvc.perform(get("/api/oauth/instagram/callback").param("state", state).param("code", "code").session(session))
                .andExpect(status().isSeeOther()).andExpect(redirectedUrl("/?instagram=connected#studio"));
        org.assertj.core.api.Assertions.assertThat(session.getId()).isNotEqualTo(originalSessionId);
        mvc.perform(get("/api/oauth/instagram/callback").param("state", state).param("code", "code").session(session))
                .andExpect(status().isSeeOther()).andExpect(redirectedUrl("/?instagram=oauth_state_invalid#studio"));
        verify(accounts, times(1)).connect("code", null, null);
    }

    @Test
    void privateAndMutatingEndpointsRequireSessionAndSameOriginHeader() throws Exception {
        mvc.perform(get("/api/accounts/100/profile")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/oauth/instagram/start").param("intent", "link").header("X-Studio-Request", "1"))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/oauth/instagram/start")).andExpect(status().is4xxClientError());
        mvc.perform(delete("/api/accounts/100").header("X-Studio-Request", "1"))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(accounts, data);
    }
}
