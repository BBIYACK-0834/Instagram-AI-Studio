package studio.instagram;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.util.*;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

@RestController
@RequestMapping("/api/accounts/{account}/studio")
class ContentStudioController {
    private final ContentStudio studio;
    private final ContentWorkerClient worker;
    private final InstagramData data;
    private final WorkDrafts drafts;
    private final WorkInsights insights;
    private final WorkMediaLinks links;

    ContentStudioController(ContentStudio studio, ContentWorkerClient worker,
                            InstagramData data, WorkDrafts drafts, WorkInsights insights, WorkMediaLinks links) {
        this.studio = studio;
        this.worker = worker;
        this.data = data;
        this.drafts = drafts;
        this.insights = insights;
        this.links = links;
    }

    @GetMapping("/settings")
    JsonNode settings(HttpServletRequest request, @PathVariable String account) {
        return studio.settings(StudioController.requireUser(request), account);
    }

    @PutMapping(value = "/settings", headers = "X-Studio-Request=1")
    JsonNode settings(HttpServletRequest request, @PathVariable String account, @RequestBody JsonNode body) {
        return studio.settings(StudioController.requireUser(request), account, body);
    }

    @PostMapping(value = "/running", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void running(HttpServletRequest request, @PathVariable String account, @RequestParam boolean enabled) {
        studio.running(StudioController.requireUser(request), account, enabled);
    }

    @GetMapping("/evidence")
    List<Map<String,Object>> evidence(HttpServletRequest request, @PathVariable String account,
            @RequestParam(defaultValue = "0") int offset) {
        return studio.evidence(StudioController.requireUser(request), account, offset);
    }

    @PostMapping(value = "/evidence", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void evidence(HttpServletRequest request, @PathVariable String account, @RequestBody JsonNode body) {
        studio.addEvidence(StudioController.requireUser(request), account, body);
    }

    @PostMapping(value = "/evidence/import", headers = "X-Studio-Request=1")
    Map<String, Integer> importTrends(HttpServletRequest request, @PathVariable String account) {
        return Map.of("items", studio.importTrends(StudioController.requireUser(request), account));
    }

    @DeleteMapping(value = "/evidence/{source}", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void remove(HttpServletRequest request, @PathVariable String account, @PathVariable UUID source) {
        studio.deleteEvidence(StudioController.requireUser(request), account, source);
    }

    @PostMapping(value = "/work-code", headers = "X-Studio-Request=1")
    WorkDrafts.Ticket issueWorkCode(HttpServletRequest request, @PathVariable String account,
                                   @RequestParam(defaultValue = "false") boolean allowPublish) {
        return drafts.issue(StudioController.requireUser(request), account, allowPublish);
    }

    @PostMapping(value = "/work-read-code", headers = "X-Studio-Request=1")
    WorkDrafts.Ticket issueWorkReadCode(HttpServletRequest request, @PathVariable String account) {
        return insights.issue(StudioController.requireUser(request), account);
    }

    @DeleteMapping(value = "/work-read-code", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void revokeWorkReadCode(HttpServletRequest request, @PathVariable String account) {
        insights.revoke(StudioController.requireUser(request), account);
    }

    @GetMapping("/media/{media}/performance")
    WorkInsights.Report performance(HttpServletRequest request, @PathVariable String account, @PathVariable String media) {
        return insights.report(StudioController.requireUser(request), account, media);
    }

    @PostMapping(value = "/work-drafts", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.CREATED)
    Map<String,UUID> selectedDraft(HttpServletRequest request, @PathVariable String account, @RequestBody JsonNode body) {
        return Map.of("draftId", drafts.saveSelected(StudioController.requireUser(request), account, body, worker));
    }

    @GetMapping("/link-summary")
    JsonNode linkSummary(HttpServletRequest request, @PathVariable String account) {
        return studio.linkSummary(StudioController.requireUser(request), account);
    }

    @GetMapping("/upcoming-scripts")
    JsonNode upcomingScripts(HttpServletRequest request, @PathVariable String account) {
        UUID owner = StudioController.requireUser(request);
        var brief = drafts.growthBriefFor(owner, account);
        var payload = studio.json.createObjectNode().put("username", String.valueOf(brief.getOrDefault("account", "")));
        payload.set("recentPosts", studio.json.valueToTree(brief.getOrDefault("recentAndTopPosts", List.of())));
        if (brief.containsKey("seriesPosts")) {
            payload.set("seriesPosts", studio.json.valueToTree(brief.get("seriesPosts")));
        }
        return worker.upcomingScripts(payload);
    }

    @PostMapping(value = "/upcoming-scripts/{cardId}/link", headers = "X-Studio-Request=1")
    JsonNode attachUpcomingLink(HttpServletRequest request, @PathVariable String account,
                                @PathVariable String cardId, @RequestBody JsonNode body) {
        UUID owner = StudioController.requireUser(request);
        var brief = drafts.growthBriefFor(owner, account);
        String username = String.valueOf(brief.getOrDefault("account", ""));
        return worker.upcomingScriptLink(username, cardId, body.path("url").asText(""), body.path("title").asText(""));
    }

    @PostMapping(value = "/upcoming-scripts/{cardId}/replace", headers = "X-Studio-Request=1")
    JsonNode replaceUpcomingScript(HttpServletRequest request, @PathVariable String account,
                                   @PathVariable String cardId) {
        UUID owner = StudioController.requireUser(request);
        var brief = drafts.growthBriefFor(owner, account);
        var payload = studio.json.createObjectNode()
                .put("username", String.valueOf(brief.getOrDefault("account", "")))
                .put("cardId", cardId);
        payload.set("recentPosts", studio.json.valueToTree(brief.getOrDefault("recentAndTopPosts", List.of())));
        return worker.upcomingScriptReplace(payload);
    }

    @GetMapping("/runs")
    List<Map<String,Object>> runs(HttpServletRequest request, @PathVariable String account) {
        return studio.runs(StudioController.requireUser(request), account);
    }

    @PostMapping(value = "/runs", headers = "X-Studio-Request=1")
    Map<String,UUID> run(HttpServletRequest request, @PathVariable String account) {
        return Map.of("id", studio.create(StudioController.requireUser(request), account));
    }

    @GetMapping("/runs/{id}")
    Map<String,Object> run(HttpServletRequest request, @PathVariable String account, @PathVariable UUID id) {
        return studio.run(StudioController.requireUser(request), account, id);
    }

    @GetMapping("/runs/{id}/published-link")
    Map<String,String> publishedLink(HttpServletRequest request, @PathVariable String account, @PathVariable UUID id) {
        return Map.of("permalink", studio.publishedLink(StudioController.requireUser(request), account, id));
    }

    @PostMapping(value = "/runs/{id}/actions/{action}", headers = "X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void action(HttpServletRequest request, @PathVariable String account, @PathVariable UUID id,
            @PathVariable String action, @RequestBody JsonNode body) {
        UUID owner = StudioController.requireUser(request);
        if (action.equals("reconcile")) {
            studio.submitReconciliation(owner, account, id, body.path("mediaId").asText());
        } else if (action.equals("dismiss-unpublished")) {
            studio.dismissUnpublished(owner, account, id);
        } else {
            studio.action(owner, account, id, action, body);
        }
    }

    @PostMapping(value = "/runs/{id}/download-links", headers = "X-Studio-Request=1")
    List<WorkMediaLinks.Link> downloadLinks(HttpServletRequest request, @PathVariable String account, @PathVariable UUID id) {
        var run = studio.run(StudioController.requireUser(request), account, id);
        if (!"WORK".equals(run.get("source"))) throw new StudioError(HttpStatus.NOT_FOUND, "asset_not_found");
        var result = new ArrayList<WorkMediaLinks.Link>();
        for (JsonNode asset : (JsonNode) run.get("assets")) result.add(links.issue(id, asset.asText()));
        return result;
    }

    @GetMapping("/runs/{id}/assets/{file}")
    ResponseEntity<StreamingResponseBody> asset(HttpServletRequest request, @PathVariable String account,
            @PathVariable UUID id, @PathVariable String file, @RequestHeader(value = "Range", required=false) String range) {
        studio.verifyAsset(StudioController.requireUser(request), account, id, file);
        byte[] importedImage = drafts.image(id, file);
        if (importedImage != null) {
            return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).contentLength(importedImage.length)
                    .body(output -> output.write(importedImage));
        }
        var response = worker.asset(id, file, range);
        var builder = ResponseEntity.status(response.statusCode());
        for (String header : List.of("Content-Type","Content-Length","Content-Range","Accept-Ranges")) {
            response.headers().firstValue(header).ifPresent(value -> builder.header(header, value));
        }
        return builder.body(output -> {
            try (var source = response.body()) { source.transferTo(output); }
        });
    }

    @GetMapping("/audience")
    Map<String,Long> audience(HttpServletRequest request, @PathVariable String account) {
        return data.audience(StudioController.requireUser(request), account);
    }

    @GetMapping("/usage")
    Map<String,Object> usage(HttpServletRequest request, @PathVariable String account) {
        return studio.usage(StudioController.requireUser(request), account);
    }

    @ModelAttribute
    void headers(HttpServletResponse response) {
        response.setHeader("Cache-Control","no-store");
        response.setHeader("Referrer-Policy","no-referrer");
    }

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String,String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).cacheControl(CacheControl.noStore()).body(Map.of("error",ex.code));
    }
}
