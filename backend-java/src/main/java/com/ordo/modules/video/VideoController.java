package com.ordo.modules.video;

import com.ordo.guard.RedisRateLimiter;
import com.ordo.security.AuthPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.TimeUnit;

@RestController
public class VideoController {

    private static final int BGM_PREVIEW_LIMIT_PER_MINUTE = 30;
    private static final int APPLY_SETTINGS_LIMIT_PER_MINUTE = 20;
    private static final long RATE_WINDOW_MS = 60_000L;

    private final VideoAssetService assetService;
    private final VideoPlanningService planningService;
    private final VideoRenderOrchestrator renderOrchestrator;
    private final VideoExecutionSupport executionSupport;
    private final VideoProgressHub progressHub;
    private RedisRateLimiter rateLimiter;

    public VideoController(
            VideoAssetService assetService,
            VideoPlanningService planningService,
            VideoRenderOrchestrator renderOrchestrator,
            VideoExecutionSupport executionSupport,
            VideoProgressHub progressHub
    ) {
        this.assetService = assetService;
        this.planningService = planningService;
        this.renderOrchestrator = renderOrchestrator;
        this.executionSupport = executionSupport;
        this.progressHub = progressHub;
    }

    @Autowired(required = false)
    public void setRateLimiter(RedisRateLimiter rateLimiter) {
        this.rateLimiter = rateLimiter;
    }

    @GetMapping("/api/video/styles")
    public Map<String, Object> listStyles(@AuthenticationPrincipal AuthPrincipal principal) {
        return assetService.listStyles(principal.userId());
    }

