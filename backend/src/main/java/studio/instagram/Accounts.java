package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.UUID;
import java.util.function.BiFunction;
import java.util.function.Function;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class Accounts {
    private static final Logger LOG = LoggerFactory.getLogger(Accounts.class);
    private static final String ACCOUNT_COLUMNS = """
            instagram_id, owner_id, username, token_ciphertext, token_issued_at, token_expires_at, needs_reconnect, meta_login_config_id
            """;
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final InstagramClient instagram;
    private final TokenCipher cipher;
    private final UnifiedInstagram unified;

    Accounts(JdbcTemplate db, TransactionTemplate tx, InstagramClient instagram, TokenCipher cipher, UnifiedInstagram unified) {
        this.db = db;
        this.tx = tx;
        this.instagram = instagram;
        this.cipher = cipher;
        this.unified = unified;
    }

    UUID connect(String code, UUID linkOwner, String expectedInstagramId) {
        var connection = unified.enabled() ? unified.connect(code, expectedInstagramId) : legacyConnection(code);
        String id = connection.account();
        if (expectedInstagramId != null && !expectedInstagramId.equals(id)) {
            throw new StudioError(HttpStatus.CONFLICT, "wrong_instagram_account");
        }

        return tx.execute(status -> {
            // A login identity and an account link must agree even when callbacks race.
            db.query("SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", rs -> {}, id);
            UUID loginOwner = db.query("SELECT id FROM studio_users WHERE login_instagram_id=?",
                    (rs, row) -> rs.getObject("id", UUID.class), id).stream().findFirst().orElse(null);
            Account connected = lookup(id);
            UUID owner = linkOwner == null ? loginOwner : linkOwner;
            if (linkOwner == null && loginOwner == null && connected != null) {
                throw new StudioError(HttpStatus.CONFLICT, "use_primary_instagram");
            }
            if ((loginOwner != null && !loginOwner.equals(owner))
                    || (connected != null && !connected.ownerId().equals(owner))) {
                throw new StudioError(HttpStatus.CONFLICT, "instagram_already_connected");
            }
            if (owner == null) {
                owner = UUID.randomUUID();
                db.update("INSERT INTO studio_users(id, login_instagram_id) VALUES (?,?)", owner, id);
            }

            OffsetDateTime issued = now();
            db.update("""
                    INSERT INTO instagram_accounts
                        (instagram_id, owner_id, username, token_ciphertext, token_issued_at, token_expires_at,
                         meta_business_id, meta_login_config_id)
                    VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT (instagram_id) DO UPDATE SET username=excluded.username,
                        token_ciphertext=excluded.token_ciphertext, token_issued_at=excluded.token_issued_at,
                        token_expires_at=excluded.token_expires_at, needs_reconnect=false,
                        meta_business_id=excluded.meta_business_id, meta_login_config_id=excluded.meta_login_config_id
                    """, id, owner, connection.username(), cipher.encrypt(id, connection.token()), issued,
                    connection.expiresAt(), connection.businessId(), connection.configId());
            return owner;
        });
    }

    private UnifiedInstagram.Connection legacyConnection(String code) {
        InstagramClient.Token token = instagram.exchange(code);
        JsonNode profile = instagram.profile(token.value());
        String id = InstagramClient.required(profile, "user_id");
        InstagramClient.requireId(id);
        return new UnifiedInstagram.Connection(id, InstagramClient.required(profile, "username"),
                token.value(), now().plusSeconds(token.expiresIn()), null, null);
    }

    List<AccountView> list(UUID owner) {
        return db.query("""
                SELECT a.instagram_id, a.username, a.token_expires_at, a.needs_reconnect,
                       a.instagram_id = u.login_instagram_id AS primary_account
                  FROM instagram_accounts a JOIN studio_users u ON u.id = a.owner_id
                 WHERE a.owner_id = ? ORDER BY primary_account DESC, a.connected_at
                """, (rs, row) -> {
            OffsetDateTime expiresAt = rs.getObject("token_expires_at", OffsetDateTime.class);
            Instant expiry = expiresAt == null ? null : expiresAt.toInstant();
            boolean reconnect = rs.getBoolean("needs_reconnect") || expiry != null && !expiry.isAfter(Instant.now());
            return new AccountView(rs.getString("instagram_id"), rs.getString("username"), expiry, reconnect,
                    rs.getBoolean("primary_account"));
        }, owner);
    }

    void verifyOwnership(UUID owner, String id) {
        ownedAccount(owner, id);
    }

    void disconnect(UUID owner, String id) {
        InstagramClient.requireId(id);
        tx.executeWithoutResult(status -> {
            db.update("""
                    UPDATE studio_automation SET next_run_at=NULL,
                      config=config || '{"running":false,"paused":true}'::jsonb WHERE owner_id=? AND account_id=?
                    """, owner, id);
            if (db.update("DELETE FROM instagram_accounts WHERE owner_id=? AND instagram_id=?", owner, id) == 0) {
                throw new StudioError(HttpStatus.NOT_FOUND, "account_not_found");
            }
        });
    }

    <T> T withAccount(UUID owner, String id, BiFunction<InstagramClient, String, T> request) {
        Account current = ownedAccount(owner, id);
        if (current.needsReconnect() || current.expiresAt() != null && !current.expiresAt().isAfter(now())) {
            throw new StudioError(HttpStatus.CONFLICT, "instagram_reconnect_required");
        }
        InstagramClient api = current.unified() ? unified.api() : instagram;
        return useToken(current, token -> request.apply(api, token));
    }

    JsonNode profile(UUID owner, String id) {
        return withAccount(owner, id, (api, token) -> api == instagram ? api.profile(token) : api.profile(id, token));
    }

    @Scheduled(fixedDelayString = "PT1H", initialDelayString = "PT1M")
    void refreshExpiringTokens() {
        OffsetDateTime now = now();
        List<String> due = db.queryForList("""
                SELECT instagram_id FROM instagram_accounts
                 WHERE meta_login_config_id IS NULL AND NOT needs_reconnect AND token_issued_at <= ? AND token_expires_at > ?
                   AND token_expires_at <= ? ORDER BY token_expires_at LIMIT 25
                """, String.class, now.minusDays(1), now, now.plusDays(7));
        for (String id : due) {
            try {
                refresh(id);
            } catch (StudioError ex) {
                LOG.warn("Instagram token refresh failed with status {}", ex.code);
            }
        }
    }

    private void refresh(String id) {
        Account current = lookup(id);
        OffsetDateTime now = now();
        if (current == null || current.unified() || current.needsReconnect() || !current.expiresAt().isAfter(now)
                || current.expiresAt().isAfter(now.plusDays(7)) || current.issuedAt().isAfter(now.minusDays(1))) {
            return;
        }
        InstagramClient.Token refreshed = useToken(current, instagram::refresh);
        OffsetDateTime issued = now();
        // If the owner reconnected or disconnected during the request, discard the old result.
        db.update("""
                UPDATE instagram_accounts SET token_ciphertext=?, token_issued_at=?, token_expires_at=?
                 WHERE instagram_id=? AND token_ciphertext=? AND NOT needs_reconnect
                """, cipher.encrypt(id, refreshed.value()), issued, issued.plusSeconds(refreshed.expiresIn()),
                id, current.ciphertext());
    }

    private <T> T useToken(Account current, Function<String, T> request) {
        try {
            return request.apply(cipher.decrypt(current.id(), current.ciphertext()));
        } catch (StudioError ex) {
            if ("instagram_reconnect_required".equals(ex.code)) {
                db.update("UPDATE instagram_accounts SET needs_reconnect=true WHERE instagram_id=? AND token_ciphertext=?",
                        current.id(), current.ciphertext());
            }
            throw ex;
        }
    }

    private Account ownedAccount(UUID owner, String id) {
        InstagramClient.requireId(id);
        Account current = lookup(id);
        if (current == null || !current.ownerId().equals(owner)) {
            throw new StudioError(HttpStatus.NOT_FOUND, "account_not_found");
        }
        return current;
    }

    private Account lookup(String id) {
        return db.query("SELECT " + ACCOUNT_COLUMNS + " FROM instagram_accounts WHERE instagram_id=?",
                (rs, row) -> account(rs), id).stream().findFirst().orElse(null);
    }

    private static Account account(ResultSet rs) throws SQLException {
        return new Account(rs.getString("instagram_id"), rs.getObject("owner_id", UUID.class),
                rs.getString("token_ciphertext"), rs.getObject("token_issued_at", OffsetDateTime.class),
                rs.getObject("token_expires_at", OffsetDateTime.class), rs.getBoolean("needs_reconnect"),
                rs.getString("meta_login_config_id") != null);
    }

    private static OffsetDateTime now() {
        return OffsetDateTime.now(ZoneOffset.UTC).truncatedTo(ChronoUnit.MICROS);
    }

    record AccountView(String id, String username, Instant expiresAt, boolean needsReconnect, boolean primaryAccount) {}
    private record Account(String id, UUID ownerId, String ciphertext, OffsetDateTime issuedAt,
                           OffsetDateTime expiresAt, boolean needsReconnect, boolean unified) {}
}
