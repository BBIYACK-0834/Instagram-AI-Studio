package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/work-drafts")
class WorkDraftInternalController {
    private final WorkDrafts drafts;
    private final WorkInsights insights;
    private final NaverBlog naverBlog;

    WorkDraftInternalController(WorkDrafts drafts, WorkInsights insights, NaverBlog naverBlog) {
        this.drafts = drafts;
        this.insights = insights;
        this.naverBlog = naverBlog;
    }

    @PostMapping("/accounts")
    Map<String, Object> accounts(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key) {
        drafts.authenticate(key);
        return Map.of("accounts", drafts.listPersonalAccounts());
    }

    @PostMapping("/growth-brief")
    Map<String, Object> growthBrief(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                    @RequestBody JsonNode body) {
        drafts.authenticate(key);
        return drafts.growthBrief(body.path("account").asText(""));
    }

    @PostMapping("/check")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void check(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key, @RequestBody JsonNode body) {
        drafts.authenticate(key);
        if (body.path("personal").asBoolean(false)) {
            drafts.checkPersonal(body.path("account").asText(""));
        } else {
            drafts.check(body.path("code").asText());
        }
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    WorkDrafts.SavedDraft save(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                           @RequestBody JsonNode body) {
        drafts.authenticate(key);
        if (body.path("personal").asBoolean(false)) {
            return drafts.savePersonal(body.path("account").asText(""), body);
        }
        UUID id = drafts.save(body.path("code").asText(), body);
        return new WorkDrafts.SavedDraft(id, "WORK_DRAFT", null);
    }

    @PostMapping("/reel")
    @ResponseStatus(HttpStatus.CREATED)
    WorkDrafts.SavedDraft saveReel(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                               @RequestBody JsonNode body) {
        drafts.authenticate(key);
        if (body.path("personal").asBoolean(false)) {
            return drafts.savePersonalReel(body.path("account").asText(""), body);
        }
        UUID id = drafts.saveReel(body.path("code").asText(), body);
        return new WorkDrafts.SavedDraft(id, "WORK_DRAFT", null);
    }

    @PostMapping("/naver-draft")
    @ResponseStatus(HttpStatus.CREATED)
    Map<String, UUID> saveNaverDraft(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                     @RequestBody JsonNode body) {
        drafts.authenticate(key);
        UUID owner = drafts.resolveOwner(body.path("code").asText(""), body.path("personal").asBoolean(false),
                body.path("account").asText(""));
        String image = body.hasNonNull("image") ? body.path("image").asText() : null;
        String imageType = body.hasNonNull("imageType") ? body.path("imageType").asText() : null;
        UUID id = naverBlog.draft(owner, new NaverBlog.Draft(
                body.path("title").asText(""),
                body.path("body").asText(""),
                image,
                imageType
        ));
        return Map.of("draftId", id);
    }

    @PostMapping("/prepare-publish")
    WorkDrafts.PublishPreview preview(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                      @RequestBody JsonNode body) {
        drafts.authenticate(key);
        return drafts.prepare(body.path("code").asText(), body.path("publishAt").asText());
    }

    @PostMapping("/confirm-publish")
    WorkDrafts.PublishReceipt confirm(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                      @RequestBody JsonNode body) {
        drafts.authenticate(key);
        return drafts.confirm(body.path("approvalCode").asText());
    }

    @PostMapping("/media-list")
    WorkInsights.MediaList media(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                 @RequestBody JsonNode body) {
        drafts.authenticate(key);
        if (body.path("personal").asBoolean(false)) {
            return insights.mediaPersonal(body.path("account").asText(""),
                    body.path("cursor").asText(null), body.path("format").asText("all"));
        }
        return insights.media(body.path("code").asText(), body.path("cursor").asText(null),
                body.path("format").asText("all"));
    }

    @PostMapping("/media-insights")
    WorkInsights.Report insights(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                                 @RequestBody JsonNode body) {
        drafts.authenticate(key);
        if (body.path("personal").asBoolean(false)) {
            return insights.reportPersonal(body.path("account").asText(""), body.path("mediaId").asText());
        }
        return insights.report(body.path("code").asText(), body.path("mediaId").asText());
    }

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String, String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).cacheControl(CacheControl.noStore()).body(Map.of("error", ex.code));
    }
}
