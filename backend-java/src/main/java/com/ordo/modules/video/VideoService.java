package com.ordo.modules.video;

import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.nio.file.Path;
import java.util.Map;

/**
 * Thin delegating facade over {@link VideoAssetService}, {@link VideoPlanningService},
 * {@link VideoRenderOrchestrator}, and {@link VideoExecutionSupport}.
 * Preserves full backward compatibility for existing callers and unit tests while keeping
 * implementation responsibilities cleanly separated across focused services.
 */
@Service
public class VideoService {

    private final VideoAssetService assetService;
    private final VideoPlanningService planningService;
    private final VideoRenderOrchestrator renderOrchestrator;
    private final VideoExecutionSupport support;

    @Autowired
    public VideoService(
            VideoAssetService assetService,
            VideoPlanningService planningService,
            VideoRenderOrchestrator renderOrchestrator,
            VideoExecutionSupport support
    ) {
        this.assetService = assetService;
        this.planningService = planningService;
        this.renderOrchestrator = renderOrchestrator;
        this.support = support;
    }

    /**
     * Standalone constructor for unit tests wiring mocks directly without a Spring context.
     */
    public VideoService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoProgressHub progressHub,
            OrdoProperties properties
    ) {
        this.support = new VideoExecutionSupport(repository, progressHub, properties);
        this.assetService = new VideoAssetService(repository, pythonVideoClient, this.support);
        this.planningService = new VideoPlanningService(repository, pythonVideoClient, this.support);
        this.renderOrchestrator = new VideoRenderOrchestrator(repository, pythonVideoClient, this.support, this.planningService);
    }

    public void shutdownExecutor() {
        support.shutdownExecutor();
    }

    public void setConnectionService(ConnectionService connectionService) {
        support.setConnectionService(connectionService);
    }

    public void setConnectionRepository(ConnectionRepository connectionRepository) {
        support.setConnectionRepository(connectionRepository);
    }

    public void setLockService(AiConcurrencyLockService lockService) {
        support.setLockService(lockService);
    }

    public void setBudgetService(AiDailyBudgetService budgetService) {
        support.setBudgetService(budgetService);
    }

    // ---- Assets (Styles & BGM) ----

    public Map<String, Object> listStyles(long userId) {
        return assetService.listStyles(userId);
    }

    public Map<String, Object> listBgmCatalog(long userId) {
        return assetService.listBgmCatalog(userId);
    }

    public Map<String, Object> previewBgm(long userId, String bgmId) {
        return assetService.previewBgm(userId, bgmId);
    }

    public Map<String, Object> uploadBgm(long userId, MultipartFile file, String customName, Integer bpmOverride, Integer offsetOverride) {
        return assetService.uploadBgm(userId, file, customName, bpmOverride, offsetOverride);
    }

    public Map<String, Object> deleteBgm(long userId, String bgmId) {
        return assetService.deleteBgm(userId, bgmId);
    }

    public Map<String, Object> importStyle(long userId, Map<String, Object> body) {
        return assetService.importStyle(userId, body);
    }

    public Map<String, Object> updateStyle(long userId, String styleId, Map<String, Object> body) {
        return assetService.updateStyle(userId, styleId, body);
    }

    public Map<String, Object> previewStyle(long userId, String styleId) {
        return assetService.previewStyle(userId, styleId);
    }

    public Map<String, Object> deleteStyle(long userId, String styleId) {
        return assetService.deleteStyle(userId, styleId);
    }

    // ---- Planning (Projects, Concepts, Storyboard, Script) ----

    public Map<String, Object> listProjects(long userId) {
        return planningService.listProjects(userId);
    }

    public Map<String, Object> getProjectDetail(long userId, String projectId) {
        return planningService.getProjectDetail(userId, projectId);
    }

    public Map<String, Object> createProject(long userId, Map<String, Object> body) {
        return planningService.createProject(userId, body);
    }

    public Map<String, Object> deleteProject(long userId, String projectId) {
        return planningService.deleteProject(userId, projectId);
    }

    public Map<String, Object> generateConcepts(long userId, String projectId, Map<String, Object> body) {
        return planningService.generateConcepts(userId, projectId, body);
    }

    public Map<String, Object> updateConcepts(long userId, String projectId, Map<String, Object> body) {
        return planningService.updateConcepts(userId, projectId, body);
    }

    public Map<String, Object> approveSample(long userId, String projectId) {
        return planningService.approveSample(userId, projectId);
    }

    public Map<String, Object> generateStoryboard(long userId, String projectId, Map<String, Object> body) {
        return planningService.generateStoryboard(userId, projectId, body);
    }

    public Map<String, Object> updateScene(long userId, String sceneId, Map<String, Object> body) {
        return planningService.updateScene(userId, sceneId, body);
    }

    // ---- Render & Scene Code Orchestration ----

    public Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.regenerateSceneCode(userId, sceneId, body);
    }

    public Map<String, Object> rollbackSceneCode(long userId, String sceneId) {
        return renderOrchestrator.rollbackSceneCode(userId, sceneId);
    }

    public Map<String, Object> rollbackSceneCode(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.rollbackSceneCode(userId, sceneId, body);
    }

    public Map<String, Object> deleteSceneVersion(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.deleteSceneVersion(userId, sceneId, body);
    }

    public Map<String, Object> dismissSceneQcWarning(long userId, String sceneId) {
        return renderOrchestrator.dismissSceneQcWarning(userId, sceneId);
    }

    public Map<String, Object> previewSceneOnly(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.previewSceneOnly(userId, sceneId, body);
    }

    public Map<String, Object> directTweakScene(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.directTweakScene(userId, sceneId, body);
    }

    public Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        return renderOrchestrator.generateAllScenes(userId, projectId, body);
    }

    public Map<String, Object> buildFullPreview(long userId, String projectId) {
        return renderOrchestrator.buildFullPreview(userId, projectId);
    }

    public Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
        return renderOrchestrator.switchProjectStyle(userId, projectId, body);
    }

    public Map<String, Object> updateProjectSettings(long userId, String projectId, Map<String, Object> body) {
        return renderOrchestrator.updateProjectSettings(userId, projectId, body);
    }

    public Map<String, Object> applyProjectSettings(long userId, String projectId, Map<String, Object> body) {
        return renderOrchestrator.applyProjectSettings(userId, projectId, body);
    }

    public Map<String, Object> renderProject(long userId, String projectId, Map<String, Object> body) {
        return renderOrchestrator.renderProject(userId, projectId, body);
    }

    public Map<String, Object> vlmRefineScene(long userId, String sceneId, Map<String, Object> body) {
        return renderOrchestrator.vlmRefineScene(userId, sceneId, body);
    }

    // ---- Jobs, Callbacks & Media Access ----

    public Map<String, Object> getJobSnapshot(long userId, String jobId) {
        return support.getJobSnapshot(userId, jobId);
    }

    public Map<String, Object> findActiveJob(long userId) {
        return support.findActiveJob(userId);
    }

    public Map<String, Object> handleInternalCallback(String providedToken, String jobId, Map<String, Object> body) {
        return support.handleInternalCallback(providedToken, jobId, body);
    }

    public Path resolveAuthorizedMediaFile(long userId, String relativeKey) {
        return support.resolveAuthorizedMediaFile(userId, relativeKey);
    }

    public Path resolveMediaFileWithAuthOrSignature(Long authenticatedUserId, String relativeKey, Long exp, String sig) {
        return support.resolveMediaFileWithAuthOrSignature(authenticatedUserId, relativeKey, exp, sig);
    }

    public String signMediaUrl(String rawUrl) {
        return support.signMediaUrl(rawUrl);
    }

    public Map<String, Object> cancelJob(long userId, String jobId) {
        return support.cancelJob(userId, jobId);
    }
}
