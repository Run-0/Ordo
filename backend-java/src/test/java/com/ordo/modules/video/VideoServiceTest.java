package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonVideoClient;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.http.HttpStatus;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoServiceTest {

    private VideoRepository repository;
    private PythonVideoClient pythonVideoClient;
    private VideoProgressHub progressHub;
    private VideoExecutionSupport support;
    private VideoAssetService assetService;
    private VideoPlanningService planningService;
    private VideoRenderOrchestrator renderOrchestrator;

    @BeforeEach
    void setUp() {
        repository = mock(VideoRepository.class);
        pythonVideoClient = mock(PythonVideoClient.class);
        progressHub = new VideoProgressHub(new ObjectMapper(), null);
        OrdoProperties props = new OrdoProperties(
                "dev-internal-token",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        support = new VideoExecutionSupport(repository, progressHub, props);
        assetService = new VideoAssetService(repository, pythonVideoClient, support);
        planningService = new VideoPlanningService(repository, pythonVideoClient, support);
        renderOrchestrator = new VideoRenderOrchestrator(repository, pythonVideoClient, support, planningService);
    }

    @Test
    void createProjectRejectsMissingKnowledgeModeWith400() {
        assertThatThrownBy(() -> planningService.createProject(1L, Map.of("topic", "AI 视频架构")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException apiEx = (ApiException) ex;
                    assertThat(apiEx.getStatus()).isEqualTo(HttpStatus.BAD_REQUEST);
                    assertThat(apiEx.getCode()).isEqualTo("KNOWLEDGE_MODE_REQUIRED");
                });
    }

    @Test
    void createProjectInterceptsEmptyKnowledgeBaseWith422() {
        when(repository.countKnowledgeSources(1L)).thenReturn(0);
        assertThatThrownBy(() -> planningService.createProject(1L, Map.of(
                "topic", "基于我的知识库讲 RAG",
                "knowledgeMode", "KB"
        )))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException apiEx = (ApiException) ex;
                    assertThat(apiEx.getStatus()).isEqualTo(HttpStatus.UNPROCESSABLE_ENTITY);
                    assertThat(apiEx.getCode()).isEqualTo("EMPTY_KNOWLEDGE_BASE");
                });
    }

    @Test
    void createProjectRejectsUnsupportedFpsAndAspectRatio() {
        assertThatThrownBy(() -> planningService.createProject(1L, Map.of(
                "topic", "测试 120fps",
                "knowledgeMode", "NONE",
                "targetFps", 120
        )))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("30fps");

        assertThatThrownBy(() -> planningService.createProject(1L, Map.of(
                "topic", "测试异常画幅",
                "knowledgeMode", "NONE",
                "aspectRatio", "4:3"
        )))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("16:9");
    }

    @Test
    void sampleGateBlocksFullGenerationUntilFirstSampleApproved() {
        when(repository.findProject(1L, "vproj_v3")).thenReturn(Optional.of(Map.of(
                "id", "vproj_v3",
                "aspectRatio", "16:9",
                "audioMode", "cinema_sfx",
                "worldPreset", "nocturne",
                "sampleApproved", false
        )));
        when(repository.listScenes(1L, "vproj_v3")).thenReturn(List.of(
                Map.of("id", "vsc_1", "sceneOrder", 1, "codeContent", "export default { render() {} };", "previewClipUrl", "/api/video/media/u_1/p1.mp4"),
                Map.of("id", "vsc_2", "sceneOrder", 2, "codeContent", "")
        ));

        assertThatThrownBy(() -> renderOrchestrator.generateAllScenes(1L, "vproj_v3", Map.of("useLlm", false)))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException apiEx = (ApiException) ex;
                    assertThat(apiEx.getStatus()).isEqualTo(HttpStatus.CONFLICT);
                    assertThat(apiEx.getCode()).isEqualTo("SAMPLE_APPROVAL_REQUIRED");
                });

        Map<String, Object> approved = planningService.approveSample(1L, "vproj_v3");
        assertThat(approved.get("sampleApproved")).isEqualTo(true);
        verify(repository).updateProjectSampleApproved(1L, "vproj_v3", true);
    }

    @Test
    void importStyleCompilesAndPersistsRawPlusCompiled() {
        when(pythonVideoClient.compileStyle(anyMap(), anyString())).thenReturn(Map.of(
                "name", "极简杂志风",
                "compiledStyleMarkdown", "# Ordo Style Spec: 极简杂志风",
                "adaptNotes", List.of("已将 Three.js 转译为 Canvas 2D"),
                "meta", Map.of("accent", "#F59E0B", "defaultBpm", 120)
        ));
        when(repository.findStyleAccessible(eq(1L), anyString())).thenReturn(Optional.of(Map.of(
                "id", "style_custom1",
                "name", "极简杂志风",
                "compiledStyleMarkdown", "# Ordo Style Spec: 极简杂志风"
        )));

        Map<String, Object> out = assetService.importStyle(1L, Map.of(
                "name", "极简杂志风",
                "rawInput", "想要杂志感加一点 Three.js 纵深"
        ));
        assertThat(out.get("ok")).isEqualTo(true);
        verify(repository).insertStyle(
                anyString(), eq(1L), anyString(), eq("极简杂志风"),
                anyString(), eq("imported_md"), anyString(), anyString(), any(), anyMap()
        );
    }

    @Test
    void regenerateSceneCodePersistsQcWarnAndPreviewClip() {
        when(repository.findScene(1L, "vsc_1")).thenReturn(Optional.of(Map.of(
                "id", "vsc_1",
                "projectId", "vproj_1",
                "sceneOrder", 1,
                "durationSec", 4.0
        )));
        when(repository.findProject(1L, "vproj_1")).thenReturn(Optional.of(Map.of(
                "id", "vproj_1",
                "styleId", "style_builtin_swiss",
                "audioMode", "beat_sync",
                "burnSubtitles", true
        )));
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "# spec",
                "meta", Map.of("accent", "#F59E0B")
        )));
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenReturn(Map.of(
                "code", "export default { render() {} };",
                "status", "QC_WARN",
                "sfxEvents", List.of(),
                "qcReport", Map.of("level1", Map.of("passed", true)),
                "previewFrames", List.of("/api/video/media/u_1/kf_0.png"),
                "contactSheetUrl", "/api/video/media/u_1/contact_sheet.png",
                "blindContactSheetUrl", "/api/video/media/u_1/blind_contact_sheet.png",
                "previewClipUrl", "/api/video/media/u_1/preview_30fps.mp4"
        ));

        Map<String, Object> out = renderOrchestrator.regenerateSceneCode(1L, "vsc_1", Map.of("instruction", "换成天平对比"));
        assertThat(out.get("ok")).isEqualTo(true);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_1"), anyString(), any(), anyMap(), any(),
                eq("/api/video/media/u_1/contact_sheet.png"),
                eq("/api/video/media/u_1/blind_contact_sheet.png"),
                eq("/api/video/media/u_1/preview_30fps.mp4"), eq("QC_WARN"), any()
        );
        verify(repository).updateJobStatus(anyString(), eq("DONE"), eq(100), eq(""), anyMap());
    }

    @Test
    void mediaEndpointBlocksCrossTenantAccess() {
        assertThatThrownBy(() -> support.resolveAuthorizedMediaFile(1L, "u_2/projects/p1/output.mp4"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        assertThatThrownBy(() -> support.resolveAuthorizedMediaFile(1L, "u_1/../../etc/passwd"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        assertThatThrownBy(() -> support.resolveMediaFileWithAuthOrSignature(null, "u_1/projects/p1/output.mp4", null, null))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.UNAUTHORIZED));

        assertThatThrownBy(() -> support.resolveMediaFileWithAuthOrSignature(null, "u_1/projects/p1/output.mp4", 9999999999L, "bad-sig"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        String signed = support.signMediaUrl("/api/video/media/u_1/projects/p1/output.mp4");
        assertThat(signed).contains("?exp=").contains("&sig=");
    }

    @Test
    @SuppressWarnings("unchecked")
    void partialEditArchivesUpToFiveSnapshotsAndRollbackRestoresPreviousVersion() {
        List<Map<String, Object>> oldHistory = new ArrayList<>();
        for (int i = 5; i >= 1; i--) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("codeVersion", i);
            item.put("codeContent", "export default { /* v" + i + " */ };");
            item.put("previewClipUrl", "/api/video/media/u_1/v_" + i + "/preview_30fps.mp4");
            item.put("status", "CODE_READY");
            item.put("instruction", "ins-" + i);
            item.put("savedAt", "2026-12-19T10:00:0" + i + "Z");
            oldHistory.add(item);
        }
        Map<String, Object> currentScene = new LinkedHashMap<>();
        currentScene.put("id", "vsc_hist");
        currentScene.put("projectId", "vproj_hist");
        currentScene.put("sceneOrder", 1);
        currentScene.put("durationSec", 14.0);
        currentScene.put("codeVersion", 6);
        currentScene.put("codeContent", "export default { /* v6 */ };");
        currentScene.put("previewClipUrl", "/api/video/media/u_1/v_6/preview_30fps.mp4");
        currentScene.put("contactSheetUrl", "/api/video/media/u_1/v_6/contact_sheet.png");
        currentScene.put("blindContactSheetUrl", "/api/video/media/u_1/v_6/blind_contact_sheet.png");
        currentScene.put("previewFrames", List.of());
        currentScene.put("sfxEvents", List.of());
        currentScene.put("qcReport", Map.of());
        currentScene.put("status", "CODE_READY");
        currentScene.put("codeHistory", oldHistory);

        when(repository.findScene(1L, "vsc_hist")).thenReturn(Optional.of(currentScene));
        when(repository.findProject(1L, "vproj_hist")).thenReturn(Optional.of(Map.of(
                "id", "vproj_hist",
                "styleId", "style_builtin_swiss",
                "audioMode", "cinema_sfx",
                "burnSubtitles", false
        )));
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "",
                "meta", Map.of("accent", "#F59E0B")
        )));
        List<Map<String, Object>> sentPayloads = new ArrayList<>();
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            sentPayloads.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "code", "export default { /* v7 */ };",
                    "status", "CODE_READY",
                    "previewClipUrl", "/api/video/media/u_1/v_7/preview_30fps.mp4"
            );
        });

        renderOrchestrator.regenerateSceneCode(1L, "vsc_hist", Map.of(
                "instruction", "[3.5s-7.0s] 放大钢珠",
                "preserveExistingCode", true,
                "useLlm", false
        ));
        assertThat(sentPayloads.get(0).get("existingCode")).isEqualTo("export default { /* v6 */ };");

        ArgumentCaptor<List<?>> histCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_hist"), eq("export default { /* v7 */ };"),
                any(), anyMap(), any(), anyString(), anyString(), anyString(), eq("CODE_READY"), histCaptor.capture()
        );
        List<?> savedHist = histCaptor.getValue();
        assertThat(savedHist).hasSize(6);
        assertThat(((Map<?, ?>) savedHist.get(0)).get("codeVersion")).isEqualTo(6);
        assertThat(((Map<?, ?>) savedHist.get(5)).get("codeVersion")).isEqualTo(1);

        // Full rewrite skips existingCode in payload
        renderOrchestrator.regenerateSceneCode(1L, "vsc_hist", Map.of(
                "instruction", "整段重做",
                "preserveExistingCode", false,
                "useLlm", false
        ));
        assertThat(sentPayloads.get(1)).doesNotContainKey("existingCode");

        // Non-destructive rollback restores snapshot 0, archives active v6 at index 0, keeps remaining 4 (total 5), and records rejectedMemory (M-)
        currentScene.put("qcReport", Map.of("appliedInstruction", "[3.5s-7.0s] 放大钢珠"));
        Map<String, Object> rolledOut = renderOrchestrator.rollbackSceneCode(1L, "vsc_hist");
        assertThat(rolledOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> remainCaptor = ArgumentCaptor.forClass(List.class);
        ArgumentCaptor<Map<String, Object>> qcCaptor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_hist"), eq("export default { /* v5 */ };"),
                any(), qcCaptor.capture(), any(), eq(""), eq(""), eq("/api/video/media/u_1/v_5/preview_30fps.mp4"),
                eq("CODE_READY"), remainCaptor.capture()
        );
        assertThat(remainCaptor.getValue()).hasSize(5);
        assertThat(((Map<?, ?>) remainCaptor.getValue().get(0)).get("codeVersion")).isEqualTo(6);
        assertThat((List<?>) qcCaptor.getValue().get("rejectedMemory")).anySatisfy(
                item -> assertThat(String.valueOf(item)).contains("放大钢珠")
        );

        // Multi-version jump checkout to historyIndex=2 (v3) preserves v5/v4/v2/v1 AND archives v6 (total 5)
        Map<String, Object> jumpedOut = renderOrchestrator.rollbackSceneCode(1L, "vsc_hist", Map.of("historyIndex", 2));
        assertThat(jumpedOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> jumpCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_hist"), eq("export default { /* v3 */ };"),
                any(), anyMap(), any(), eq(""), eq(""), eq("/api/video/media/u_1/v_3/preview_30fps.mp4"),
                eq("CODE_READY"), jumpCaptor.capture()
        );
        assertThat(jumpCaptor.getValue()).hasSize(5);

        // Delete a historical version without touching active version or rejectedMemory
        Map<String, Object> delHistOut = renderOrchestrator.deleteSceneVersion(1L, "vsc_hist", Map.of("target", "history", "historyIndex", 1));
        assertThat(delHistOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> delHistCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeHistory(eq(1L), eq("vsc_hist"), delHistCaptor.capture());
        assertThat(delHistCaptor.getValue()).hasSize(4);

        // Delete current active version promotes history[0] and removes it from history
        Map<String, Object> delCurOut = renderOrchestrator.deleteSceneVersion(1L, "vsc_hist", Map.of("target", "current"));
        assertThat(delCurOut.get("ok")).isEqualTo(true);
        assertThat(delCurOut.get("deletedTarget")).isEqualTo("current");

        // Empty history throws 400 for both rollback and delete current
        Map<String, Object> emptyScene = new LinkedHashMap<>(currentScene);
        emptyScene.put("id", "vsc_empty_hist");
        emptyScene.put("codeHistory", List.of());
        when(repository.findScene(1L, "vsc_empty_hist")).thenReturn(Optional.of(emptyScene));
        assertThatThrownBy(() -> renderOrchestrator.rollbackSceneCode(1L, "vsc_empty_hist"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
        assertThatThrownBy(() -> renderOrchestrator.deleteSceneVersion(1L, "vsc_empty_hist", Map.of("target", "current")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
    }

    @Test
    void internalCallbackRejectsWrongToken() {
        assertThatThrownBy(() -> support.handleInternalCallback("wrong-token", "vjob_1", Map.of("status", "DONE")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.UNAUTHORIZED));

        Map<String, Object> ok = support.handleInternalCallback(
                "dev-internal-token",
                "vjob_1",
                Map.of("status", "RUNNING", "progress", 50, "message", "渲染中")
        );
        assertThat(ok.get("ok")).isEqualTo(true);
        verify(repository).updateJobStatus(eq("vjob_1"), eq("RUNNING"), eq(50), eq(""), anyMap());
    }

    @Test
    void switchProjectStyleRerendersActivePreviewZeroTokensAndAsyncRenderReturnsJobId() {
        when(repository.findProject(1L, "vproj_1")).thenReturn(Optional.of(Map.of(
                "id", "vproj_1",
                "styleId", "style_builtin_swiss",
                "audioMode", "beat_sync",
                "burnSubtitles", true,
                "targetFps", 60,
                "bgmId", "",
                "bgmBpm", 120,
                "bgmBeatOffsetMs", 0
        )));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of("accent", "#DC2626")
        )));
        when(repository.listScenes(1L, "vproj_1")).thenReturn(List.of(Map.of(
                "id", "vsc_1",
                "projectId", "vproj_1",
                "sceneOrder", 1,
                "durationSec", 3.0,
                "beats", List.of(0.0, 0.5),
                "codeContent", "export default { render() {} };"
        )));
        when(pythonVideoClient.previewSceneOnly(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewFrames", List.of("/api/video/media/u_1/kf_0.png"),
                "previewClipUrl", "/api/video/media/u_1/preview_30fps.mp4",
                "qcReport", Map.of("level1", Map.of("passed", true))
        ));

        Map<String, Object> sw = renderOrchestrator.switchProjectStyle(1L, "vproj_1", Map.of(
                "styleId", "style_builtin_paper",
                "previewSceneId", "vsc_1"
        ));
        assertThat(sw.get("ok")).isEqualTo(true);
        verify(repository).updateScenePreviewOnly(
                eq(1L), eq("vsc_1"), any(), eq(""), eq(""), eq("/api/video/media/u_1/preview_30fps.mp4"), anyMap()
        );

        Map<String, Object> asyncOut = renderOrchestrator.renderProject(1L, "vproj_1", Map.of("fps", 60, "async", true));
        assertThat(asyncOut.get("ok")).isEqualTo(true);
        assertThat(asyncOut.get("async")).isEqualTo(true);
        assertThat(String.valueOf(asyncOut.get("jobId"))).startsWith("vjob_");
    }

    @Test
    void buildFullPreviewStitches30fpsClipsAndReturnsSignedUrl() {
        when(repository.findProject(1L, "vproj_1")).thenReturn(Optional.of(Map.of(
                "id", "vproj_1",
                "audioMode", "beat_sync",
                "bgmId", "",
                "bgmBpm", 120,
                "bgmBeatOffsetMs", 0,
                "previewVideoUrl", "/api/video/media/u_1/projects/vproj_1/preview_full_30fps.mp4"
        )));
        when(repository.listScenes(1L, "vproj_1")).thenReturn(List.of(
                Map.of("id", "vsc_1", "sceneOrder", 1, "previewClipUrl", "/api/video/media/u_1/s1.mp4"),
                Map.of("id", "vsc_2", "sceneOrder", 2, "previewClipUrl", "/api/video/media/u_1/s2.mp4")
        ));
        when(pythonVideoClient.previewMuxProject(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewVideoUrl", "/api/video/media/u_1/projects/vproj_1/preview_full_30fps.mp4"
        ));

        Map<String, Object> out = renderOrchestrator.buildFullPreview(1L, "vproj_1");
        assertThat(out.get("ok")).isEqualTo(true);
        assertThat(String.valueOf(out.get("previewVideoUrl"))).contains("?exp=").contains("&sig=");
        verify(repository).updateProjectPreviewVideo(1L, "vproj_1", "/api/video/media/u_1/projects/vproj_1/preview_full_30fps.mp4");
    }

    @Test
    void batch3HardeningChecksSampleClipStatusFallbackWorldPresetAndWarnings() {
        // 1. approveSample requires previewClipUrl even if codeContent exists
        when(repository.findProject(1L, "vproj_no_clip")).thenReturn(Optional.of(Map.of(
                "id", "vproj_no_clip",
                "aspectRatio", "16:9"
        )));
        when(repository.listScenes(1L, "vproj_no_clip")).thenReturn(List.of(
                Map.of("id", "vsc_nc", "sceneOrder", 1, "codeContent", "export default { render() {} };", "previewClipUrl", "")
        ));
        assertThatThrownBy(() -> planningService.approveSample(1L, "vproj_no_clip"))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("尚未生成");

        // 2. regenerateSceneCode degrades unknown status to QC_WARN
        when(repository.findScene(1L, "vsc_unk")).thenReturn(Optional.of(Map.of(
                "id", "vsc_unk",
                "projectId", "vproj_unk",
                "sceneOrder", 1,
                "durationSec", 14.0
        )));
        when(repository.findProject(1L, "vproj_unk")).thenReturn(Optional.of(Map.of(
                "id", "vproj_unk",
                "worldPreset", "fable",
                "audioMode", "cinema_sfx",
                "burnSubtitles", false
        )));
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenReturn(Map.of(
                "code", "export default { render() {} };",
                "status", "UNKNOWN_NEW_STATE"
        ));
        renderOrchestrator.regenerateSceneCode(1L, "vsc_unk", Map.of("useLlm", false));
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_unk"), anyString(), any(), anyMap(), any(),
                anyString(), anyString(), anyString(), eq("QC_WARN"), any()
        );

        // 3. generateConcepts falls back to project.worldPreset when body omits it
        when(repository.findProject(1L, "vproj_fable")).thenReturn(Optional.of(Map.of(
                "id", "vproj_fable",
                "topic", "幸存者偏差",
                "knowledgeMode", "NONE",
                "worldPreset", "fable",
                "referenceText", ""
        )));
        when(pythonVideoClient.generateConcepts(anyMap(), anyString())).thenAnswer(inv -> {
            Map<String, Object> sent = inv.getArgument(0);
            assertThat(sent.get("worldPreset")).isEqualTo("fable");
            return Map.of("worldPreset", "fable", "conceptMetaphors", List.of());
        });
        planningService.generateConcepts(1L, "vproj_fable", Map.of("useLlm", false));

        // 4. updateScene returns timingWarning when refreshSceneTiming fails
        when(repository.findScene(1L, "vsc_tw")).thenReturn(Optional.of(Map.of(
                "id", "vsc_tw",
                "projectId", "vproj_tw",
                "badge", "PART 01",
                "keyword", "测试",
                "narration", "旧字幕",
                "visualIntent", "钉板",
                "beatCount", 8,
                "subtitles", List.of()
        )));
        when(repository.findProject(1L, "vproj_tw")).thenReturn(Optional.of(Map.of(
                "id", "vproj_tw",
                "audioMode", "cinema_sfx"
        )));
        when(pythonVideoClient.refreshSceneTiming(anyMap(), anyString()))
                .thenThrow(new RuntimeException("python down"));
        Map<String, Object> upd = planningService.updateScene(1L, "vsc_tw", Map.of(
                "subtitles", List.of(Map.of("startSec", 0.2, "endSec", 3.2, "text", "新字幕"))
        ));
        assertThat(upd).containsKey("timingWarning");
    }

    @Test
    void regenerateSceneCodeAsyncReturnsJobIdAndUpdatesDoneOrFailed() {
        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_async");
        scene.put("projectId", "vproj_async");
        scene.put("sceneOrder", 1);
        scene.put("durationSec", 14.0);
        scene.put("codeVersion", 1);
        scene.put("codeContent", "export default { render() {} };");
        scene.put("status", "CODE_READY");
        scene.put("codeHistory", List.of());

        when(repository.findScene(1L, "vsc_async")).thenReturn(Optional.of(scene));
        when(repository.findProject(1L, "vproj_async")).thenReturn(Optional.of(Map.of(
                "id", "vproj_async",
                "styleId", "style_builtin_swiss",
                "audioMode", "cinema_sfx",
                "burnSubtitles", false
        )));
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "",
                "meta", Map.of("accent", "#F59E0B")
        )));
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString()))
                .thenReturn(Map.of("code", "export default { /* v2 */ };", "status", "CODE_READY"))
                .thenThrow(new RuntimeException("上游模型限流 429"));

        Map<String, Object> okRes = renderOrchestrator.regenerateSceneCode(1L, "vsc_async", Map.of(
                "instruction", "[1.0s-3.0s] 调整亮度",
                "preserveExistingCode", true,
                "async", true,
                "useLlm", false
        ));
        assertThat(okRes.get("ok")).isEqualTo(true);
        assertThat(okRes.get("async")).isEqualTo(true);
        assertThat(okRes.get("sceneId")).isEqualTo("vsc_async");
        String okJobId = String.valueOf(okRes.get("jobId"));
        assertThat(okJobId).startsWith("vjob_");
        verify(repository, timeout(3000)).updateJobStatus(eq(okJobId), eq("DONE"), eq(100), eq(""), anyMap());

        Map<String, Object> failRes = renderOrchestrator.regenerateSceneCode(1L, "vsc_async", Map.of(
                "instruction", "整段重写",
                "preserveExistingCode", false,
                "async", true,
                "useLlm", false
        ));
        String failJobId = String.valueOf(failRes.get("jobId"));
        verify(repository, timeout(3000)).updateJobStatus(eq(failJobId), eq("FAILED"), eq(100), eq("上游模型限流 429"), anyMap());
    }

    @Test
    void vlmRefineRequiresConfiguredVlmAndCancelJobMarksCancelled() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_vlm");
        proj.put("topic", "微波炉加热原理");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("status", "STORYBOARD_READY");
        proj.put("factBundle", new LinkedHashMap<>(Map.of("visualBible", "暖纸碗与磁针")));
        proj.put("conceptMetaphors", List.of());

        Map<String, Object> sc = new LinkedHashMap<>();
        sc.put("id", "vsc_vlm");
        sc.put("projectId", "vproj_vlm");
        sc.put("sceneOrder", 1);
        sc.put("codeContent", "<!doctype html><html><body></body></html>");
        when(repository.findProject(1L, "vproj_vlm")).thenReturn(Optional.of(proj));
        when(repository.findScene(1L, "vsc_vlm")).thenReturn(Optional.of(sc));
        assertThatThrownBy(() -> renderOrchestrator.vlmRefineScene(1L, "vsc_vlm", Map.of()))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));

        // Cancel job verifies ownership and marks CANCELLED
        when(repository.findJob(1L, "vjob_cancel_1")).thenReturn(Optional.of(Map.of(
                "id", "vjob_cancel_1",
                "projectId", "vproj_vlm",
                "sceneId", "vsc_vlm",
                "status", "RUNNING"
        )));
        Map<String, Object> cancelRes = support.cancelJob(1L, "vjob_cancel_1");
        assertThat(cancelRes.get("ok")).isEqualTo(true);
        assertThat(cancelRes.get("cancelled")).isEqualTo(true);
        verify(repository).updateJobStatus(eq("vjob_cancel_1"), eq("CANCELLED"), eq(100), anyString(), anyMap());
    }

    @Test
    @SuppressWarnings("unchecked")
    void dualChannelMemoryExcludesAutoVlmDiagnosticsAndCapturesSubtitleBandPitfall() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_mem");
        proj.put("topic", "微波炉");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("audioMode", "cinema_sfx");
        proj.put("burnSubtitles", true);
        proj.put("factBundle", new LinkedHashMap<>());
        proj.put("conceptMetaphors", List.of());

        // History contains:
        // v1: normal manual tweak (MUST keep in M+)
        // v2: auto VLM refine with no user focus (MUST exclude from M+)
        // v3: legacy VLM refine string with "用户重点关注" + long machine audit (MUST keep ONLY user focus!)
        Map<String, Object> h3 = new LinkedHashMap<>();
        h3.put("codeVersion", 3);
        h3.put("instruction", "VLM精修: 【VLM 视觉导演看图精修指令】\n用户重点关注：小磁针一端正电荷一端负电荷\n视觉审片结论：必须放大至画布宽42-55%");
        h3.put("qcReport", Map.of());

        Map<String, Object> h2 = new LinkedHashMap<>();
        h2.put("codeVersion", 2);
        h2.put("instruction", "VLM精修: 视觉审片结论：把主体放大并重绘轮廓");
        h2.put("qcReport", Map.of("isAutoVlmRefine", true));

        Map<String, Object> h1 = new LinkedHashMap<>();
        h1.put("codeVersion", 1);
        h1.put("instruction", "[0.0s-3.5s] 米粒铺满整碗");
        h1.put("qcReport", Map.of());

        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_mem");
        scene.put("projectId", "vproj_mem");
        scene.put("sceneOrder", 1);
        scene.put("keyword", "磁针");
        scene.put("durationSec", 16.0);
        scene.put("codeVersion", 4);
        scene.put("codeContent", "export default { render(ctx) {} };");
        scene.put("codeHistory", List.of(h3, h2, h1));
        scene.put("qcReport", Map.of(
                "appliedInstruction", "VLM精修: 视觉审片结论：再次放大道具",
                "isAutoVlmRefine", true,
                "level1", Map.of("passed", false, "issues", List.of(
                        Map.of("code", "SUBTITLE_BAND_POLLUTION", "message", "严重沉底")
                ))
        ));

        when(repository.findProject(1L, "vproj_mem")).thenReturn(Optional.of(proj));
        when(repository.findScene(1L, "vsc_mem")).thenReturn(Optional.of(scene));
        when(repository.listScenes(1L, "vproj_mem")).thenReturn(List.of(scene));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of()
        )));

        List<Map<String, Object>> captured = new ArrayList<>();
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            captured.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "code", "export default { render(ctx) {} };",
                    "status", "CODE_READY",
                    "sfxEvents", List.of(),
                    "qcReport", Map.of("level1", Map.of("passed", true)),
                    "previewFrames", List.of()
            );
        });

        renderOrchestrator.regenerateSceneCode(1L, "vsc_mem", Map.of(
                "instruction", "[7.5s-11.0s] 镜头略微拉远",
                "preserveExistingCode", true,
                "useLlm", false
        ));

        assertThat(captured).hasSize(1);
        List<String> memPos = (List<String>) captured.get(0).get("editMemoryPositive");
        List<String> memNeg = (List<String>) captured.get(0).get("editMemoryNegative");
        assertThat(memPos).containsExactly(
                "v1: [0.0s-3.5s] 米粒铺满整碗",
                "v3: 小磁针一端正电荷一端负电荷"
        );
        assertThat(memPos).noneMatch(s -> s.contains("放大") || s.contains("视觉审片结论"));
        assertThat(memNeg).anyMatch(s -> s.contains("构图避坑") && s.contains("y=40..840"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void regenerateConceptsAvoidsPreviousExcludesLockedAndSupportsNonDestructiveHistorySwitch() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_c");
        proj.put("topic", "微波炉是怎么加热食物的");
        proj.put("knowledgeMode", "NONE");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("conceptMetaphors", List.of(
                Map.of("concept", "水分子极性", "everydayMetaphor", "白瓷碗与双色磁针", "visualAnchor", "红蓝小磁针"),
                Map.of("concept", "高频交替", "everydayMetaphor", "双摆节拍器", "visualAnchor", "铜摆臂")
        ));
        proj.put("factBundle", new LinkedHashMap<>(Map.of(
                "visualBible", "旧暖纸磁针主线",
                "oneLineThesis", "旧论点",
                "ahaMoment", "旧揭晓",
                "conceptVersion", 1
        )));

        when(repository.findProject(1L, "vproj_c")).thenReturn(Optional.of(proj));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "name", "寓言暖纸科普风"
        )));

        List<Map<String, Object>> sent = new ArrayList<>();
        when(pythonVideoClient.generateConcepts(anyMap(), anyString())).thenAnswer(inv -> {
            sent.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "worldPreset", "nocturne",
                    "oneLineThesis", "新论点",
                    "ahaMoment", "新揭晓",
                    "visualBible", "全新共振音叉主线",
                    "conceptMetaphors", List.of(
                            Map.of("concept", "高频交替", "everydayMetaphor", "双摆节拍器", "locked", true),
                            Map.of("concept", "共振升温", "everydayMetaphor", "黄铜共振音叉", "locked", false)
                    ),
                    "factBundle", Map.of()
            );
        });

        planningService.generateConcepts(1L, "vproj_c", Map.of(
                "knowledgeMode", "NONE",
                "worldPreset", "nocturne",
                "lockedMetaphors", List.of(Map.of("concept", "高频交替", "everydayMetaphor", "双摆节拍器")),
                "useLlm", false
        ));

        assertThat(sent).hasSize(1);
        assertThat(sent.get(0).get("worldPreset")).isEqualTo("nocturne");
        assertThat(sent.get(0).get("currentPlan")).isNull();
        assertThat(sent.get(0).get("regenerateAttempt")).isEqualTo(1);
        List<String> avoid = (List<String>) sent.get(0).get("avoidMetaphors");
        assertThat(avoid).anyMatch(s -> s.contains("白瓷碗与双色磁针"));
        // Locked metaphor MUST NOT be placed into avoidMetaphors!
        assertThat(avoid).noneMatch(s -> s.contains("双摆节拍器"));

        ArgumentCaptor<Map<String, Object>> fbCaptor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProjectConcepts(eq(1L), eq("vproj_c"), eq("nocturne"), any(), fbCaptor.capture(), eq("CONCEPTS_READY"));
        Map<String, Object> savedFb = fbCaptor.getValue();
        assertThat(savedFb.get("conceptVersion")).isEqualTo(2);
        List<Map<String, Object>> hist = (List<Map<String, Object>>) savedFb.get("conceptHistory");
        assertThat(hist).hasSize(1);
        assertThat(hist.get(0).get("version")).isEqualTo(1);

        // Simulate switching back to v1 non-destructively (archives v2 into history!)
        proj.put("worldPreset", "nocturne");
        proj.put("conceptMetaphors", List.of(Map.of("concept", "共振升温", "everydayMetaphor", "黄铜共振音叉")));
        proj.put("factBundle", savedFb);
        planningService.updateConcepts(1L, "vproj_c", Map.of("restoreHistoryIndex", 0));

        ArgumentCaptor<Map<String, Object>> restoredFbCaptor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProjectConcepts(eq(1L), eq("vproj_c"), eq("fable"), any(), restoredFbCaptor.capture(), eq("CONCEPTS_READY"));
        assertThat(restoredFbCaptor.getValue().get("conceptVersion")).isEqualTo(1);
        List<Map<String, Object>> swappedHist = (List<Map<String, Object>>) restoredFbCaptor.getValue().get("conceptHistory");
        assertThat(swappedHist).hasSize(1);
        assertThat(swappedHist.get(0).get("version")).isEqualTo(2);
    }

    @Test
    @SuppressWarnings("unchecked")
    void regenerateConceptsWithDirectionHintRefinesCurrentPlanAndPropagatesToStoryboard() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_emo");
        proj.put("topic", "前面明明没有出车祸为什么还会堵车");
        proj.put("knowledgeMode", "NONE");
        proj.put("worldPreset", "nocturne");
        proj.put("aspectRatio", "16:9");
        proj.put("audioMode", "cinema_sfx");
        proj.put("styleId", "");
        proj.put("conceptMetaphors", List.of(
                Map.of("concept", "开场悬念", "everydayMetaphor", "全屏反色巨字", "visualAnchor", "前方无事故"),
                Map.of("concept", "幽灵堵车", "everydayMetaphor", "俯视公路刹车波", "visualAnchor", "15辆小车亮红灯")
        ));
        proj.put("factBundle", new LinkedHashMap<>(Map.of(
                "visualBible", "深色高对比公路舞台",
                "oneLineThesis", "堵车不一定需要事故",
                "ahaMoment", "微刹会逐辆放大",
                "conceptVersion", 1
        )));

        when(repository.findProject(1L, "vproj_emo")).thenReturn(Optional.of(proj));

        List<Map<String, Object>> sentConcepts = new ArrayList<>();
        when(pythonVideoClient.generateConcepts(anyMap(), anyString())).thenAnswer(inv -> {
            sentConcepts.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "worldPreset", "nocturne",
                    "oneLineThesis", "从幽灵堵车看人与人之间的情绪传导",
                    "ahaMoment", "公路上的微刹和关系里的冷处理一样会逐级放大",
                    "visualBible", "从公路红尾灯过渡到人际信号波",
                    "conceptMetaphors", List.of(
                            Map.of("concept", "幽灵堵车", "everydayMetaphor", "俯视公路刹车波", "locked", false),
                            Map.of("concept", "情感升华", "everydayMetaphor", "两颗脉冲心跳波失步", "locked", false)
                    ),
                    "factBundle", Map.of()
            );
        });

        String hint = "最后通过没有车祸为什么能堵车这个观点上升到人与人之间的情感问题上进行升华";
        planningService.generateConcepts(1L, "vproj_emo", Map.of(
                "knowledgeMode", "NONE",
                "directionHint", hint,
                "currentPlan", Map.of(
                        "oneLineThesis", "手动微调后的论点",
                        "visualBible", "手动微调后的基调",
                        "conceptMetaphors", List.of(
                                Map.of("concept", "开场悬念（手改）", "everydayMetaphor", "全屏反色巨字", "visualAnchor", "前方无事故")
                        )
                ),
                "useLlm", false
        ));

        assertThat(sentConcepts).hasSize(1);
        assertThat(sentConcepts.get(0).get("directionHint")).isEqualTo(hint);
        assertThat(sentConcepts.get(0).get("avoidMetaphors")).isNull();
        Map<String, Object> sentPlan = (Map<String, Object>) sentConcepts.get(0).get("currentPlan");
        assertThat(sentPlan).isNotNull();
        assertThat(sentPlan.get("oneLineThesis")).isEqualTo("手动微调后的论点");
        List<Map<String, Object>> sentCards = (List<Map<String, Object>>) sentPlan.get("conceptMetaphors");
        assertThat(sentCards).hasSize(1);
        assertThat(sentCards.get(0).get("concept")).isEqualTo("开场悬念（手改）");

        ArgumentCaptor<Map<String, Object>> fbCaptor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProjectConcepts(eq(1L), eq("vproj_emo"), eq("nocturne"), any(), fbCaptor.capture(), eq("CONCEPTS_READY"));
        Map<String, Object> savedFb = fbCaptor.getValue();
        assertThat(savedFb.get("lastDirectionHint")).isEqualTo(hint);

        // Next step: generateStoryboard must propagate lastDirectionHint automatically
        proj.put("factBundle", savedFb);
        proj.put("conceptMetaphors", List.of(
                Map.of("concept", "幽灵堵车", "everydayMetaphor", "俯视公路刹车波"),
                Map.of("concept", "情感升华", "everydayMetaphor", "两颗脉冲心跳波失步")
        ));
        List<Map<String, Object>> sentSb = new ArrayList<>();
        when(pythonVideoClient.generateStoryboard(anyMap(), anyString())).thenAnswer(inv -> {
            sentSb.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of("scenes", List.of(), "factBundle", Map.of());
        });

        planningService.generateStoryboard(1L, "vproj_emo", Map.of("knowledgeMode", "NONE", "useLlm", false));
        assertThat(sentSb).hasSize(1);
        assertThat(sentSb.get(0).get("directionHint")).isEqualTo(hint);
    }

    @Test
    @SuppressWarnings("unchecked")
    void dismissSceneQcWarningMarksCodeReadyAndRecordsDismissFlag() {
        Map<String, Object> warnScene = new LinkedHashMap<>();
        warnScene.put("id", "vsc_warn_1");
        warnScene.put("projectId", "vproj_w");
        warnScene.put("status", "QC_WARN");
        warnScene.put("qcReport", new LinkedHashMap<>(Map.of("attempts", 2)));
        when(repository.findScene(1L, "vsc_warn_1")).thenReturn(Optional.of(warnScene));

        Map<String, Object> out = renderOrchestrator.dismissSceneQcWarning(1L, "vsc_warn_1");
        assertThat(out.get("ok")).isEqualTo(true);
        ArgumentCaptor<Map<String, Object>> qcCap = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateSceneQcStatus(eq(1L), eq("vsc_warn_1"), eq("CODE_READY"), qcCap.capture());
        assertThat(qcCap.getValue().get("qcDismissed")).isEqualTo(true);
    }

    @Test
    @SuppressWarnings("unchecked")
    void renderProjectAutoCodegenHonoursParentJobCancel() throws Exception {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_rc");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("targetFps", 30);
        proj.put("audioMode", "cinema_sfx");
        proj.put("burnSubtitles", true);
        proj.put("factBundle", Map.of());

        Map<String, Object> blankScene = new LinkedHashMap<>();
        blankScene.put("id", "vsc_rc_1");
        blankScene.put("projectId", "vproj_rc");
        blankScene.put("sceneOrder", 1);
        blankScene.put("codeContent", "");
        blankScene.put("durationSec", 10.0);

        when(repository.findProject(1L, "vproj_rc")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_rc")).thenReturn(List.of(blankScene));
        when(repository.findScene(1L, "vsc_rc_1")).thenReturn(Optional.of(blankScene));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "paper",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of()
        )));

        java.util.concurrent.CountDownLatch entered = new java.util.concurrent.CountDownLatch(1);
        java.util.concurrent.CountDownLatch cancelledLatch = new java.util.concurrent.CountDownLatch(1);
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            entered.countDown();
            try {
                Thread.sleep(5000L);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                throw new RuntimeException(ie);
            }
            return Map.of("code", "export default { render(){} }", "status", "CODE_READY");
        });
        org.mockito.Mockito.doAnswer(inv -> {
            if ("CANCELLED".equals(inv.getArgument(1))) {
                cancelledLatch.countDown();
            }
            return null;
        }).when(repository).updateJobStatus(anyString(), anyString(), anyInt(), anyString(), anyMap());

        Map<String, Object> started = renderOrchestrator.renderProject(1L, "vproj_rc", Map.of("fps", 30, "async", true));
        String jobId = String.valueOf(started.get("jobId"));
        when(repository.findJob(1L, jobId)).thenReturn(Optional.of(Map.of(
                "id", jobId,
                "projectId", "vproj_rc",
                "sceneId", "",
                "status", "RUNNING"
        )));

        assertThat(entered.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
        Map<String, Object> cancelRes = support.cancelJob(1L, jobId);
        assertThat(cancelRes.get("cancelled")).isEqualTo(true);
        assertThat(cancelledLatch.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
    }

    @Test
    @SuppressWarnings("unchecked")
    void generateAllScenesRunsTwoConcurrentlyWithOuterBatchLock() throws Exception {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_par");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("sampleApproved", true);
        proj.put("audioMode", "cinema_sfx");
        proj.put("burnSubtitles", true);
        proj.put("factBundle", Map.of());

        List<Map<String, Object>> scenes = new ArrayList<>();
        for (int i = 1; i <= 3; i++) {
            Map<String, Object> s = new LinkedHashMap<>();
            s.put("id", "vsc_par_" + i);
            s.put("projectId", "vproj_par");
            s.put("sceneOrder", i);
            s.put("codeContent", "");
            s.put("durationSec", 10.0);
            s.put("status", "TIMING_READY");
            scenes.add(s);
            when(repository.findScene(1L, "vsc_par_" + i)).thenReturn(Optional.of(s));
        }

        when(repository.findProject(1L, "vproj_par")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_par")).thenReturn(scenes);
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "paper",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of()
        )));

        com.ordo.modules.connection.service.ConnectionService mockConn = mock(com.ordo.modules.connection.service.ConnectionService.class);
        when(mockConn.resolveActiveLlmConfig(1L)).thenReturn(
                new com.ordo.modules.connection.service.ConnectionService.ResolvedLlmConfig(
                        "openai", "OpenAI", "https://api.example.com/v1", "gpt-4o-mini", "sk-test"
                )
        );
        com.ordo.guard.AiConcurrencyLockService mockLock = mock(com.ordo.guard.AiConcurrencyLockService.class);
        com.ordo.guard.AiConcurrencyLockService.LockHandle fakeHandle =
                new com.ordo.guard.AiConcurrencyLockService.LockHandle(1L, 1001L, "tok-batch", "2026-12-23T00:00:00Z");
        when(mockLock.tryAcquire(eq(1L), anyString(), eq("video"), anyLong(), anyMap())).thenReturn(fakeHandle);

        support.setConnectionService(mockConn);
        support.setLockService(mockLock);

        java.util.concurrent.atomic.AtomicInteger inFlight = new java.util.concurrent.atomic.AtomicInteger(0);
        java.util.concurrent.atomic.AtomicInteger maxObserved = new java.util.concurrent.atomic.AtomicInteger(0);
        java.util.concurrent.CountDownLatch twoInFlight = new java.util.concurrent.CountDownLatch(2);

        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            int cur = inFlight.incrementAndGet();
            maxObserved.accumulateAndGet(cur, Math::max);
            twoInFlight.countDown();
            try {
                twoInFlight.await(2, java.util.concurrent.TimeUnit.SECONDS);
                Thread.sleep(60L);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            } finally {
                inFlight.decrementAndGet();
            }
            return Map.of(
                    "code", "export default { render(){} }",
                    "status", "CODE_READY",
                    "qcReport", Map.of("passed", true),
                    "sfxEvents", List.of(),
                    "previewFrames", List.of(),
                    "contactSheetUrl", "",
                    "blindContactSheetUrl", "",
                    "previewClipUrl", ""
            );
        });

        try {
            Map<String, Object> res = renderOrchestrator.generateAllScenes(1L, "vproj_par", Map.of("useLlm", true));
            assertThat(res.get("generatedCount")).isEqualTo(3);
            assertThat(maxObserved.get()).isEqualTo(2);
            // Outer Redisson lock acquired ONCE for the whole batch and released cleanly!
            verify(mockLock, org.mockito.Mockito.times(1)).tryAcquire(eq(1L), anyString(), eq("video"), eq(1200L), anyMap());
            verify(mockLock, org.mockito.Mockito.times(1)).release(fakeHandle);
        } finally {
            support.setConnectionService(null);
            support.setLockService(null);
        }
    }

    @Test
    void findActiveJobIsTenantIsolatedAndRegistersLockCancelHook() throws Exception {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_hook");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "style_builtin_paper");
        proj.put("sampleApproved", true);
        proj.put("audioMode", "cinema_sfx");
        proj.put("burnSubtitles", true);
        proj.put("factBundle", Map.of());

        Map<String, Object> s1 = new LinkedHashMap<>();
        s1.put("id", "vsc_hook_1");
        s1.put("projectId", "vproj_hook");
        s1.put("sceneOrder", 1);
        s1.put("codeContent", "");
        s1.put("durationSec", 10.0);
        s1.put("status", "TIMING_READY");

        Map<String, Object> s2 = new LinkedHashMap<>(s1);
        s2.put("id", "vsc_hook_2");
        s2.put("sceneOrder", 2);

        when(repository.findProject(1L, "vproj_hook")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_hook")).thenReturn(List.of(s1, s2));
        when(repository.findScene(1L, "vsc_hook_1")).thenReturn(Optional.of(s1));
        when(repository.findScene(1L, "vsc_hook_2")).thenReturn(Optional.of(s2));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "paper",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of()
        )));

        com.ordo.modules.connection.service.ConnectionService mockConn = mock(com.ordo.modules.connection.service.ConnectionService.class);
        when(mockConn.resolveActiveLlmConfig(1L)).thenReturn(
                new com.ordo.modules.connection.service.ConnectionService.ResolvedLlmConfig(
                        "openai", "OpenAI", "https://api.example.com/v1", "gpt-4o-mini", "sk-test"
                )
        );
        com.ordo.guard.AiConcurrencyLockService mockLock = mock(com.ordo.guard.AiConcurrencyLockService.class);
        com.ordo.guard.AiConcurrencyLockService.LockHandle fakeHandle =
                new com.ordo.guard.AiConcurrencyLockService.LockHandle(1L, 1002L, "tok-hook", "2026-12-24T00:00:00Z");
        java.util.concurrent.atomic.AtomicReference<Runnable> cancelHookRef = new java.util.concurrent.atomic.AtomicReference<>();
        when(mockLock.tryAcquire(eq(1L), anyString(), eq("video"), eq(1200L), anyMap())).thenReturn(fakeHandle);
        org.mockito.Mockito.doAnswer(inv -> {
            cancelHookRef.set(inv.getArgument(1));
            return null;
        }).when(mockLock).registerCancelHook(eq(fakeHandle), any(Runnable.class));

        support.setConnectionService(mockConn);
        support.setLockService(mockLock);

        java.util.concurrent.CountDownLatch entered = new java.util.concurrent.CountDownLatch(1);
        java.util.concurrent.CountDownLatch interrupted = new java.util.concurrent.CountDownLatch(1);
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            entered.countDown();
            try {
                Thread.sleep(10_000L);
            } catch (InterruptedException ie) {
                interrupted.countDown();
                Thread.currentThread().interrupt();
            }
            return Map.of("code", "export default {}", "status", "CODE_READY", "qcReport", Map.of());
        });

        try {
            Map<String, Object> started = renderOrchestrator.generateAllScenes(1L, "vproj_hook", Map.of("useLlm", true, "async", true));
            String jobId = String.valueOf(started.get("jobId"));
            when(repository.findJob(1L, jobId)).thenReturn(Optional.of(Map.of(
                    "id", jobId,
                    "userId", 1L,
                    "projectId", "vproj_hook",
                    "sceneId", "",
                    "jobType", "GENERATE_ALL",
                    "status", "RUNNING",
                    "progress", 15,
                    "createdAt", "2026-12-24T04:00:00Z"
            )));

            assertThat(entered.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
            assertThat(cancelHookRef.get()).isNotNull();

            // Owner sees active job with Chinese taskLabel
            Map<String, Object> ownerActive = support.findActiveJob(1L);
            assertThat(ownerActive.get("ok")).isEqualTo(true);
            Map<String, Object> activeJob = (Map<String, Object>) ownerActive.get("activeJob");
            assertThat(activeJob).isNotNull();
            assertThat(activeJob.get("id")).isEqualTo(jobId);
            assertThat(activeJob.get("taskLabel")).isEqualTo("视频全片并发生成");

            // Another tenant cannot see user 1's job
            Map<String, Object> otherActive = support.findActiveJob(2L);
            assertThat(otherActive.get("ok")).isEqualTo(true);
            assertThat(otherActive.get("activeJob")).isNull();

            // Triggering the lock's cancel hook stops the video job cleanly without recursion
            cancelHookRef.get().run();
            assertThat(interrupted.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
            assertThat(support.findActiveJob(1L).get("activeJob")).isNull();
        } finally {
            support.setConnectionService(null);
            support.setLockService(null);
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void createAndGenerateSkipsAutoPropLibraryByDefaultAndForwardsContentTrack() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_mg");
        proj.put("topic", "9.9元咖啡怎么赚钱");
        proj.put("knowledgeMode", "NONE");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "style_builtin_swiss");
        proj.put("audioMode", "cinema_sfx");
        proj.put("burnSubtitles", true);
        proj.put("factBundle", Map.of("contentTrack", "business_data"));

        Map<String, Object> sc = new LinkedHashMap<>();
        sc.put("id", "vsc_mg_1");
        sc.put("projectId", "vproj_mg");
        sc.put("sceneOrder", 1);
        sc.put("codeContent", "");
        sc.put("durationSec", 18.0);
        sc.put("status", "TIMING_READY");

        when(repository.findProject(1L, "vproj_mg")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_mg")).thenReturn(List.of(sc));
        when(repository.findScene(1L, "vsc_mg_1")).thenReturn(Optional.of(sc));
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "# spec",
                "meta", Map.of()
        )));
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenReturn(Map.of(
                "code", "export default { render(){} }",
                "status", "CODE_READY",
                "qcReport", Map.of("passed", true)
        ));

        renderOrchestrator.regenerateSceneCode(1L, "vsc_mg_1", Map.of("useLlm", false));

        org.mockito.ArgumentCaptor<Map<String, Object>> cap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).generateSceneCode(cap.capture(), anyString());
        assertThat(cap.getValue().get("contentTrack")).isEqualTo("business_data");
    }

    @Test
    void createProjectDefaultsToCinemaSfxAndAutoContentTrackAndSupportsSilentOverrideExport() {
        when(repository.findProject(eq(1L), org.mockito.ArgumentMatchers.startsWith("vproj_"))).thenReturn(Optional.of(Map.of(
                "id", "vproj_def",
                "topic", "测试选题",
                "aspectRatio", "16:9",
                "worldPreset", "nocturne",
                "audioMode", "cinema_sfx",
                "bgmId", "",
                "bgmBpm", 120,
                "bgmBeatOffsetMs", 0,
                "targetFps", 60
        )));
        Map<String, Object> created = planningService.createProject(1L, Map.of(
                "topic", "测试选题",
                "knowledgeMode", "NONE",
                "visualMode", "simulation_stage",
                "directionHint", "偏案例叙事"
        ));
        org.mockito.ArgumentCaptor<Map<String, Object>> insertCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(repository).insertProject(insertCap.capture());
        assertThat(insertCap.getValue().get("audioMode")).isEqualTo("cinema_sfx");
        assertThat(insertCap.getValue().get("bgmId")).isEqualTo("");
        @SuppressWarnings("unchecked")
        Map<String, Object> fb = (Map<String, Object>) insertCap.getValue().get("factBundle");
        assertThat(fb.get("contentTrack")).isEqualTo("auto");
        assertThat(fb.get("visualMode")).isEqualTo("simulation_stage");
        assertThat(fb.get("directionHint")).isEqualTo("偏案例叙事");
        assertThat(created).isNotNull();

        Map<String, Object> silentProj = new LinkedHashMap<>();
        silentProj.put("id", "vproj_s1");
        silentProj.put("aspectRatio", "16:9");
        silentProj.put("worldPreset", "nocturne");
        silentProj.put("audioMode", "beat_sync");
        silentProj.put("bgmId", "pulse-minimal-120");
        silentProj.put("bgmBpm", 120);
        silentProj.put("bgmBeatOffsetMs", 0);
        silentProj.put("targetFps", 30);
        silentProj.put("burnSubtitles", false);

        Map<String, Object> sc = new LinkedHashMap<>();
        sc.put("id", "vsc_s1");
        sc.put("projectId", "vproj_s1");
        sc.put("sceneOrder", 1);
        sc.put("codeContent", "<!doctype html><html></html>");
        sc.put("renderedClipUrl", "/api/video/media/u_1/s1.mp4");
        sc.put("renderedFps", 30);
        sc.put("durationSec", 4.0);

        when(repository.findProject(1L, "vproj_s1")).thenReturn(Optional.of(silentProj));
        when(repository.listScenes(1L, "vproj_s1")).thenReturn(List.of(sc));
        when(pythonVideoClient.muxProject(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "outputVideoUrl", "/api/video/media/u_1/out_silent.mp4",
                "outputSrtUrl", "/api/video/media/u_1/out_silent.srt"
        ));

        renderOrchestrator.renderProject(1L, "vproj_s1", Map.of("fps", 30, "audioModeOverride", "silent"));
        org.mockito.ArgumentCaptor<Map<String, Object>> muxCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).muxProject(muxCap.capture(), anyString());
        assertThat(muxCap.getValue().get("audioMode")).isEqualTo("silent");
        assertThat(muxCap.getValue().get("bgmId")).isEqualTo("");

        // hideSubtitles + silent bypasses cached subtitled clip and never overwrites updateSceneRenderedClip
        when(pythonVideoClient.renderScene(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "renderedClipUrl", "/api/video/media/u_1/s1_nosub.mp4"
        ));
        renderOrchestrator.renderProject(1L, "vproj_s1", Map.of("fps", 30, "audioModeOverride", "silent", "hideSubtitles", true));
        org.mockito.ArgumentCaptor<Map<String, Object>> renderCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).renderScene(renderCap.capture(), anyString());
        assertThat(renderCap.getValue().get("hideSubtitles")).isEqualTo(true);
        verify(repository, org.mockito.Mockito.never()).updateSceneRenderedClip(eq(1L), eq("vsc_s1"), anyString(), eq(30));
    }

    @Test
    @SuppressWarnings("unchecked")
    void selectedCueIndicesAreWhitelistedAndForwardedForPartialEditAndVlmRefine() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_cue");
        proj.put("topic", "幽灵堵车");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "style_builtin_swiss");
        proj.put("audioMode", "cinema_sfx");
        proj.put("factBundle", new LinkedHashMap<>());
        proj.put("conceptMetaphors", List.of());

        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_cue");
        scene.put("projectId", "vproj_cue");
        scene.put("sceneOrder", 1);
        scene.put("keyword", "拥堵悖论");
        scene.put("durationSec", 16.0);
        scene.put("codeVersion", 4);
        scene.put("codeContent", "<!doctype html><html><body><!-- @ordo-cue-start:1 -->x<!-- @ordo-cue-end:1 --></body></html>");
        scene.put("subtitles", List.of(
                Map.of("startSec", 0.0, "endSec", 3.5, "text", "s0"),
                Map.of("startSec", 3.5, "endSec", 7.5, "text", "s1"),
                Map.of("startSec", 7.5, "endSec", 11.0, "text", "s2")
        ));
        scene.put("codeHistory", List.of());
        scene.put("qcReport", Map.of());

        when(repository.findProject(1L, "vproj_cue")).thenReturn(Optional.of(proj));
        when(repository.findScene(1L, "vsc_cue")).thenReturn(Optional.of(scene));
        when(repository.listScenes(1L, "vproj_cue")).thenReturn(List.of(scene));
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "# swiss",
                "meta", Map.of()
        )));

        List<Map<String, Object>> capturedGen = new ArrayList<>();
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            capturedGen.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "code", "<!doctype html><html></html>",
                    "status", "CODE_READY",
                    "sfxEvents", List.of(),
                    "qcReport", Map.of("level1", Map.of("passed", true)),
                    "previewFrames", List.of()
            );
        });

        // 1. Partial edit sanitizes duplicates, negative, out-of-range, and non-numeric values
        renderOrchestrator.regenerateSceneCode(1L, "vsc_cue", Map.of(
                "instruction", "仅修第2句",
                "preserveExistingCode", true,
                "selectedCueIndices", List.of(2, 1, -1, 99, 1, "bad"),
                "useLlm", false
        ));
        assertThat(capturedGen).hasSize(1);
        assertThat(capturedGen.get(0).get("selectedCueIndices")).isEqualTo(List.of(1, 2));

        // 2. Whole-scene regeneration (preserveExistingCode=false) MUST NOT forward selectedCueIndices
        renderOrchestrator.regenerateSceneCode(1L, "vsc_cue", Map.of(
                "instruction", "整段重画",
                "preserveExistingCode", false,
                "selectedCueIndices", List.of(1),
                "useLlm", false
        ));
        assertThat(capturedGen).hasSize(2);
        assertThat(capturedGen.get(1)).doesNotContainKey("selectedCueIndices");
    }

    @Test
    @SuppressWarnings("unchecked")
    void targetDurationSecWhitelistedAndConceptCountDrivesStoryboardSceneCount() {
        when(repository.findProject(eq(1L), anyString())).thenAnswer(inv -> Optional.of(Map.of(
                "id", inv.getArgument(1),
                "topic", "2分钟深度解说",
                "knowledgeMode", "NONE",
                "aspectRatio", "16:9",
                "worldPreset", "nocturne",
                "styleId", "",
                "audioMode", "cinema_sfx",
                "factBundle", Map.of("targetDurationSec", 120)
        )));

        planningService.createProject(1L, Map.of(
                "topic", "2分钟深度解说",
                "knowledgeMode", "NONE",
                "targetDurationSec", 120
        ));
        org.mockito.ArgumentCaptor<Map<String, Object>> createCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(repository, org.mockito.Mockito.atLeastOnce()).insertProject(createCap.capture());
        Map<String, Object> savedFb = (Map<String, Object>) createCap.getValue().get("factBundle");
        assertThat(savedFb.get("targetDurationSec")).isEqualTo(120);

        // Invalid duration falls back to 0 (auto)
        planningService.createProject(1L, Map.of(
                "topic", "非法时长兜底",
                "knowledgeMode", "NONE",
                "targetDurationSec", 999
        ));
        verify(repository, org.mockito.Mockito.atLeast(2)).insertProject(createCap.capture());
        Map<String, Object> fallbackFb = (Map<String, Object>) createCap.getValue().get("factBundle");
        assertThat(fallbackFb.get("targetDurationSec")).isEqualTo(0);

        // Storyboard follows conceptMetaphors count (6 cards -> sceneCount=6) when sceneCount not overridden,
        // sends 0 when skipConcepts with empty metaphors, and clamps out-of-range sceneCount=99 to 10.
        List<Map<String, Object>> sixCards = new ArrayList<>();
        for (int i = 1; i <= 6; i++) {
            sixCards.add(Map.of("concept", "段落" + i, "everydayMetaphor", "演法" + i));
        }
        Map<String, Object> projWithSix = new LinkedHashMap<>();
        projWithSix.put("id", "vproj_dur6");
        projWithSix.put("topic", "2分钟深度解说");
        projWithSix.put("knowledgeMode", "NONE");
        projWithSix.put("aspectRatio", "16:9");
        projWithSix.put("worldPreset", "nocturne");
        projWithSix.put("styleId", "");
        projWithSix.put("audioMode", "cinema_sfx");
        projWithSix.put("factBundle", new LinkedHashMap<>(Map.of("targetDurationSec", 120)));
        projWithSix.put("conceptMetaphors", sixCards);

        when(repository.findProject(1L, "vproj_dur6")).thenReturn(Optional.of(projWithSix));
        when(repository.listScenes(1L, "vproj_dur6")).thenReturn(List.of());
        List<Map<String, Object>> capturedSb = new ArrayList<>();
        when(pythonVideoClient.generateStoryboard(anyMap(), anyString())).thenAnswer(inv -> {
            capturedSb.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of("scenes", List.of(), "factBundle", Map.of(), "worldPreset", "nocturne");
        });

        planningService.generateStoryboard(1L, "vproj_dur6", Map.of("knowledgeMode", "NONE", "useLlm", false));
        assertThat(capturedSb.get(0).get("sceneCount")).isEqualTo(6);
        assertThat(capturedSb.get(0).get("targetDurationSec")).isEqualTo(120);

        planningService.generateStoryboard(1L, "vproj_dur6", Map.of(
                "knowledgeMode", "NONE",
                "conceptMetaphors", List.of(),
                "skipConcepts", true,
                "targetDurationSec", 180,
                "useLlm", false
        ));
        assertThat(capturedSb.get(1).get("sceneCount")).isEqualTo(0);
        assertThat(capturedSb.get(1).get("targetDurationSec")).isEqualTo(180);

        planningService.generateStoryboard(1L, "vproj_dur6", Map.of(
                "knowledgeMode", "NONE",
                "sceneCount", 99,
                "useLlm", false
        ));
        assertThat(capturedSb.get(2).get("sceneCount")).isEqualTo(10);
    }

    @Test
    @SuppressWarnings("unchecked")
    void extendedShotRecipesAreWhitelistedAndPersistedOnSceneUpdate() {
        when(repository.findProject(eq(1L), anyString())).thenAnswer(inv -> Optional.of(Map.of(
                "id", inv.getArgument(1),
                "topic", "RAG 流水线原理",
                "audioMode", "cinema_sfx",
                "styleId", "style_builtin_swiss",
                "factBundle", Map.of("visualMode", "architecture_flow")
        )));
        planningService.createProject(1L, Map.of(
                "topic", "RAG 流水线原理",
                "knowledgeMode", "NONE",
                "visualMode", "architecture_flow"
        ));
        org.mockito.ArgumentCaptor<Map<String, Object>> projCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(repository, org.mockito.Mockito.atLeastOnce()).insertProject(projCap.capture());
        Map<String, Object> savedFb = (Map<String, Object>) projCap.getValue().get("factBundle");
        assertThat(savedFb.get("visualMode")).isEqualTo("architecture_flow");

        Map<String, Object> sc = new LinkedHashMap<>();
        sc.put("id", "vsc_recipe_1");
        sc.put("projectId", "vproj_recipe");
        sc.put("sceneOrder", 1);
        sc.put("badge", "第 1 段");
        sc.put("keyword", "架构图");
        sc.put("narration", "架构讲解");
        sc.put("visualIntent", "拓扑流");
        sc.put("drawMode", "architecture_flow");
        sc.put("beatCount", 32);
        sc.put("durationSec", 16.0);
        sc.put("subtitles", List.of());
        when(repository.findScene(1L, "vsc_recipe_1")).thenReturn(Optional.of(sc));

        // 1. Valid extended recipe drawMode is saved cleanly
        planningService.updateScene(1L, "vsc_recipe_1", Map.of(
                "keyword", "坐标系推演",
                "drawMode", "geometry_proof"
        ));
        verify(repository).updateSceneEditableFields(
                eq(1L),
                eq("vsc_recipe_1"),
                eq("第 1 段"),
                eq("坐标系推演"),
                eq("架构讲解"),
                eq("拓扑流"),
                eq("geometry_proof"),
                eq(32),
                anyList(),
                anyList()
        );

        // 2. Invalid drawMode is ignored and preserves existing drawMode
        planningService.updateScene(1L, "vsc_recipe_1", Map.of(
                "keyword", "非法画法忽略",
                "drawMode", "not_a_real_recipe"
        ));
        verify(repository).updateSceneEditableFields(
                eq(1L),
                eq("vsc_recipe_1"),
                eq("第 1 段"),
                eq("非法画法忽略"),
                eq("架构讲解"),
                eq("拓扑流"),
                eq("architecture_flow"),
                eq(32),
                anyList(),
                anyList()
        );

        // 3. regenerateSceneCode forwards extended scene drawMode ("code_terminal") to Python
        sc.put("drawMode", "code_terminal");
        when(repository.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "",
                "meta", Map.of("accent", "#10B981")
        )));
        List<Map<String, Object>> capturedGen = new ArrayList<>();
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenAnswer(inv -> {
            capturedGen.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of("code", "<!doctype html><html><body></body></html>", "status", "CODE_READY");
        });
        renderOrchestrator.regenerateSceneCode(1L, "vsc_recipe_1", Map.of("useLlm", false));
        assertThat(capturedGen).hasSize(1);
        assertThat(capturedGen.get(0).get("visualMode")).isEqualTo("code_terminal");
    }

    @Test
    @SuppressWarnings("unchecked")
    void auditFixesGuardrailsDraftRedrawSilentExportAndMetadataPreservation() {
        // 1. P0 Guardrail: useLlm=false + vlmProviderId/vlmModel MUST still acquire lock, preDeduct/settle budget, and log usage
        com.ordo.modules.connection.service.ConnectionService connSvc = org.mockito.Mockito.mock(com.ordo.modules.connection.service.ConnectionService.class);
        com.ordo.modules.connection.service.ConnectionRepository connRepo = org.mockito.Mockito.mock(com.ordo.modules.connection.service.ConnectionRepository.class);
        com.ordo.guard.AiConcurrencyLockService lockSvc = org.mockito.Mockito.mock(com.ordo.guard.AiConcurrencyLockService.class);
        com.ordo.guard.AiDailyBudgetService budgetSvc = org.mockito.Mockito.mock(com.ordo.guard.AiDailyBudgetService.class);
        support.setConnectionService(connSvc);
        support.setConnectionRepository(connRepo);
        support.setLockService(lockSvc);
        support.setBudgetService(budgetSvc);

        when(connSvc.resolveProviderCredential(1L, "vlm_prov")).thenReturn(
                new com.ordo.modules.connection.service.ConnectionService.ResolvedProviderCredential(
                        "vlm_prov", "VisionProv", "https://api.example.com/v1", "sk-secret", false, List.of("gpt-4o"), "default", "none"
                )
        );
        com.ordo.guard.AiConcurrencyLockService.LockHandle handle = org.mockito.Mockito.mock(com.ordo.guard.AiConcurrencyLockService.LockHandle.class);
        when(lockSvc.tryAcquire(eq(1L), anyString(), eq("video"), eq(930L), anyMap())).thenReturn(handle);
        when(budgetSvc.currentDbDayKey()).thenReturn("2026-12-25");
        when(connRepo.getOrCreateGuardSettings(1L)).thenReturn(
                new com.ordo.modules.connection.service.ConnectionRepository.GuardSettingsRow(
                        java.math.BigDecimal.valueOf(5.0), java.math.BigDecimal.valueOf(5.0), "Asia/Shanghai"
                )
        );
        when(connRepo.getTodaySpentCny(1L, "2026-12-25")).thenReturn(java.math.BigDecimal.ZERO);
        com.ordo.guard.AiDailyBudgetService.BudgetReservation reservation =
                new com.ordo.guard.AiDailyBudgetService.BudgetReservation(1L, "k", "2026-12-25", 100L);
        when(budgetSvc.preDeductForDay(eq(1L), any(), eq("2026-12-25"), any())).thenReturn(reservation);

        Map<String, Object> vlmScene = new LinkedHashMap<>();
        vlmScene.put("id", "vsc_vlm_guard");
        vlmScene.put("projectId", "vproj_vlm_guard");
        vlmScene.put("sceneOrder", 1);
        vlmScene.put("codeContent", "<!doctype html><html><body></body></html>");
        vlmScene.put("codeVersion", 1);
        vlmScene.put("status", "CODE_READY");
        vlmScene.put("drawMode", "simulation_stage");
        vlmScene.put("subtitles", List.of());
        when(repository.findScene(1L, "vsc_vlm_guard")).thenReturn(Optional.of(vlmScene));
        when(repository.findProject(1L, "vproj_vlm_guard")).thenReturn(Optional.of(Map.of(
                "id", "vproj_vlm_guard",
                "audioMode", "cinema_sfx",
                "aspectRatio", "16:9",
                "worldPreset", "nocturne",
                "factBundle", Map.of()
        )));
        when(repository.listScenes(1L, "vproj_vlm_guard")).thenReturn(List.of(vlmScene));
        when(pythonVideoClient.vlmRefineScene(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "refined", false,
                "vlmAudit", Map.of("passed", true),
                "usageRecords", List.of(Map.of("provider", "vlm_prov", "model", "gpt-4o", "status", "success", "estimatedCny", 0.05))
        ));

        renderOrchestrator.vlmRefineScene(1L, "vsc_vlm_guard", Map.of(
                "useLlm", false,
                "vlmProviderId", "vlm_prov",
                "vlmModel", "gpt-4o"
        ));
        verify(lockSvc).tryAcquire(eq(1L), eq("视频VLM看图精修"), eq("video"), eq(930L), anyMap());
        verify(budgetSvc).preDeductForDay(eq(1L), any(), eq("2026-12-25"), any());
        verify(budgetSvc).settle(eq(reservation), any());
        verify(connRepo).insertUsageLog(eq(1L), anyString(), eq("2026-12-25"), eq("vlm_prov"), eq("gpt-4o"), eq("success"), anyInt(), anyInt(), anyInt(), any(), any(), anyString(), anyString(), any(), any());
        verify(lockSvc).release(handle);

        // Reset optional guards for deterministic tests below
        support.setConnectionService(null);
        support.setConnectionRepository(null);
        support.setLockService(null);
        support.setBudgetService(null);

        // 2. Edited DRAFT scene with existing codeContent is auto-redrawn by generateAllScenes(force=false)
        Map<String, Object> draftEditedScene = new LinkedHashMap<>();
        draftEditedScene.put("id", "vsc_draft_1");
        draftEditedScene.put("projectId", "vproj_draft");
        draftEditedScene.put("sceneOrder", 1);
        draftEditedScene.put("codeContent", "<!doctype html><html><body>old</body></html>");
        draftEditedScene.put("status", "DRAFT");
        draftEditedScene.put("drawMode", "code_terminal");
        draftEditedScene.put("subtitles", List.of());
        when(repository.findProject(1L, "vproj_draft")).thenReturn(Optional.of(Map.of(
                "id", "vproj_draft",
                "audioMode", "cinema_sfx",
                "aspectRatio", "16:9",
                "worldPreset", "nocturne",
                "factBundle", Map.of()
        )));
        when(repository.listScenes(1L, "vproj_draft")).thenReturn(List.of(draftEditedScene));
        when(repository.findScene(1L, "vsc_draft_1")).thenReturn(Optional.of(draftEditedScene));
        when(pythonVideoClient.generateSceneCode(anyMap(), anyString())).thenReturn(Map.of(
                "code", "<!doctype html><html><body>new</body></html>",
                "status", "CODE_READY"
        ));
        Map<String, Object> genAllOut = renderOrchestrator.generateAllScenes(1L, "vproj_draft", Map.of("useLlm", false, "force", false));
        assertThat(genAllOut.get("generatedCount")).isEqualTo(1);

        // 3. generateStoryboard preserves existing conceptHistory/conceptVersion/oneLineThesis/ahaMoment in factBundle
        Map<String, Object> oldHist = Map.of("version", 1, "oneLineThesis", "旧论点");
        when(repository.findProject(1L, "vproj_hist")).thenReturn(Optional.of(Map.of(
                "id", "vproj_hist",
                "topic", "测试保留历史",
                "knowledgeMode", "NONE",
                "audioMode", "cinema_sfx",
                "worldPreset", "nocturne",
                "conceptMetaphors", List.of(Map.of("concept", "A")),
                "factBundle", Map.of(
                        "conceptVersion", 2,
                        "conceptHistory", List.of(oldHist),
                        "oneLineThesis", "保留论点",
                        "ahaMoment", "保留高光",
                        "lastDirectionHint", "偏案例"
                )
        )));
        when(pythonVideoClient.generateStoryboard(anyMap(), anyString())).thenReturn(Map.of(
                "scenes", List.of(Map.of("keyword", "段1", "durationSec", 14.0)),
                "factBundle", Map.of("facts", List.of())
        ));
        planningService.generateStoryboard(1L, "vproj_hist", Map.of("useLlm", false));
        org.mockito.ArgumentCaptor<Map<String, Object>> fbCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProjectConcepts(eq(1L), eq("vproj_hist"), anyString(), anyList(), fbCap.capture(), eq("STORYBOARD_READY"));
        assertThat(fbCap.getValue().get("conceptVersion")).isEqualTo(2);
        assertThat(fbCap.getValue().get("oneLineThesis")).isEqualTo("保留论点");
        assertThat(fbCap.getValue().get("ahaMoment")).isEqualTo("保留高光");
        assertThat((List<?>) fbCap.getValue().get("conceptHistory")).hasSize(1);

        // 4. Silent/no-subtitle export sends silentExport=true and NEVER overwrites canonical project output_video_url
        Map<String, Object> readyScene = new LinkedHashMap<>();
        readyScene.put("id", "vsc_sil_1");
        readyScene.put("projectId", "vproj_sil");
        readyScene.put("sceneOrder", 1);
        readyScene.put("codeContent", "<!doctype html><html><body>ok</body></html>");
        readyScene.put("status", "CODE_READY");
        readyScene.put("durationSec", 12.0);
        readyScene.put("renderedClipUrl", "/api/video/media/u_1/clip.mp4");
        readyScene.put("renderedFps", 30);
        when(repository.findProject(1L, "vproj_sil")).thenReturn(Optional.of(Map.of(
                "id", "vproj_sil",
                "audioMode", "cinema_sfx",
                "targetFps", 30,
                "aspectRatio", "16:9",
                "worldPreset", "nocturne",
                "outputVideoUrl", "/api/video/media/u_1/projects/vproj_sil/output.mp4"
        )));
        when(repository.listScenes(1L, "vproj_sil")).thenReturn(List.of(readyScene));
        when(pythonVideoClient.renderScene(anyMap(), anyString())).thenReturn(Map.of(
                "renderedClipUrl", "/api/video/media/u_1/projects/vproj_sil/scenes/vsc_sil_1/clip_30fps_nosub.mp4"
        ));
        List<Map<String, Object>> muxPayloads = new ArrayList<>();
        when(pythonVideoClient.muxProject(anyMap(), anyString())).thenAnswer(inv -> {
            muxPayloads.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of(
                    "outputVideoUrl", "/api/video/media/u_1/projects/vproj_sil/output_silent.mp4",
                    "outputSrtUrl", "/api/video/media/u_1/projects/vproj_sil/output_silent.srt"
            );
        });
        Map<String, Object> silOut = renderOrchestrator.renderProject(1L, "vproj_sil", Map.of(
                "fps", 30,
                "audioModeOverride", "silent",
                "hideSubtitles", true
        ));
        assertThat(muxPayloads).hasSize(1);
        assertThat(muxPayloads.get(0).get("silentExport")).isEqualTo(true);
        assertThat(silOut.get("silentExport")).isEqualTo(true);
        verify(repository, org.mockito.Mockito.never()).updateProjectOutput(eq(1L), eq("vproj_sil"), anyString(), anyString(), anyString());

        // 5. updateScene truncates >64-char keyword and forwards existing durationSec to avoid +0.6s drift
        String longKw = "超长标题".repeat(25); // 100 chars > VARCHAR(64)
        Map<String, Object> kwScene = new LinkedHashMap<>();
        kwScene.put("id", "vsc_kw");
        kwScene.put("projectId", "vproj_sil");
        kwScene.put("badge", "PART 01");
        kwScene.put("keyword", "原标题");
        kwScene.put("narration", "原旁白");
        kwScene.put("visualIntent", "原意图");
        kwScene.put("drawMode", "simulation_stage");
        kwScene.put("beatCount", 24);
        kwScene.put("durationSec", 15.0);
        kwScene.put("subtitles", List.of());
        when(repository.findScene(1L, "vsc_kw")).thenReturn(Optional.of(kwScene));
        List<Map<String, Object>> timingReqs = new ArrayList<>();
        when(pythonVideoClient.refreshSceneTiming(anyMap(), anyString())).thenAnswer(inv -> {
            timingReqs.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of("ok", true, "beatCount", 30, "audioDurationMs", 15000, "beats", List.of(), "audioWords", List.of());
        });
        planningService.updateScene(1L, "vsc_kw", Map.of(
                "keyword", longKw,
                "subtitles", List.of(Map.of("startSec", 0.0, "endSec", 15.0, "text", "新句"))
        ));
        verify(repository).updateSceneEditableFields(
                eq(1L), eq("vsc_kw"), eq("PART 01"), eq(longKw.substring(0, 64)), anyString(), anyString(), anyString(), anyInt(), anyList(), anyList()
        );
        assertThat(timingReqs).hasSize(1);
        assertThat(timingReqs.get(0).get("durationSec")).isEqualTo(15.0);
        verify(repository).updateSceneTiming(eq(1L), eq("vsc_kw"), eq(30), anyList(), anyString(), eq(15000), anyList(), anyList());
    }

    @Test
    void p1GuardsBadge32SyncRuntimeFailureAndPreviewVideoUrlPropagation() {
        // 1. BUG-01: badge > 32 chars is truncated to 32 (matching video_scenes.badge VARCHAR(32))
        String longBadge = "徽章标签".repeat(12); // 48 chars
        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_b32");
        scene.put("projectId", "vproj_p1");
        scene.put("badge", "PART 01");
        scene.put("keyword", "标题");
        scene.put("narration", "旁白");
        scene.put("visualIntent", "意图");
        scene.put("drawMode", "simulation_stage");
        scene.put("beatCount", 24);
        scene.put("durationSec", 12.0);
        scene.put("subtitles", List.of());
        scene.put("codeContent", "<div>ok</div>");
        scene.put("status", "CODE_READY");
        scene.put("previewClipUrl", "/api/video/media/u_1/projects/vproj_p1/scenes/vsc_b32/preview_30fps.mp4");
        when(repository.findScene(1L, "vsc_b32")).thenReturn(Optional.of(scene));
        planningService.updateScene(1L, "vsc_b32", Map.of("badge", longBadge));
        verify(repository).updateSceneEditableFields(
                eq(1L), eq("vsc_b32"), eq(longBadge.substring(0, 32)), eq("标题"), anyString(), anyString(), anyString(), anyInt(), anyList(), anyList()
        );

        // 2. BUG-09: previewSceneOnly returns signed previewVideoUrl after auto-stitch
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_p1");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "");
        proj.put("audioMode", "cinema_sfx");
        proj.put("targetFps", 30);
        when(repository.findProject(1L, "vproj_p1")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_p1")).thenReturn(List.of(scene));
        when(pythonVideoClient.previewSceneOnly(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewFrames", List.of(),
                "contactSheetUrl", "/api/video/media/u_1/projects/vproj_p1/scenes/vsc_b32/contact_sheet.png",
                "blindContactSheetUrl", "",
                "previewClipUrl", "/api/video/media/u_1/projects/vproj_p1/scenes/vsc_b32/preview_30fps.mp4",
                "qcReport", Map.of("level1", Map.of("passed", true))
        ));
        when(pythonVideoClient.previewMuxProject(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewVideoUrl", "/api/video/media/u_1/projects/vproj_p1/preview_full_30fps.mp4"
        ));
        Map<String, Object> prevOut = renderOrchestrator.previewSceneOnly(1L, "vsc_b32", Map.of("previewFps", 30));
        assertThat(String.valueOf(prevOut.get("previewVideoUrl"))).contains("preview_full_30fps.mp4");

        // 3. BUG-05: sync renderProject marks job FAILED when an unexpected RuntimeException occurs
        when(pythonVideoClient.renderScene(anyMap(), anyString())).thenThrow(new IllegalStateException("unexpected runtime crash"));
        org.assertj.core.api.Assertions.assertThatThrownBy(() ->
                renderOrchestrator.renderProject(1L, "vproj_p1", Map.of("fps", 30, "async", false))
        ).isInstanceOf(IllegalStateException.class);
        verify(repository).updateJobStatus(anyString(), eq("FAILED"), eq(100), eq("unexpected runtime crash"), anyMap());
    }

    @Test
    @SuppressWarnings("unchecked")
    void p2p3GuardsStyleUrlSigningPrevSummaryVlmFastFailCleanupAndCacheBuster() throws Exception {
        // 1. BUG-21: updateStyle returns signed preview URLs
        Map<String, Object> existingStyle = new LinkedHashMap<>();
        existingStyle.put("id", "style_u1");
        existingStyle.put("userId", 1L);
        existingStyle.put("name", "旧风格");
        existingStyle.put("compiledStyleMarkdown", "# 旧");
        existingStyle.put("meta", Map.of(
                "previewFrameUrl", "/api/video/media/u_1/styles/style_u1/preview.png",
                "previewClipUrl", "/api/video/media/u_1/styles/style_u1/preview.mp4"
        ));
        when(repository.findStyleAccessible(1L, "style_u1")).thenReturn(Optional.of(existingStyle));
        when(repository.updateUserStyle(eq(1L), eq("style_u1"), anyString(), anyString(), anyMap())).thenReturn(1);
        Map<String, Object> updOut = assetService.updateStyle(1L, "style_u1", Map.of("name", "新风格"));
        Map<String, Object> updMeta = (Map<String, Object>) ((Map<String, Object>) updOut.get("style")).get("meta");
        assertThat(String.valueOf(updMeta.get("previewFrameUrl"))).contains("?exp=").contains("&sig=").contains("&v=");

        // 2. BUG-22.1: vlmRefineScene forwards prevSceneSummary from scene 1
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_p2");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "");
        proj.put("audioMode", "cinema_sfx");
        proj.put("targetFps", 30);
        proj.put("sampleApproved", true);
        Map<String, Object> sc1 = new LinkedHashMap<>();
        sc1.put("id", "vsc_1");
        sc1.put("projectId", "vproj_p2");
        sc1.put("sceneOrder", 1);
        sc1.put("keyword", "第一段前情");
        sc1.put("visualIntent", "蓝色脉冲舞台");
        sc1.put("codeContent", "<div>s1</div>");
        Map<String, Object> sc2 = new LinkedHashMap<>();
        sc2.put("id", "vsc_2");
        sc2.put("projectId", "vproj_p2");
        sc2.put("sceneOrder", 2);
        sc2.put("keyword", "第二段");
        sc2.put("visualIntent", "指数曲线");
        sc2.put("codeContent", "<div>s2</div>");
        when(repository.findProject(1L, "vproj_p2")).thenReturn(Optional.of(proj));
        when(repository.findScene(1L, "vsc_2")).thenReturn(Optional.of(sc2));
        when(repository.listScenes(1L, "vproj_p2")).thenReturn(List.of(sc1, sc2));
        com.ordo.modules.connection.service.ConnectionService connSvc = mock(com.ordo.modules.connection.service.ConnectionService.class);
        support.setConnectionService(connSvc);
        when(connSvc.resolveProviderCredential(1L, "prov_vlm")).thenReturn(
                new com.ordo.modules.connection.service.ConnectionService.ResolvedProviderCredential(
                        "prov_vlm", "VLM", "https://vlm.example/v1", "sk-vlm", false, List.of("vlm-1"), "default", "none"
                )
        );
        List<Map<String, Object>> vlmPayloads = new ArrayList<>();
        when(pythonVideoClient.vlmRefineScene(anyMap(), anyString())).thenAnswer(inv -> {
            vlmPayloads.add(new LinkedHashMap<>(inv.getArgument(0)));
            return Map.of("ok", true, "refined", false, "vlmAudit", Map.of("passed", true));
        });
        renderOrchestrator.vlmRefineScene(1L, "vsc_2", Map.of("vlmProviderId", "prov_vlm", "vlmModel", "vlm-1", "useLlm", false));
        assertThat(vlmPayloads).hasSize(1);
        assertThat(String.valueOf(vlmPayloads.get(0).get("prevSceneSummary"))).contains("第一段前情").contains("蓝色脉冲舞台");

        // 3. BUG-22.2: generateAllScenes validates VLM config before insertJob (fail-fast 400)
        when(connSvc.resolveProviderCredential(1L, "bad_vlm"))
                .thenThrow(ApiException.badRequest("视觉模型不存在"));
        assertThatThrownBy(() -> renderOrchestrator.generateAllScenes(1L, "vproj_p2", Map.of(
                "async", true, "vlmProviderId", "bad_vlm", "vlmModel", "missing-model"
        ))).isInstanceOf(ApiException.class);
        verify(repository, org.mockito.Mockito.never()).insertJob(anyString(), eq(1L), eq("vproj_p2"), any(), eq("GENERATE_ALL"), anyInt());
        support.setConnectionService(null);

        // 4. BUG-22.3 + BUG-24: boundary-checked media cleanup & mtime cache-buster
        java.nio.file.Path tmpRoot = java.nio.file.Files.createTempDirectory("ordo-p2-media-");
        try {
            java.nio.file.Path projDir = tmpRoot.resolve("u_1").resolve("projects").resolve("vproj_del");
            java.nio.file.Files.createDirectories(projDir);
            java.nio.file.Path clip = projDir.resolve("output.mp4");
            java.nio.file.Files.writeString(clip, "v1");
            String v1 = VideoMediaFileHelper.resolveVersionParam(tmpRoot, "u_1/projects/vproj_del/output.mp4");
            java.nio.file.Files.writeString(clip, "v2-longer-content");
            String v2 = VideoMediaFileHelper.resolveVersionParam(tmpRoot, "u_1/projects/vproj_del/output.mp4");
            assertThat(v1).startsWith("&v=").isNotEqualTo(v2);

            VideoMediaFileHelper.deleteProjectMediaQuietly(tmpRoot, 1L, "vproj_del");
            assertThat(java.nio.file.Files.exists(projDir)).isFalse();
        } finally {
            java.nio.file.Files.walk(tmpRoot).sorted(java.util.Comparator.reverseOrder()).forEach(p -> {
                try { java.nio.file.Files.deleteIfExists(p); } catch (Exception ignored) {}
            });
        }
    }
}
