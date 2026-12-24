package com.ordo.modules.video;

import com.ordo.security.AuthPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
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

import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.TimeUnit;

@RestController
public class VideoController {

    private final VideoService videoService;
    private final VideoProgressHub progressHub;

    public VideoController(VideoService videoService, VideoProgressHub progressHub) {
        this.videoService = videoService;
        this.progressHub = progressHub;
    }

    @GetMapping("/api/video/styles")
    public Map<String, Object> listStyles(@AuthenticationPrincipal AuthPrincipal principal) {
        return videoService.listStyles(principal.userId());
    }

    @PostMapping("/api/video/styles/import")
    public Map<String, Object> importStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.importStyle(principal.userId(), body);
    }

    @PutMapping("/api/video/styles/{id}")
    public Map<String, Object> updateStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.updateStyle(principal.userId(), styleId, body);
    }

    @PostMapping("/api/video/styles/{id}/preview")
    public Map<String, Object> previewStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId
    ) {
        return videoService.previewStyle(principal.userId(), styleId);
    }

    @DeleteMapping("/api/video/styles/{id}")
    public Map<String, Object> deleteStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String styleId
    ) {
        return videoService.deleteStyle(principal.userId(), styleId);
    }

    @GetMapping("/api/video/bgm")
    public Map<String, Object> listBgm(@AuthenticationPrincipal AuthPrincipal principal) {
        return videoService.listBgmCatalog(principal.userId());
    }

    @PostMapping(value = "/api/video/bgm/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public Map<String, Object> uploadBgm(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "name", required = false) String name,
            @RequestParam(value = "bpm", required = false) Integer bpm,
            @RequestParam(value = "beatOffsetMs", required = false) Integer beatOffsetMs
    ) {
        return videoService.uploadBgm(principal.userId(), file, name, bpm, beatOffsetMs);
    }

    @DeleteMapping("/api/video/bgm/{id}")
    public Map<String, Object> deleteBgm(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String bgmId
    ) {
        return videoService.deleteBgm(principal.userId(), bgmId);
    }

    @GetMapping("/api/video/projects")
    public Map<String, Object> listProjects(@AuthenticationPrincipal AuthPrincipal principal) {
        return videoService.listProjects(principal.userId());
    }

    @PostMapping("/api/video/projects")
    public Map<String, Object> createProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.createProject(principal.userId(), body);
    }

    @GetMapping("/api/video/projects/{id}")
    public Map<String, Object> getProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return videoService.getProjectDetail(principal.userId(), projectId);
    }

    @DeleteMapping("/api/video/projects/{id}")
    public Map<String, Object> deleteProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return videoService.deleteProject(principal.userId(), projectId);
    }

    @PostMapping("/api/video/projects/{id}/concepts")
    public Map<String, Object> generateConcepts(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.generateConcepts(principal.userId(), projectId, body);
    }

    @PutMapping("/api/video/projects/{id}/concepts")
    public Map<String, Object> updateConcepts(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.updateConcepts(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/storyboard")
    public Map<String, Object> generateStoryboard(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.generateStoryboard(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/props/regenerate")
    public Map<String, Object> regenerateProjectProps(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.regenerateProjectProps(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/props/sync-scenes")
    public Map<String, Object> syncPropsToScenes(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.syncPropsToScenes(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/sample-approve")
    public Map<String, Object> approveSample(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return videoService.approveSample(principal.userId(), projectId);
    }

    @PostMapping("/api/video/projects/{id}/generate-all-scenes")
    public Map<String, Object> generateAllScenes(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.generateAllScenes(principal.userId(), projectId, body);
    }

    @PostMapping("/api/video/projects/{id}/preview-full")
    public Map<String, Object> buildFullPreview(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId
    ) {
        return videoService.buildFullPreview(principal.userId(), projectId);
    }

    @PutMapping("/api/video/projects/{id}/style")
    public Map<String, Object> switchProjectStyle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.switchProjectStyle(principal.userId(), projectId, body);
    }

    @PutMapping("/api/video/scenes/{sceneId}")
    public Map<String, Object> updateScene(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.updateScene(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/regenerate-code")
    public Map<String, Object> regenerateSceneCode(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.regenerateSceneCode(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/rollback")
    public Map<String, Object> rollbackSceneCode(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.rollbackSceneCode(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/versions/delete")
    public Map<String, Object> deleteSceneVersion(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.deleteSceneVersion(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/preview-only")
    public Map<String, Object> previewSceneOnly(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.previewSceneOnly(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/vlm-refine")
    public Map<String, Object> vlmRefineScene(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.vlmRefineScene(principal.userId(), sceneId, body);
    }

    @PostMapping("/api/video/scenes/{sceneId}/dismiss-qc")
    public Map<String, Object> dismissSceneQc(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("sceneId") String sceneId
    ) {
        return videoService.dismissSceneQcWarning(principal.userId(), sceneId);
    }

    @PostMapping("/api/video/projects/{id}/render")
    public Map<String, Object> renderProject(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String projectId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.renderProject(principal.userId(), projectId, body);
    }

    @GetMapping("/api/video/jobs/active")
    public Map<String, Object> getActiveJob(
            @AuthenticationPrincipal AuthPrincipal principal
    ) {
        return videoService.findActiveJob(principal.userId());
    }

    @GetMapping("/api/video/jobs/{jobId}")
    public Map<String, Object> getJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        return Map.of("ok", true, "job", videoService.getJobSnapshot(principal.userId(), jobId));
    }

    @PostMapping("/api/video/jobs/{jobId}/cancel")
    public Map<String, Object> cancelJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        return videoService.cancelJob(principal.userId(), jobId);
    }

    @GetMapping(value = "/api/video/jobs/{jobId}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamJob(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("jobId") String jobId
    ) {
        Map<String, Object> snapshot = videoService.getJobSnapshot(principal.userId(), jobId);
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
            HttpServletRequest request
    ) {
        String uri = request.getRequestURI();
        String prefix = "/api/video/media/";
        String rel = uri.startsWith(prefix) ? uri.substring(prefix.length()) : "";
        Long authUserId = principal != null ? principal.userId() : null;
        Path file = videoService.resolveMediaFileWithAuthOrSignature(authUserId, rel, exp, sig);

        MediaType mediaType = MediaType.APPLICATION_OCTET_STREAM;
        String lower = file.getFileName().toString().toLowerCase();
        if (lower.endsWith(".mp4")) mediaType = MediaType.valueOf("video/mp4");
        else if (lower.endsWith(".png")) mediaType = MediaType.IMAGE_PNG;
        else if (lower.endsWith(".mp3")) mediaType = MediaType.valueOf("audio/mpeg");
        else if (lower.endsWith(".srt")) mediaType = MediaType.valueOf("text/plain;charset=utf-8");

        return ResponseEntity.ok()
                .contentType(mediaType)
                .cacheControl(CacheControl.maxAge(5, TimeUnit.MINUTES).cachePrivate())
                .body(new FileSystemResource(file));
    }

    @PostMapping("/internal/video/jobs/{jobId}/callback")
    public Map<String, Object> internalJobCallback(
            @RequestHeader(value = "X-Internal-Token", required = false) String token,
            @PathVariable("jobId") String jobId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return videoService.handleInternalCallback(token, jobId, body != null ? body : Map.of());
    }
}
