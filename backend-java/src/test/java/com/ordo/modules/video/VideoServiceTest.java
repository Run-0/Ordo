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
        assertThat(savedHist).hasSize(5);
        assertThat(((Map<?, ?>) savedHist.get(0)).get("codeVersion")).isEqualTo(6);
        assertThat(((Map<?, ?>) savedHist.get(4)).get("codeVersion")).isEqualTo(2);

        // Full rewrite skips existingCode in payload
        service.regenerateSceneCode(1L, "vsc_hist", Map.of(
                "instruction", "整段重做",
                "preserveExistingCode", false,
                "useLlm", false
        ));
        assertThat(sentPayloads.get(1)).doesNotContainKey("existingCode");

        // Rollback restores snapshot 0 and trims history
        Map<String, Object> rolledOut = service.rollbackSceneCode(1L, "vsc_hist");
        assertThat(rolledOut.get("ok")).isEqualTo(true);
        ArgumentCaptor<List<?>> remainCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_hist"), eq("export default { /* v5 */ };"),
                any(), anyMap(), any(), eq(""), eq(""), eq("/api/video/media/u_1/v_5/preview_30fps.mp4"),
                eq("CODE_READY"), remainCaptor.capture()
        );
        assertThat(remainCaptor.getValue()).hasSize(4);

        // Empty history throws 400
        Map<String, Object> emptyScene = new LinkedHashMap<>(currentScene);
        emptyScene.put("id", "vsc_empty_hist");
        emptyScene.put("codeHistory", List.of());
        when(repository.findScene(1L, "vsc_empty_hist")).thenReturn(Optional.of(emptyScene));
        assertThatThrownBy(() -> service.rollbackSceneCode(1L, "vsc_empty_hist"))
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
}
