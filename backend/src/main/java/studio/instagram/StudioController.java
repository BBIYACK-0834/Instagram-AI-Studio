package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
class StudioController {
    private static final Logger LOG = LoggerFactory.getLogger(StudioController.class);
    private static final String SESSION_USER = "studio.user";
    private static final String SESSION_OAUTH = "studio.oauth";
    private final InstagramClient instagram;
    private final UnifiedInstagram unified;
    private final Accounts accounts;
    private final InstagramData data;

    StudioController(InstagramClient instagram, Accounts accounts, InstagramData data, UnifiedInstagram unified) {
        this.instagram = instagram;
        this.unified = unified;
        this.accounts = accounts;
        this.data = data;
    }

    @GetMapping("/health")
    Map<String, String> health() {
        return Map.of("status", "up");
    }

    @GetMapping("/session")
    SessionView session(HttpServletRequest request) {
        UUID owner = user(request);
        boolean useUnified = unified.enabled();
        return new SessionView(owner != null, useUnified ? unified.configured() : instagram.configured(),
                useUnified ? unified.callbackUrl() : instagram.publicCallbackUrl(),
                useUnified ? "unified" : "instagram", owner == null ? List.of() : accounts.list(owner));
    }

    // The required custom header keeps cross-origin forms from starting or changing a session.
    @PostMapping(value = "/oauth/instagram/start", headers = "X-Studio-Request=1")
    Map<String, String> start(HttpServletRequest request,
            @RequestParam(defaultValue = "login") String intent, @RequestParam(required = false) String account) {
        UUID owner = switch (intent) {
            case "login" -> {
                if (user(request) != null || account != null) {
                    throw new StudioError(HttpStatus.CONFLICT, "invalid_login_intent");
                }
                yield null;
            }
            case "link" -> {
                if (account != null) {
                    throw new StudioError(HttpStatus.BAD_REQUEST, "invalid_login_intent");
                }
                yield requireUser(request);
            }
            case "reconnect" -> {
                UUID current = requireUser(request);
                if (account == null) {
                    throw new StudioError(HttpStatus.BAD_REQUEST, "account_required");
                }
                accounts.verifyOwnership(current, account);
                yield current;
            }
            default -> throw new StudioError(HttpStatus.BAD_REQUEST, "invalid_login_intent");
        };

        String state = UUID.randomUUID().toString();
        URI url = unified.enabled() ? unified.authorize(state) : instagram.authorize(state, true);
        request.getSession(true).setAttribute(SESSION_OAUTH,
                new OAuthAttempt(state, owner, account, Instant.now().plus(Duration.ofMinutes(10))));
        return Map.of("url", url.toString());
    }

    @GetMapping("/oauth/instagram/callback")
    ResponseEntity<Void> callback(HttpServletRequest request, @RequestParam(required = false) String state,
            @RequestParam(required = false) String code, @RequestParam(required = false) String error) {
        HttpSession session = request.getSession(false);
        if (session == null || state == null) {
            return redirect("oauth_state_invalid");
        }
        OAuthAttempt attempt;
        synchronized (session) {
            attempt = (OAuthAttempt) session.getAttribute(SESSION_OAUTH);
            if (attempt == null || attempt.deadline().isBefore(Instant.now())
                    || !MessageDigest.isEqual(state.getBytes(StandardCharsets.UTF_8),
                            attempt.state().getBytes(StandardCharsets.UTF_8))
                    || !java.util.Objects.equals(attempt.owner(), user(request))) {
                return redirect("oauth_state_invalid");
            }
            session.removeAttribute(SESSION_OAUTH);
        }
        if (error != null || code == null || code.isBlank()) {
            return redirect("oauth_denied");
        }
        try {
            UUID owner = accounts.connect(code, attempt.owner(), attempt.expectedAccount());
            request.changeSessionId();
            session.setAttribute(SESSION_USER, owner);
            return redirect("connected");
        } catch (StudioError ex) {
            return redirect(ex.code);
        } catch (RuntimeException ex) {
            LOG.error("Instagram callback failed ({})", ex.getClass().getSimpleName());
            return redirect("studio_error");
        }
    }

    @PostMapping(value = "/logout", headers = "X-Studio-Request=1")
    ResponseEntity<Void> logout(HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        if (session != null) {
            session.invalidate();
        }
        return ResponseEntity.noContent().build();
    }

    @DeleteMapping(value = "/accounts/{id}", headers = "X-Studio-Request=1")
    ResponseEntity<Void> disconnect(HttpServletRequest request, @PathVariable String id) {
        accounts.disconnect(requireUser(request), id);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/accounts/{id}/profile")
    JsonNode profile(HttpServletRequest request, @PathVariable String id) {
        return data.profile(requireUser(request), id);
    }

    @GetMapping("/accounts/{id}/media")
    InstagramData.MediaPage media(HttpServletRequest request, @PathVariable String id,
            @RequestParam(required = false) String after) {
        return data.media(requireUser(request), id, after);
    }

    @GetMapping("/accounts/{id}/media/{mediaId}/insights")
    Map<String, InstagramData.Metric> insights(HttpServletRequest request, @PathVariable String id,
            @PathVariable String mediaId) {
        return data.insights(requireUser(request), id, mediaId);
    }

    @ModelAttribute
    void responseHeaders(HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        response.setHeader("Referrer-Policy", "no-referrer");
    }

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String, String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).cacheControl(CacheControl.noStore()).body(Map.of("error", ex.code));
    }

    private static UUID user(HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        return session == null ? null : (UUID) session.getAttribute(SESSION_USER);
    }

    static UUID requireUser(HttpServletRequest request) {
        UUID owner = user(request);
        if (owner == null) {
            throw new StudioError(HttpStatus.UNAUTHORIZED, "login_required");
        }
        return owner;
    }

    private ResponseEntity<Void> redirect(String outcome) {
        return ResponseEntity.status(HttpStatus.SEE_OTHER).location(URI.create("/?instagram=" + outcome + "#studio"))
                .cacheControl(CacheControl.noStore()).build();
    }

    record SessionView(boolean signedIn, boolean instagramConfigured, String instagramCallbackUrl,
                       String instagramLoginMode,
                       List<Accounts.AccountView> accounts) {}
    private record OAuthAttempt(String state, UUID owner, String expectedAccount, Instant deadline) {}
}
