package studio.instagram;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.OffsetDateTime;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest
@EnabledIfEnvironmentVariable(named = "STUDIO_DB_TEST", matches = "true")
@Transactional
class AccountsPostgresTest {
    @Autowired Accounts accounts;
    @Autowired JdbcTemplate db;
    @MockitoBean InstagramClient instagram;
    @MockitoBean UnifiedInstagram unified;

    @Test
    void createsIsolatedOwnersAndDeletesOnlyTheSelectedConnection() throws Exception {
        arrange("001", "first");
        arrange("002", "extra");
        arrange("003", "other");
        var first = accounts.connect("first", null, null);
        var other = accounts.connect("other", null, null);
        assertThat(first).isNotEqualTo(other);
        assertThat(accounts.connect("extra", first, null)).isEqualTo(first);
        assertThat(accounts.list(first)).extracting(Accounts.AccountView::username).containsExactly("first", "extra");
        assertThat(accounts.list(other)).extracting(Accounts.AccountView::username).containsExactly("other");
        assertThatThrownBy(() -> accounts.connect("other", first, null)).hasMessage("instagram_already_connected");
        assertThatThrownBy(() -> accounts.connect("extra", null, null)).hasMessage("use_primary_instagram");
        assertThatThrownBy(() -> accounts.disconnect(other, "002")).hasMessage("account_not_found");
        accounts.disconnect(first, "002");
        assertThat(accounts.list(first)).extracting(Accounts.AccountView::username).containsExactly("first");
        assertThat(db.queryForObject("SELECT count(*) FROM instagram_accounts WHERE instagram_id='002'", Integer.class))
                .isZero();

        accounts.disconnect(first, "001");
        assertThat(accounts.connect("first", null, null)).isEqualTo(first);
        assertThat(accounts.list(first).getFirst().primaryAccount()).isTrue();
    }

    @Test
    void refreshesDueTokensAndPreservesTheOriginalAccount() throws Exception {
        arrange("005", "due");
        var owner = accounts.connect("due", null, null);
        OffsetDateTime now = OffsetDateTime.now();
        db.update("UPDATE instagram_accounts SET token_issued_at=?, token_expires_at=? WHERE instagram_id='005'",
                now.minusDays(2), now.plusDays(1));
        when(instagram.refresh("token-due")).thenReturn(new InstagramClient.Token("refreshed", 5184000));

        accounts.refreshExpiringTokens();

        String refreshed = accounts.withAccount(owner, "005", (api, token) -> "received:" + token);
        assertThat(refreshed).isEqualTo("received:refreshed");
        assertThat(accounts.list(owner).getFirst().expiresAt()).isAfter(now.plusDays(45).toInstant());
        assertThat(db.queryForObject("SELECT token_ciphertext FROM instagram_accounts WHERE instagram_id='005'", String.class))
                .doesNotContain("refreshed");
    }

    @Test
    void expirationStopsApiCallsUntilReconnected() throws Exception {
        arrange("006", "expired");
        UUID owner = accounts.connect("expired", null, null);
        OffsetDateTime now = OffsetDateTime.now();
        db.update("UPDATE instagram_accounts SET token_issued_at=?, token_expires_at=? WHERE instagram_id='006'",
                now.minusDays(2), now.minusDays(1));

        assertThat(accounts.list(owner).getFirst().needsReconnect()).isTrue();
        assertThatThrownBy(() -> accounts.withAccount(owner, "006", (api, token) -> token))
                .hasMessage("instagram_reconnect_required");
        assertThat(accounts.connect("expired", owner, "006")).isEqualTo(owner);
        assertThat(accounts.list(owner).getFirst().needsReconnect()).isFalse();
    }

    @Test
    void reconnectingWithUnifiedLoginKeepsTheOwnerAndRoutesExistingAccountsByTokenType() throws Exception {
        arrange("007", "primary");
        arrange("008", "extra");
        UUID owner = accounts.connect("primary", null, null);
        accounts.connect("extra", owner, null);

        InstagramClient unifiedApi = mock(InstagramClient.class);
        when(unified.enabled()).thenReturn(true);
        when(unified.api()).thenReturn(unifiedApi);
        when(unified.connect("unified-code", "007")).thenReturn(new UnifiedInstagram.Connection(
                "007", "primary", "new-meta-token", null, "301", "302"));
        when(unifiedApi.profile("007", "new-meta-token")).thenReturn(new ObjectMapper().readTree("""
                {"username":"primary","followers_count":10}
                """));

        assertThat(accounts.connect("unified-code", owner, "007")).isEqualTo(owner);
        assertThat(accounts.list(owner).getFirst().expiresAt()).isNull();
        assertThat(accounts.profile(owner, "007").path("followers_count").asInt()).isEqualTo(10);
        assertThat(accounts.profile(owner, "008").path("username").asText()).isEqualTo("extra");
        var stored = db.queryForMap("SELECT meta_business_id,meta_login_config_id,token_ciphertext FROM instagram_accounts WHERE instagram_id='007'");
        assertThat(stored).containsEntry("meta_business_id", "301").containsEntry("meta_login_config_id", "302");
        assertThat(stored.get("token_ciphertext").toString()).doesNotContain("new-meta-token");
    }

    private void arrange(String id, String username) throws Exception {
        when(instagram.exchange(username)).thenReturn(new InstagramClient.Token("token-" + username, 5184000));
        when(instagram.profile("token-" + username)).thenReturn(new ObjectMapper().readTree(
                "{\"user_id\":\"" + id + "\",\"username\":\"" + username + "\"}"));
    }
}
