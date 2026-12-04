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

    WorkDraftInternalController(WorkDrafts drafts) {
        this.drafts = drafts;
    }

    @PostMapping("/check")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void check(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key, @RequestBody JsonNode body) {
        drafts.authenticate(key);
        drafts.check(body.path("code").asText());
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    Map<String, UUID> save(@RequestHeader(value = "X-Studio-Worker", defaultValue = "") String key,
                          @RequestBody JsonNode body) {
        drafts.authenticate(key);
        return Map.of("draftId", drafts.save(body.path("code").asText(), body));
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

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String,String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).cacheControl(CacheControl.noStore()).body(Map.of("error", ex.code));
    }
}