    @PostMapping("/api/video/styles/import")
    public Map<String, Object> importStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return assetService.importStyle(principal.userId(), body);
    }

    @PutMapping("/api/video/styles/{id}")
    public Map<String, Object> updateStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return assetService.updateStyle(principal.userId(), styleId, body);
    }

    @PostMapping("/api/video/styles/{id}/preview")
    public Map<String, Object> previewStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId
    ) {
        return assetService.previewStyle(principal.userId(), styleId);
    }

    @DeleteMapping("/api/video/styles/{id}")
    public Map<String, Object> deleteStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId
    ) {
        return assetService.deleteStyle(principal.userId(), styleId);
    }

    @GetMapping("/api/video/bgm")
    public Map<String, Object> listBgm(@AuthenticationPrincipal AuthPrincipal principal) {
        return assetService.listBgmCatalog(principal.userId());
    }

    @GetMapping("/api/video/bgm/{id}/preview")
    public Map<String, Object> previewBgm(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String bgmId
    ) {
        if (rateLimiter != null) {
            rateLimiter.consumeWindow(
                    "video_bgm_preview",
                    "u:" + principal.userId(),
                    BGM_PREVIEW_LIMIT_PER_MINUTE,
                    RATE_WINDOW_MS,
                    "配乐试听请求过于频繁"
            );
        }
        return assetService.previewBgm(principal.userId(), bgmId);
    }

    @PostMapping(value = "/api/video/bgm/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public Map<String, Object> uploadBgm(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "name", required = false) String name,
            @RequestParam(value = "bpm", required = false) Integer bpm,
            @RequestParam(value = "beatOffsetMs", required = false) Integer beatOffsetMs
    ) {
        return assetService.uploadBgm(principal.userId(), file, name, bpm, beatOffsetMs);
    }

    @DeleteMapping("/api/video/bgm/{id}")
    public Map<String, Object> deleteBgm(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String bgmId
    ) {
        return assetService.deleteBgm(principal.userId(), bgmId);
    }

    @GetMapping("/api/video/projects")
    public Map<String, Object> listProjects(@AuthenticationPrincipal AuthPrincipal principal) {
        return planningService.listProjects(principal.userId());
    }

    @PostMapping("/api/video/projects")
    public Map<String, Object> createProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return planningService.createProject(principal.userId(), body);
    }

    @GetMapping("/api/video/projects/{id}")
    public Map<String, Object> getProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return planningService.getProjectDetail(principal.userId(), projectId);
    }

    @DeleteMapping("/api/video/projects/{id}")
    public Map<String, Object> deleteProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return planningService.deleteProject(principal.userId(), projectId);
    }

    @PostMapping("/api/video/projects/{id}/concepts")
    public Map<String, Object> generateConcepts(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return planningService.generateConcepts(principal.userId(), projectId, body);
    }

    @PutMapping("/api/video/projects/{id}/concepts")
    public Map<String, Object> updateConcepts(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return planningService.updateConcepts(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/storyboard")
    public Map<String, Object> generateStoryboard(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return planningService.generateStoryboard(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/sample-approve")
    public Map<String, Object> approveSample(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return planningService.approveSample(principal.userId(), projectId);
    }

    @PostMapping("/api/video/projects/{id}/generate-all-scenes")
    public Map<String, Object> generateAllScenes(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.generateAllScenes(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/preview-full")
    public Map<String, Object> buildFullPreview(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return renderOrchestrator.buildFullPreview(principal.userId(), projectId);
    }

    @PutMapping("/api/video/projects/{id}/style")
    public Map<String, Object> switchProjectStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.switchProjectStyle(principal.userId(), projectId, body);
    }

    @PutMapping("/api/video/projects/{id}/settings")
    public Map<String, Object> updateProjectSettings(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.updateProjectSettings(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/apply-settings")
    public Map<String, Object> applyProjectSettings(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (rateLimiter != null) {
            rateLimiter.consumeWindow(
                    "video_apply_settings",
                    "u:" + principal.userId(),
                    APPLY_SETTINGS_LIMIT_PER_MINUTE,
                    RATE_WINDOW_MS,
                    "项目设置保存过于频繁"
            );
        }
        return renderOrchestrator.applyProjectSettings(principal.userId(), projectId, body);
    }

    @PutMapping("/api/video/scenes/{sceneId}")
    public Map<String, Object> updateScene(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return planningService.updateScene(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/regenerate-code")
    public Map<String, Object> regenerateSceneCode(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.regenerateSceneCode(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/rollback")
    public Map<String, Object> rollbackSceneCode(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.rollbackSceneCode(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/versions/delete")
    public Map<String, Object> deleteSceneVersion(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.deleteSceneVersion(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/preview-only")
    public Map<String, Object> previewSceneOnly(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.previewSceneOnly(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/direct-tweak")
    public Map<String, Object> directTweakScene(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.directTweakScene(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/vlm-refine")
    public Map<String, Object> vlmRefineScene(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.vlmRefineScene(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/dismiss-qc")
    public Map<String, Object> dismissSceneQc(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId
    ) {
        return renderOrchestrator.dismissSceneQcWarning(principal.userId(), sceneId);
    }

    @PostMapping("/api/video/projects/{id}/render")
    public Map<String, Object> renderProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return renderOrchestrator.renderProject(principal.userId(), projectId, body);
    }

    @GetMapping("/api/video/jobs/active")
    public Map<String, Object> getActiveJob(
            @AuthenticationPrincipal AuthPrincipal principal
    ) {
        return executionSupport.findActiveJob(principal.userId());
    }

    @GetMapping("/api/video/jobs/{jobId}")
    public Map<String, Object> getJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        return Map.of("ok", true, "job", executionSupport.getJobSnapshot(principal.userId(), jobId));
    }

    @PostMapping("/api/video/jobs/{jobId}/cancel")
    public Map<String, Object> cancelJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        return executionSupport.cancelJob(principal.userId(), jobId);
    }

    @GetMapping(value = "/api/video/jobs/{jobId}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        Map<String, Object> snapshot = executionSupport.getJobSnapshot(principal.userId(), jobId);
        return progressHub.register(jobId, snapshot);
    }

    /**
     * Multi-tenant authenticated media endpoint with native Spring HTTP Range support for MP4 scrubbing.
     */
    @GetMapping("/api/video/media/**")
    public ResponseEntity<Resource> serveMedia(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestParam(value = "exp", required = false) Long exp,
            @RequestParam(value = "sig", required = false) String sig,
            @RequestParam(value = "download", required = false) Boolean download,
            @RequestParam(value = "filename", required = false) String filename,
            HttpServletRequest request
    ) {
        String uri = request.getRequestURI();
        String prefix = "/api/video/media/";
        String rel = uri.startsWith(prefix) ? uri.substring(prefix.length()) : "";
        Long authUserId = principal != null ? principal.userId() : null;
        Path file = executionSupport.resolveMediaFileWithAuthOrSignature(authUserId, rel, exp, sig);

        String actualName = file.getFileName().toString();
        String lower = actualName.toLowerCase();
        MediaType mediaType = MediaType.APPLICATION_OCTET_STREAM;
        if (lower.endsWith(".mp4")) mediaType = MediaType.valueOf("video/mp4");
        else if (lower.endsWith(".png")) mediaType = MediaType.IMAGE_PNG;
        else if (lower.endsWith(".mp3")) mediaType = MediaType.valueOf("audio/mpeg");
        else if (lower.endsWith(".wav")) mediaType = MediaType.valueOf("audio/wav");
        else if (lower.endsWith(".m4a")) mediaType = MediaType.valueOf("audio/mp4");
        else if (lower.endsWith(".srt")) mediaType = MediaType.valueOf("application/x-subrip;charset=utf-8");

        ResponseEntity.BodyBuilder builder = ResponseEntity.ok()
                .contentType(mediaType)
                .cacheControl(CacheControl.maxAge(5, TimeUnit.MINUTES).cachePrivate());
        if (Boolean.TRUE.equals(download) || lower.endsWith(".srt")) {
            String safeName = sanitizeDownloadFilename(filename, actualName);
            builder.header(
                    HttpHeaders.CONTENT_DISPOSITION,
                    ContentDisposition.attachment().filename(safeName, StandardCharsets.UTF_8).build().toString()
            );
        }
        return builder.body(new FileSystemResource(file));
    }

    static String sanitizeDownloadFilename(String requested, String actualName) {
        int dot = actualName.lastIndexOf('.');
        String ext = dot > 0 ? actualName.substring(dot).toLowerCase() : "";
        if (requested == null || requested.isBlank()) {
            return actualName;
        }
        String base = requested.trim().replace('\\', '/');
        int slash = base.lastIndexOf('/');
        if (slash >= 0) base = base.substring(slash + 1);
        String cleaned = base.replaceAll("[^A-Za-z0-9._-]", "");
        if (cleaned.isBlank() || ".".equals(cleaned) || "..".equals(cleaned)) {
            return actualName;
        }
        if (!ext.isEmpty() && !cleaned.toLowerCase().endsWith(ext)) {
            cleaned = cleaned.replaceAll("\\.[A-Za-z0-9]+$", "") + ext;
        }
        return cleaned.length() > 80 ? cleaned.substring(0, 80 - ext.length()) + ext : cleaned;
    }

    @PostMapping("/internal/video/jobs/{jobId}/callback")
    public Map<String, Object> internalJobCallback(
            @RequestHeader(value = "X-Internal-Token", required = false) String token,
            @PathVariable("jobId") String jobId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return executionSupport.handleInternalCallback(token, jobId, body != null ? body : Map.of());
    }
}
