package studio.instagram;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/naver")
class NaverBlogController {
    private final NaverBlog blog;

    NaverBlogController(NaverBlog blog) { this.blog = blog; }

    @GetMapping("/connection")
    NaverBlog.Connection connection(HttpServletRequest request) {
        return blog.connection(StudioController.requireUser(request));
    }

    @PostMapping(value="/connection", headers="X-Studio-Request=1")
    NaverBlog.Pairing pair(HttpServletRequest request, @RequestBody BlogId input) {
        return blog.pair(StudioController.requireUser(request), input.blogId());
    }

    @GetMapping("/posts")
    List<NaverBlog.Post> posts(HttpServletRequest request) {
        return blog.list(StudioController.requireUser(request));
    }

    @GetMapping("/posts/{id}")
    NaverBlog.DraftView preview(HttpServletRequest request, @PathVariable UUID id) {
        return blog.preview(StudioController.requireUser(request), id);
    }

    @PostMapping(value="/posts", headers="X-Studio-Request=1")
    @ResponseStatus(HttpStatus.CREATED)
    Map<String,UUID> draft(HttpServletRequest request, @RequestBody NaverBlog.Draft input) {
        return Map.of("id", blog.draft(StudioController.requireUser(request), input));
    }

    @PostMapping(value="/posts/{id}/approve", headers="X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void approve(HttpServletRequest request, @PathVariable UUID id, @RequestBody Schedule input) {
        blog.approve(StudioController.requireUser(request), id, input.publishAt());
    }

    @PostMapping(value="/posts/{id}/cancel", headers="X-Studio-Request=1")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void cancel(HttpServletRequest request, @PathVariable UUID id) {
        blog.cancel(StudioController.requireUser(request), id);
    }

    @PostMapping("/runner/claim")
    ResponseEntity<NaverBlog.Job> claim(@RequestHeader(value="X-Naver-Runner", defaultValue="") String key) {
        var job = blog.claim(key);
        return job == null ? ResponseEntity.noContent().build() : ResponseEntity.ok(job);
    }

    @PostMapping("/runner/{id}/begin")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void begin(@RequestHeader(value="X-Naver-Runner", defaultValue="") String key, @PathVariable UUID id) {
        blog.begin(key, id);
    }

    @PostMapping("/runner/{id}/result")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void result(@RequestHeader(value="X-Naver-Runner", defaultValue="") String key, @PathVariable UUID id,
                @RequestBody Outcome input) {
        blog.result(key, id, input.outcome() == null ? "" : input.outcome());
    }

    @ModelAttribute
    void headers(HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        response.setHeader("Referrer-Policy", "no-referrer");
    }

    @ExceptionHandler(StudioError.class)
    ResponseEntity<Map<String,String>> error(StudioError ex) {
        return ResponseEntity.status(ex.status).body(Map.of("error", ex.code));
    }

    record BlogId(String blogId) {}
    record Schedule(OffsetDateTime publishAt) {}
    record Outcome(String outcome) {}
}
