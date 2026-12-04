package studio.instagram;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.Base64;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class NaverBlog {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final Set<String> PRE_SUBMIT_ERRORS = Set.of("login_required", "wrong_blog", "editor_changed",
            "editor_not_empty", "image_upload_failed", "schedule_unavailable", "browser_unavailable");
    private static final SecureRandom RANDOM = new SecureRandom();
    private final JdbcTemplate db;
    private final TransactionTemplate tx;

    NaverBlog(JdbcTemplate db, TransactionTemplate tx) {
        this.db = db;
        this.tx = tx;
    }

    Connection connection(UUID owner) {
        return db.query("""
                SELECT blog_id,seen_at FROM sns_naver_connections WHERE owner_id=?
                """, (rs, row) -> new Connection(rs.getString(1), rs.getObject(2, OffsetDateTime.class)), owner)
                .stream().findFirst().orElse(new Connection(null, null));
    }

    Pairing pair(UUID owner, String blog) {
        if (blog == null || !blog.matches("[a-zA-Z0-9_-]{2,40}")) throw bad("invalid_blog_id");
        byte[] secret = new byte[24];
        RANDOM.nextBytes(secret);
        String key = "nvr_" + Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
        requireChange(db.update("""
                INSERT INTO sns_naver_connections(owner_id,blog_id,token_hash) VALUES (?,?,?)
                ON CONFLICT(owner_id) DO UPDATE SET blog_id=excluded.blog_id,token_hash=excluded.token_hash,seen_at=NULL
                WHERE NOT EXISTS(SELECT 1 FROM sns_naver_posts
                    WHERE owner_id=excluded.owner_id AND (state='RUNNING'
                        OR (state='QUEUED' AND blog_id<>excluded.blog_id)))
                """, owner, blog, hash(key)));
        return new Pairing(blog, key);
    }

    List<Post> list(UUID owner) {
        return db.query("""
                SELECT id,title,blog_id,publish_at,state,error_code,image IS NOT NULL AS has_image,updated_at
                  FROM sns_naver_posts WHERE owner_id=? ORDER BY created_at DESC,id DESC LIMIT 100
                """, (rs, row) -> new Post(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3),
                rs.getObject(4, OffsetDateTime.class), rs.getString(5), rs.getString(6), rs.getBoolean(7),
                rs.getObject(8, OffsetDateTime.class)), owner);
    }

    DraftView preview(UUID owner, UUID id) {
        return db.query("""
                SELECT title,body,image,image_type FROM sns_naver_posts WHERE owner_id=? AND id=?
                """, (rs, row) -> new DraftView(rs.getString(1), rs.getString(2), rs.getBytes(3), rs.getString(4)),
                owner, id).stream().findFirst()
                .orElseThrow(() -> new StudioError(HttpStatus.NOT_FOUND, "naver_draft_not_found"));
    }

    UUID draft(UUID owner, Draft draft) {
        if (draft.title() == null || draft.title().isBlank() || draft.title().length() > 100
                || draft.title().contains("\n") || draft.title().contains("\r")
                || draft.body() == null || draft.body().isBlank() || draft.body().length() > 24_000) {
            throw bad("invalid_naver_draft");
        }
        byte[] image = null;
        String type = draft.imageType();
        if (draft.image() != null) image = decodeImage(draft.image(), type);
        else if (type != null) throw bad("invalid_naver_image");
        UUID id = UUID.randomUUID();
        db.update("""
                INSERT INTO sns_naver_posts(id,owner_id,title,body,image,image_type) VALUES (?,?,?,?,?,?)
                """, id, owner, draft.title().strip(), draft.body(), image, type);
        return id;
    }

    private static byte[] decodeImage(String encoded, String type) {
        if (encoded.length() > 5_592_408) throw bad("invalid_naver_image");
        try {
            byte[] image = Base64.getDecoder().decode(encoded);
            if (image.length >= 8 && image.length <= 4 * 1024 * 1024) {
                if ("image/jpeg".equals(type) && image[0] == (byte) 0xff && image[1] == (byte) 0xd8
                        && image[2] == (byte) 0xff) return image;
                if ("image/png".equals(type) && image[0] == (byte) 0x89 && image[1] == 'P' && image[2] == 'N'
                        && image[3] == 'G' && image[4] == 13 && image[5] == 10 && image[6] == 26 && image[7] == 10) return image;
            }
        } catch (IllegalArgumentException ignored) { }
        throw bad("invalid_naver_image");
    }

    void approve(UUID owner, UUID id, OffsetDateTime publishAt) {
        if (publishAt == null || !publishAt.toInstant().isAfter(Instant.now()) || publishAt.getSecond() != 0
                || publishAt.getNano() != 0 || publishAt.atZoneSameInstant(SEOUL).getMinute() % 10 != 0) {
            throw bad("invalid_naver_schedule");
        }
        try {
            tx.executeWithoutResult(status -> {
                var matches = db.queryForList("""
                        SELECT blog_id FROM sns_naver_connections WHERE owner_id=? FOR UPDATE
                        """, String.class, owner);
                if (matches.isEmpty()) throw conflict("naver_state_conflict");
                requireChange(db.update("""
                    UPDATE sns_naver_posts p SET state='QUEUED',blog_id=c.blog_id,publish_at=?,updated_at=now(),error_code=NULL
                    FROM sns_naver_connections c WHERE p.owner_id=? AND p.id=? AND c.owner_id=p.owner_id
                       AND p.state IN ('DRAFT','FAILED')
                    """, publishAt, owner, id));
            });
        } catch (DuplicateKeyException ex) {
            throw conflict("duplicate_naver_reservation");
        }
    }

    void cancel(UUID owner, UUID id) {
        requireChange(db.update("""
                UPDATE sns_naver_posts SET state='DRAFT',blog_id=NULL,publish_at=NULL,updated_at=now(),error_code=NULL
                WHERE owner_id=? AND id=? AND state='QUEUED'
                """, owner, id));
    }

    @Scheduled(fixedDelayString = "PT30S")
    void expireJobs() {
        db.update("""
                UPDATE sns_naver_posts SET state='CHECK_REQUIRED',error_code='runner_interrupted',updated_at=now()
                WHERE state='RUNNING' AND lease_until<=now()
                """);
        db.update("""
                UPDATE sns_naver_posts SET state='FAILED',error_code='schedule_elapsed',updated_at=now()
                WHERE state='QUEUED' AND publish_at<=now()
                """);
    }

    Job claim(String key) {
        return tx.execute(status -> {
            Target target = authenticate(key);
            db.update("UPDATE sns_naver_connections SET seen_at=now() WHERE owner_id=?", target.owner());
            return db.query("""
                    UPDATE sns_naver_posts SET state='RUNNING',lease_until=now()+interval '10 minutes',
                        submitting=false,updated_at=now()
                    WHERE id=(
                        SELECT id FROM sns_naver_posts WHERE owner_id=? AND blog_id=?
                        AND state='QUEUED' AND publish_at>now() AND NOT EXISTS (
                            SELECT 1 FROM sns_naver_posts WHERE owner_id=? AND blog_id=? AND state='RUNNING'
                        )
                        ORDER BY publish_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
                    )
                    RETURNING id,title,body,image,image_type,blog_id,publish_at
                    """, (rs, row) -> new Job(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3),
                    rs.getBytes(4), rs.getString(5), rs.getString(6), rs.getObject(7, OffsetDateTime.class)),
                    target.owner(), target.blog(), target.owner(), target.blog()).stream().findFirst().orElse(null);
        });
    }

    void begin(String key, UUID id) {
        tx.executeWithoutResult(status -> {
            Target target = authenticate(key);
            requireChange(db.update("""
                    UPDATE sns_naver_posts SET submitting=true,updated_at=now()
                    WHERE id=? AND owner_id=? AND blog_id=? AND state='RUNNING' AND NOT submitting
                    AND lease_until>now() AND publish_at>now()
                    """, id, target.owner(), target.blog()));
        });
    }

    void result(String key, UUID id, String outcome) {
        tx.executeWithoutResult(status -> {
            Target target = authenticate(key);
            String state;
            String error;
            if ("reserved".equals(outcome)) {
                state = "RESERVED";
                error = null;
            } else if ("confirmation_unverified".equals(outcome)) {
                state = "CHECK_REQUIRED";
                error = outcome;
            } else if (PRE_SUBMIT_ERRORS.contains(outcome)) {
                state = "FAILED";
                error = outcome;
            } else {
                throw bad("invalid_naver_outcome");
            }
            requireChange(db.update("""
                    UPDATE sns_naver_posts SET state=?,error_code=?,lease_until=NULL,updated_at=now()
                    WHERE id=? AND owner_id=? AND blog_id=? AND state='RUNNING' AND lease_until>now()
                    AND submitting=?
                    """, state, error, id, target.owner(), target.blog(), !"FAILED".equals(state)));
        });
    }

    private Target authenticate(String key) {
        if (!key.matches("nvr_[A-Za-z0-9_-]{32}")) throw forbidden();
        return db.query("""
                SELECT owner_id,blog_id FROM sns_naver_connections WHERE token_hash=? FOR UPDATE
                """, (rs, row) -> new Target(rs.getObject(1, UUID.class), rs.getString(2)), hash(key))
                .stream().findFirst().orElseThrow(NaverBlog::forbidden);
    }

    private static byte[] hash(String key) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(key.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException(ex);
        }
    }

    private static void requireChange(int count) {
        if (count != 1) throw conflict("naver_state_conflict");
    }
    private static StudioError bad(String code) { return new StudioError(HttpStatus.BAD_REQUEST, code); }
    private static StudioError conflict(String code) { return new StudioError(HttpStatus.CONFLICT, code); }
    private static StudioError forbidden() { return new StudioError(HttpStatus.FORBIDDEN, "naver_pairing_invalid"); }

    record Draft(String title, String body, String image, String imageType) {}
    record DraftView(String title, String body, byte[] image, String imageType) {}
    record Connection(String blogId, OffsetDateTime seenAt) {}
    record Pairing(String blogId, String key) {}
    record Post(UUID id, String title, String blogId, OffsetDateTime publishAt, String state,
                String errorCode, boolean hasImage, OffsetDateTime updatedAt) {}
    record Job(UUID id, String title, String body, byte[] image, String imageType, String blogId, OffsetDateTime publishAt) {}
    private record Target(UUID owner, String blog) {}
}
