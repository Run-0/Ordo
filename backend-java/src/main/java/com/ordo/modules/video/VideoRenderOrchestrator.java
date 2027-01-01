package com.ordo.modules.video;

import com.ordo.gateway.PythonVideoClient;
import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionOperations;

import java.util.Map;

/**
 * Public facade orchestrating video scene code generation, version management,
 * 0-token preview & style switching, VLM visual refinement, parallel batch generation,
 * and final MP4/SRT muxing. Delegates to focused package-private collaborators.
 */
@Service
public class VideoRenderOrchestrator {

    private final VideoPreviewAndStyleService previewService;
    private final VideoSettingsApplyService settingsApplyService;
    private final VideoSceneVersionService versionService;
    private final VideoSceneCodeService sceneCodeService;
    private final VideoSceneDirectTweakService directTweakService;
    private final VideoVlmRefineService vlmRefineService;
    private final VideoBatchAndExportService batchAndExportService;

    public VideoRenderOrchestrator(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPlanningService planningService
    ) {
        this.previewService = new VideoPreviewAndStyleService(repository, pythonVideoClient, support, planningService);
        this.settingsApplyService = new VideoSettingsApplyService(repository, pythonVideoClient, support, planningService, this.previewService);
        this.versionService = new VideoSceneVersionService(repository, support, this.previewService);
        this.sceneCodeService = new VideoSceneCodeService(repository, pythonVideoClient, support, this.previewService);
        this.directTweakService = new VideoSceneDirectTweakService(repository, pythonVideoClient, support, this.previewService);
        this.vlmRefineService = new VideoVlmRefineService(repository, pythonVideoClient, support, this.previewService);
        this.batchAndExportService = new VideoBatchAndExportService(
                repository,
                pythonVideoClient,
                support,
                this.sceneCodeService,
                this.previewService
        );
    }

    @Autowired(required = false)
    public void setTransactionOperations(TransactionOperations transactionOperations) {
        this.settingsApplyService.setTransactionOperations(transactionOperations);
    }

    @PreDestroy
    public void shutdown() {
        this.settingsApplyService.shutdown();
    }

    public Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        return sceneCodeService.regenerateSceneCode(userId, sceneId, body);
    }

    public Map<String, Object> rollbackSceneCode(long userId, String sceneId) {
        return versionService.rollbackSceneCode(userId, sceneId, Map.of());
    }

    public Map<String, Object> rollbackSceneCode(long userId, String sceneId, Map<String, Object> body) {
        return versionService.rollbackSceneCode(userId, sceneId, body);
    }

    public Map<String, Object> deleteSceneVersion(long userId, String sceneId, Map<String, Object> body) {
        return versionService.deleteSceneVersion(userId, sceneId, body);
    }

    public Map<String, Object> dismissSceneQcWarning(long userId, String sceneId) {
        return versionService.dismissSceneQcWarning(userId, sceneId);
    }

    public Map<String, Object> previewSceneOnly(long userId, String sceneId, Map<String, Object> body) {
        return previewService.previewSceneOnly(userId, sceneId, body);
    }

    public Map<String, Object> directTweakScene(long userId, String sceneId, Map<String, Object> body) {
        return directTweakService.directTweakScene(userId, sceneId, body);
    }

    public Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        return batchAndExportService.generateAllScenes(userId, projectId, body);
    }

    public Map<String, Object> buildFullPreview(long userId, String projectId) {
        return previewService.buildFullPreview(userId, projectId);
    }

    public Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
        return settingsApplyService.switchProjectStyle(userId, projectId, body);
    }

    public Map<String, Object> updateProjectSettings(long userId, String projectId, Map<String, Object> body) {
        return settingsApplyService.updateProjectSettings(userId, projectId, body);
    }

    public Map<String, Object> applyProjectSettings(long userId, String projectId, Map<String, Object> body) {
        return settingsApplyService.applyProjectSettings(userId, projectId, body);
    }

    public Map<String, Object> renderProject(long userId, String projectId, Map<String, Object> body) {
        return batchAndExportService.renderProject(userId, projectId, body);
    }

    public Map<String, Object> vlmRefineScene(long userId, String sceneId, Map<String, Object> body) {
        return vlmRefineService.vlmRefineScene(userId, sceneId, body);
    }
}
