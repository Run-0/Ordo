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
    private VideoService service;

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
        service = new VideoService(repository, pythonVideoClient, progressHub, props);
    }

    @Test
    void createProjectRejectsMissingKnowledgeModeWith400() {
        assertThatThrownBy(() -> service.createProject(1L, Map.of("topic", "AI 视频架构")))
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
        assertThatThrownBy(() -> service.createProject(1L, Map.of(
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
        assertThatThrownBy(() -> service.createProject(1L, Map.of(
                "topic", "测试 120fps",
                "knowledgeMode", "NONE",
                "targetFps", 120
        )))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("30fps");

        assertThatThrownBy(() -> service.createProject(1L, Map.of(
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

        assertThatThrownBy(() -> service.generateAllScenes(1L, "vproj_v3", Map.of("useLlm", false)))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException apiEx = (ApiException) ex;
                    assertThat(apiEx.getStatus()).isEqualTo(HttpStatus.CONFLICT);
                    assertThat(apiEx.getCode()).isEqualTo("SAMPLE_APPROVAL_REQUIRED");
                });

        Map<String, Object> approved = service.approveSample(1L, "vproj_v3");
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

        Map<String, Object> out = service.importStyle(1L, Map.of(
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

        Map<String, Object> out = service.regenerateSceneCode(1L, "vsc_1", Map.of("instruction", "换成天平对比"));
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
        assertThatThrownBy(() -> service.resolveAuthorizedMediaFile(1L, "u_2/projects/p1/output.mp4"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        assertThatThrownBy(() -> service.resolveAuthorizedMediaFile(1L, "u_1/../../etc/passwd"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        assertThatThrownBy(() -> service.resolveMediaFileWithAuthOrSignature(null, "u_1/projects/p1/output.mp4", null, null))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.UNAUTHORIZED));

        assertThatThrownBy(() -> service.resolveMediaFileWithAuthOrSignature(null, "u_1/projects/p1/output.mp4", 9999999999L, "bad-sig"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.FORBIDDEN));

        String signed = service.signMediaUrl("/api/video/media/u_1/projects/p1/output.mp4");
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

        service.regenerateSceneCode(1L, "vsc_hist", Map.of(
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
        service.regenerateSceneCode(1L, "vsc_hist", Map.of(
                "instruction", "整段重做",
                "preserveExistingCode", false,
                "useLlm", false
        ));
        assertThat(sentPayloads.get(1)).doesNotContainKey("existingCode");

        // Non-destructive rollback restores snapshot 0, archives active v6 at index 0, keeps remaining 4 (total 5), and records rejectedMemory (M-)
        currentScene.put("qcReport", Map.of("appliedInstruction", "[3.5s-7.0s] 放大钢珠"));
        Map<String, Object> rolledOut = service.rollbackSceneCode(1L, "vsc_hist");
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
        Map<String, Object> jumpedOut = service.rollbackSceneCode(1L, "vsc_hist", Map.of("historyIndex", 2));
        assertThat(jumpedOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> jumpCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_hist"), eq("export default { /* v3 */ };"),
                any(), anyMap(), any(), eq(""), eq(""), eq("/api/video/media/u_1/v_3/preview_30fps.mp4"),
                eq("CODE_READY"), jumpCaptor.capture()
        );
        assertThat(jumpCaptor.getValue()).hasSize(5);

        // Delete a historical version without touching active version or rejectedMemory
        Map<String, Object> delHistOut = service.deleteSceneVersion(1L, "vsc_hist", Map.of("target", "history", "historyIndex", 1));
        assertThat(delHistOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> delHistCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeHistory(eq(1L), eq("vsc_hist"), delHistCaptor.capture());
        assertThat(delHistCaptor.getValue()).hasSize(4);

        // Delete current active version promotes history[0] and removes it from history
        Map<String, Object> delCurOut = service.deleteSceneVersion(1L, "vsc_hist", Map.of("target", "current"));
        assertThat(delCurOut.get("ok")).isEqualTo(true);
        assertThat(delCurOut.get("deletedTarget")).isEqualTo("current");

        // Empty history throws 400 for both rollback and delete current
        Map<String, Object> emptyScene = new LinkedHashMap<>(currentScene);
        emptyScene.put("id", "vsc_empty_hist");
        emptyScene.put("codeHistory", List.of());
        when(repository.findScene(1L, "vsc_empty_hist")).thenReturn(Optional.of(emptyScene));
        assertThatThrownBy(() -> service.rollbackSceneCode(1L, "vsc_empty_hist"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
        assertThatThrownBy(() -> service.deleteSceneVersion(1L, "vsc_empty_hist", Map.of("target", "current")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
    }

    @Test
    void internalCallbackRejectsWrongToken() {
        assertThatThrownBy(() -> service.handleInternalCallback("wrong-token", "vjob_1", Map.of("status", "DONE")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.UNAUTHORIZED));

        Map<String, Object> ok = service.handleInternalCallback(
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

        Map<String, Object> sw = service.switchProjectStyle(1L, "vproj_1", Map.of(
                "styleId", "style_builtin_paper",
                "previewSceneId", "vsc_1"
        ));
        assertThat(sw.get("ok")).isEqualTo(true);
        verify(repository).updateScenePreviewOnly(
                eq(1L), eq("vsc_1"), any(), eq(""), eq(""), eq("/api/video/media/u_1/preview_30fps.mp4"), anyMap()
        );

        Map<String, Object> asyncOut = service.renderProject(1L, "vproj_1", Map.of("fps", 60, "async", true));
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

        Map<String, Object> out = service.buildFullPreview(1L, "vproj_1");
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
        assertThatThrownBy(() -> service.approveSample(1L, "vproj_no_clip"))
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
        service.regenerateSceneCode(1L, "vsc_unk", Map.of("useLlm", false));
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
        service.generateConcepts(1L, "vproj_fable", Map.of("useLlm", false));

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
        Map<String, Object> upd = service.updateScene(1L, "vsc_tw", Map.of(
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

        Map<String, Object> okRes = service.regenerateSceneCode(1L, "vsc_async", Map.of(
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

        Map<String, Object> failRes = service.regenerateSceneCode(1L, "vsc_async", Map.of(
                "instruction", "整段重写",
                "preserveExistingCode", false,
                "async", true,
                "useLlm", false
        ));
        String failJobId = String.valueOf(failRes.get("jobId"));
        verify(repository, timeout(3000)).updateJobStatus(eq(failJobId), eq("FAILED"), eq(100), eq("上游模型限流 429"), anyMap());
    }

    @Test
    void propLibraryPersistsInFactBundleAndVlmRefineRequiresConfiguredVlm() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_props");
        proj.put("topic", "微波炉加热原理");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("status", "STORYBOARD_READY");
        proj.put("factBundle", new LinkedHashMap<>(Map.of("visualBible", "暖纸碗与磁针")));
        proj.put("conceptMetaphors", List.of(Map.of("concept", "容器", "everydayMetaphor", "白瓷碗")));

        when(repository.findProject(1L, "vproj_props")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_props")).thenReturn(List.of());
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of("accent", "#DC2626")
        )));
        when(pythonVideoClient.generatePropLibrary(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "code", "export default { drawBowl(ctx, x, y, s) {} };",
                "manifest", List.of(Map.of("name", "drawBowl", "label", "白瓷碗", "params", "heat")),
                "sheetUrl", "/api/video/media/u_1/projects/vproj_props/props/sheet_1.png"
        ));

        Map<String, Object> propOut = service.regenerateProjectProps(1L, "vproj_props", Map.of(
                "instruction", "把碗口画圆润一点",
                "useLlm", false
        ));
        assertThat(propOut.get("ok")).isEqualTo(true);
        @SuppressWarnings("unchecked")
        Map<String, Object> summary = (Map<String, Object>) propOut.get("propLibrary");
        assertThat(summary.get("ready")).isEqualTo(true);
        assertThat(summary.get("propCount")).isEqualTo(1);
        assertThat(String.valueOf(summary.get("sheetUrl"))).contains("?exp=").contains("&sig=");
        verify(repository).updateProjectFactsAndStatus(eq(1L), eq("vproj_props"), anyMap(), eq("STORYBOARD_READY"));

        // VLM refine without configured VLM fails fast with 400
        Map<String, Object> sc = new LinkedHashMap<>();
        sc.put("id", "vsc_vlm");
        sc.put("projectId", "vproj_props");
        sc.put("sceneOrder", 1);
        sc.put("codeContent", "export default { render() {} };");
        when(repository.findScene(1L, "vsc_vlm")).thenReturn(Optional.of(sc));
        assertThatThrownBy(() -> service.vlmRefineScene(1L, "vsc_vlm", Map.of()))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
    }

    @Test
    @SuppressWarnings("unchecked")
    void propRegenSmartSyncsLinkedScenesReportsUnlinkedAndCancelJobMarksCancelled() {
        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_sync");
        proj.put("topic", "微波炉");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "fable");
        proj.put("styleId", "style_builtin_paper");
        proj.put("status", "STORYBOARD_READY");
        proj.put("factBundle", new LinkedHashMap<>());
        proj.put("conceptMetaphors", List.of());

        Map<String, Object> linkedScene = new LinkedHashMap<>();
        linkedScene.put("id", "vsc_linked");
        linkedScene.put("projectId", "vproj_sync");
        linkedScene.put("sceneOrder", 1);
        linkedScene.put("keyword", "第一段");
        linkedScene.put("durationSec", 14.0);
        linkedScene.put("codeContent", "export default { render(ctx, t, lib) { lib.props.drawBowl(ctx, 960, 480, 320); } };");

        Map<String, Object> legacyScene = new LinkedHashMap<>();
        legacyScene.put("id", "vsc_legacy");
        legacyScene.put("projectId", "vproj_sync");
        legacyScene.put("sceneOrder", 2);
        legacyScene.put("keyword", "老段落");
        legacyScene.put("durationSec", 14.0);
        legacyScene.put("codeContent", "export default { render(ctx) { ctx.fillRect(0, 0, 100, 100); } };");

        when(repository.findProject(1L, "vproj_sync")).thenReturn(Optional.of(proj));
        when(repository.listScenes(1L, "vproj_sync")).thenReturn(List.of(linkedScene, legacyScene));
        when(repository.findScene(1L, "vsc_linked")).thenReturn(Optional.of(linkedScene));
        when(repository.findStyleAccessible(1L, "style_builtin_paper")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_paper",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "# paper",
                "meta", Map.of("accent", "#DC2626")
        )));
        when(pythonVideoClient.generatePropLibrary(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "code", "export default { drawBowl(ctx, x, y, s) {} };",
                "manifest", List.of(Map.of("name", "drawBowl", "label", "白瓷碗", "params", "heat")),
                "sheetUrl", "/api/video/media/u_1/projects/vproj_sync/props/sheet.png"
        ));
        when(pythonVideoClient.previewSceneOnly(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewFrames", List.of("/api/video/media/u_1/kf0.png"),
                "previewClipUrl", "/api/video/media/u_1/vsc_linked_30fps.mp4",
                "qcReport", Map.of("level1", Map.of("passed", true))
        ));

        Map<String, Object> res = service.regenerateProjectProps(1L, "vproj_sync", Map.of("useLlm", false));
        assertThat((List<String>) res.get("autoRefreshedSceneIds")).containsExactly("vsc_linked");
        List<Map<String, Object>> unlinked = (List<Map<String, Object>>) res.get("unlinkedScenes");
        assertThat(unlinked).hasSize(1);
        assertThat(unlinked.get(0).get("sceneId")).isEqualTo("vsc_legacy");
        verify(repository).updateScenePreviewOnly(eq(1L), eq("vsc_linked"), any(), eq(""), eq(""), eq("/api/video/media/u_1/vsc_linked_30fps.mp4"), anyMap());

        // Cancel job verifies ownership and marks CANCELLED
        when(repository.findJob(1L, "vjob_cancel_1")).thenReturn(Optional.of(Map.of(
                "id", "vjob_cancel_1",
                "projectId", "vproj_sync",
                "sceneId", "vsc_linked",
                "status", "RUNNING"
        )));
        Map<String, Object> cancelRes = service.cancelJob(1L, "vjob_cancel_1");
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

        service.regenerateSceneCode(1L, "vsc_mem", Map.of(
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

        service.generateConcepts(1L, "vproj_c", Map.of(
                "knowledgeMode", "NONE",
                "worldPreset", "nocturne",
                "directionHint", "不要磁针，换成声学共振道具",
                "lockedMetaphors", List.of(Map.of("concept", "高频交替", "everydayMetaphor", "双摆节拍器")),
                "useLlm", false
        ));

        assertThat(sent).hasSize(1);
        assertThat(sent.get(0).get("worldPreset")).isEqualTo("nocturne");
        assertThat(sent.get(0).get("directionHint")).isEqualTo("不要磁针，换成声学共振道具");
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
        service.updateConcepts(1L, "vproj_c", Map.of("restoreHistoryIndex", 0));

        ArgumentCaptor<Map<String, Object>> restoredFbCaptor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProjectConcepts(eq(1L), eq("vproj_c"), eq("fable"), any(), restoredFbCaptor.capture(), eq("CONCEPTS_READY"));
        assertThat(restoredFbCaptor.getValue().get("conceptVersion")).isEqualTo(1);
        List<Map<String, Object>> swappedHist = (List<Map<String, Object>>) restoredFbCaptor.getValue().get("conceptHistory");
        assertThat(swappedHist).hasSize(1);
        assertThat(swappedHist.get(0).get("version")).isEqualTo(2);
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

        Map<String, Object> out = service.dismissSceneQcWarning(1L, "vsc_warn_1");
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
        proj.put("factBundle", Map.of("propLibrary", Map.of("code", "export default {};")));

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

        Map<String, Object> started = service.renderProject(1L, "vproj_rc", Map.of("fps", 30, "async", true));
        String jobId = String.valueOf(started.get("jobId"));
        when(repository.findJob(1L, jobId)).thenReturn(Optional.of(Map.of(
                "id", jobId,
                "projectId", "vproj_rc",
                "sceneId", "",
                "status", "RUNNING"
        )));

        assertThat(entered.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
        Map<String, Object> cancelRes = service.cancelJob(1L, jobId);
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
        proj.put("factBundle", Map.of("propLibrary", Map.of("code", "export default {};")));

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

        service.setConnectionService(mockConn);
        service.setLockService(mockLock);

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
            Map<String, Object> res = service.generateAllScenes(1L, "vproj_par", Map.of("useLlm", true));
            assertThat(res.get("generatedCount")).isEqualTo(3);
            assertThat(maxObserved.get()).isEqualTo(2);
            // Outer Redisson lock acquired ONCE for the whole batch and released cleanly!
            verify(mockLock, org.mockito.Mockito.times(1)).tryAcquire(eq(1L), anyString(), eq("video"), eq(1200L), anyMap());
            verify(mockLock, org.mockito.Mockito.times(1)).release(fakeHandle);
        } finally {
            service.setConnectionService(null);
            service.setLockService(null);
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
        proj.put("factBundle", Map.of("propLibrary", Map.of("code", "export default {};")));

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

        service.setConnectionService(mockConn);
        service.setLockService(mockLock);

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
            Map<String, Object> started = service.generateAllScenes(1L, "vproj_hook", Map.of("useLlm", true, "async", true));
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
            Map<String, Object> ownerActive = service.findActiveJob(1L);
            assertThat(ownerActive.get("ok")).isEqualTo(true);
            Map<String, Object> activeJob = (Map<String, Object>) ownerActive.get("activeJob");
            assertThat(activeJob).isNotNull();
            assertThat(activeJob.get("id")).isEqualTo(jobId);
            assertThat(activeJob.get("taskLabel")).isEqualTo("视频全片并发生成");

            // Another tenant cannot see user 1's job
            Map<String, Object> otherActive = service.findActiveJob(2L);
            assertThat(otherActive.get("ok")).isEqualTo(true);
            assertThat(otherActive.get("activeJob")).isNull();

            // Triggering the lock's cancel hook stops the video job cleanly without recursion
            cancelHookRef.get().run();
            assertThat(interrupted.await(3, java.util.concurrent.TimeUnit.SECONDS)).isTrue();
            assertThat(service.findActiveJob(1L).get("activeJob")).isNull();
        } finally {
            service.setConnectionService(null);
            service.setLockService(null);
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

        service.regenerateSceneCode(1L, "vsc_mg_1", Map.of("useLlm", false));

        verify(pythonVideoClient, org.mockito.Mockito.never()).generatePropLibrary(anyMap(), anyString());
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
        Map<String, Object> created = service.createProject(1L, Map.of(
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

        service.renderProject(1L, "vproj_s1", Map.of("fps", 30, "audioModeOverride", "silent"));
        org.mockito.ArgumentCaptor<Map<String, Object>> muxCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).muxProject(muxCap.capture(), anyString());
        assertThat(muxCap.getValue().get("audioMode")).isEqualTo("silent");
        assertThat(muxCap.getValue().get("bgmId")).isEqualTo("");

        // hideSubtitles + silent bypasses cached subtitled clip and never overwrites updateSceneRenderedClip
        when(pythonVideoClient.renderScene(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "renderedClipUrl", "/api/video/media/u_1/s1_nosub.mp4"
        ));
        service.renderProject(1L, "vproj_s1", Map.of("fps", 30, "audioModeOverride", "silent", "hideSubtitles", true));
        org.mockito.ArgumentCaptor<Map<String, Object>> renderCap = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).renderScene(renderCap.capture(), anyString());
        assertThat(renderCap.getValue().get("hideSubtitles")).isEqualTo(true);
        verify(repository, org.mockito.Mockito.never()).updateSceneRenderedClip(eq(1L), eq("vsc_s1"), anyString(), eq(30));
    }
}
