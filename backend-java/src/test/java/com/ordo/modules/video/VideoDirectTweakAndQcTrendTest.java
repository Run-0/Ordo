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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoDirectTweakAndQcTrendTest {

    private VideoRepository repository;
    private PythonVideoClient pythonVideoClient;
    private VideoRenderOrchestrator renderOrchestrator;

    @BeforeEach
    void setUp() {
        repository = mock(VideoRepository.class);
        pythonVideoClient = mock(PythonVideoClient.class);
        VideoProgressHub progressHub = new VideoProgressHub(new ObjectMapper(), null);
        OrdoProperties props = new OrdoProperties(
                "dev-internal-token",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        VideoExecutionSupport support = new VideoExecutionSupport(repository, progressHub, props);
        VideoPlanningService planningService = new VideoPlanningService(repository, pythonVideoClient, support);
        renderOrchestrator = new VideoRenderOrchestrator(repository, pythonVideoClient, support, planningService);
    }

    @Test
    @SuppressWarnings("unchecked")
    void directTweakReplacesTextAndInjectsReversibleLayoutWithZeroLlmAndVersionedPreview() {
        String originalHtml = """
                <!doctype html>
                <html><head><title>8080%</title><style>.num{font-size:64px;}</style></head>
                <body>
                  <section data-ordo-cue="0"><div class="num">8080%</div><span>8080%</span></section>
                  <section data-ordo-cue="1"><div id="dyn">0</div></section>
                  <script>const label = "8080%"; const target = 8080;</script>
                </body></html>
                """;
        Map<String, Object> project = new LinkedHashMap<>();
        project.put("id", "vproj_dt");
        project.put("aspectRatio", "16:9");
        project.put("worldPreset", "nocturne");
        project.put("styleId", "");
        project.put("audioMode", "cinema_sfx");

        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_dt");
        scene.put("projectId", "vproj_dt");
        scene.put("sceneOrder", 1);
        scene.put("codeVersion", 2);
        scene.put("codeContent", originalHtml);
        scene.put("status", "QC_WARN");
        scene.put("durationSec", 10.0);
        scene.put("qcReport", Map.of(
                "appliedInstruction", "初版生成",
                "level1", Map.of("passed", false, "issues", List.of(Map.of("code", "SUBTITLE_BAND_POLLUTION", "message", "文字偏低")))
        ));
        scene.put("codeHistory", List.of());

        Map<String, Object> updatedScene = new LinkedHashMap<>(scene);
        updatedScene.put("codeVersion", 3);
        updatedScene.put("status", "CODE_READY");
        updatedScene.put("previewClipUrl", "/api/video/media/u_1/projects/vproj_dt/scenes/vsc_dt/v_abc/preview_30fps.mp4");

        when(repository.findProject(1L, "vproj_dt")).thenReturn(Optional.of(project));
        when(repository.findScene(1L, "vsc_dt")).thenReturn(Optional.of(scene), Optional.of(updatedScene));
        when(repository.listScenes(1L, "vproj_dt")).thenReturn(List.of(updatedScene));
        when(pythonVideoClient.previewSceneOnly(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewFrames", List.of("/api/video/media/u_1/v_abc/kf_0.png"),
                "contactSheetUrl", "/api/video/media/u_1/v_abc/contact_sheet.png",
                "blindContactSheetUrl", "/api/video/media/u_1/v_abc/blind_contact_sheet.png",
                "previewClipUrl", "/api/video/media/u_1/v_abc/preview_30fps.mp4",
                "qcReport", Map.of("level1", Map.of("passed", true, "issues", List.of(), "warnings", List.of()))
        ));
        when(pythonVideoClient.previewMuxProject(anyMap(), anyString())).thenReturn(Map.of(
                "ok", true,
                "previewVideoUrl", "/api/video/media/u_1/projects/vproj_dt/preview_full.mp4"
        ));

        Map<String, Object> out = renderOrchestrator.directTweakScene(1L, "vsc_dt", Map.of(
                "textEdits", List.of(
                        Map.of("from", "8080%", "to", "80%", "scope", "text", "occurrence", 0),
                        Map.of("from", "8080%", "to", "95%", "scope", "text", "occurrence", 1),
                        Map.of("from", "8080", "to", "80", "scope", "all")
                ),
                "layoutTweaks", Map.of(
                        "global", Map.of("scale", 0.94, "offsetX", 0, "offsetY", -40),
                        "cues", Map.of("1", Map.of("scale", 0.88, "offsetX", 12, "offsetY", -20))
                )
        ));

        assertThat(out.get("ok")).isEqualTo(true);
        assertThat(out.get("layoutChanged")).isEqualTo(true);
        assertThat(String.valueOf(out.get("appliedSummary"))).contains("8080%→80%");

        ArgumentCaptor<Map<String, Object>> payloadCaptor = ArgumentCaptor.forClass(Map.class);
        verify(pythonVideoClient).previewSceneOnly(payloadCaptor.capture(), anyString());
        Map<String, Object> sent = payloadCaptor.getValue();
        assertThat(sent.get("versioned")).isEqualTo(true);
        String patched = String.valueOf(sent.get("code"));
        assertThat(patched).contains("<title>8080%</title>");
        assertThat(patched).contains("<div class=\"num\">80%</div><span>95%</span>");
        assertThat(patched).contains("const label = \"80%\"; const target = 80;");
        assertThat(patched).contains("<style id=\"ordo-user-layout-tweak\">");
        assertThat(patched).contains("[data-ordo-cue] { translate: 0px -40px !important; scale: 0.94 !important;");
        assertThat(patched).contains("[data-ordo-cue=\"1\"] { translate: 12px -20px !important; scale: 0.88 !important;");

        ArgumentCaptor<String> statusCaptor = ArgumentCaptor.forClass(String.class);
        ArgumentCaptor<List<Map<String, Object>>> histCaptor = ArgumentCaptor.forClass(List.class);
        verify(repository).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_dt"), eq(patched), anyList(), anyMap(), anyList(),
                anyString(), anyString(), anyString(), statusCaptor.capture(), histCaptor.capture()
        );
        assertThat(statusCaptor.getValue()).isEqualTo("CODE_READY");
        assertThat(histCaptor.getValue()).hasSize(1);
        assertThat(histCaptor.getValue().get(0).get("codeVersion")).isEqualTo(2);
    }

    @Test
    void directTweakBlocksUnsafeScriptInjectionAndNoOpEdits() {
        Map<String, Object> project = Map.of("id", "vproj_dt", "aspectRatio", "16:9", "worldPreset", "nocturne");
        Map<String, Object> scene = Map.of(
                "id", "vsc_dt",
                "projectId", "vproj_dt",
                "sceneOrder", 1,
                "codeContent", "<div>8080%</div>"
        );
        when(repository.findProject(1L, "vproj_dt")).thenReturn(Optional.of(project));
        when(repository.findScene(1L, "vsc_dt")).thenReturn(Optional.of(scene));

        assertThatThrownBy(() -> renderOrchestrator.directTweakScene(1L, "vsc_dt", Map.of(
                "textEdits", List.of(Map.of("from", "8080%", "to", "<script>alert(1)</script>", "scope", "all"))
        )))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));

        assertThatThrownBy(() -> renderOrchestrator.directTweakScene(1L, "vsc_dt", Map.of(
                "textEdits", List.of(Map.of("from", "NOT_FOUND_TEXT", "to", "80%", "scope", "text"))
        )))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> assertThat(((ApiException) ex).getStatus()).isEqualTo(HttpStatus.BAD_REQUEST));
    }

    @Test
    void directTweakResetsLayoutCleanlyWhenBackToDefaults() {
        String withLayout = "<html><head>\n<style id=\"ordo-user-layout-tweak\">\n/*ORDO_LAYOUT:{\"global\":{\"scale\":0.9,\"offsetX\":0,\"offsetY\":-40},\"cues\":{}}*/\n[data-ordo-cue] { translate: 0px -40px !important; scale: 0.90 !important; }\n</style>\n</head><body><section data-ordo-cue=\"0\">Hi</section></body></html>";
        VideoSceneDirectTweakService.LayoutSpec defaultSpec = VideoSceneDirectTweakService.parseLayoutSpec(
                Map.of("global", Map.of("scale", 1.0, "offsetX", 0, "offsetY", 0), "cues", Map.of())
        );
        String reset = VideoSceneDirectTweakService.applyLayoutStyleOverride(withLayout, defaultSpec);
        assertThat(reset).doesNotContain("ordo-user-layout-tweak");
        assertThat(reset).contains("<section data-ordo-cue=\"0\">Hi</section>");
    }

    @Test
    @SuppressWarnings("unchecked")
    void historyMetaExposesQcIssueCountAndChecklistFlagAndNegativeMemoryCoversLayoutDefects() {
        Map<String, Object> histSnap = new LinkedHashMap<>();
        histSnap.put("codeVersion", 2);
        histSnap.put("instruction", "请仅针对以下质检清单精准修复，保留其余正常镜头：\n1. 修复文字重叠");
        histSnap.put("status", "QC_WARN");
        histSnap.put("savedAt", "2026-12-30T08:00:00Z");
        histSnap.put("qcReport", Map.of(
                "isChecklistFix", true,
                "level1", Map.of(
                        "passed", false,
                        "issues", List.of(
                                Map.of("code", "TEXT_OVERLAP", "message", "A 与 B 重叠"),
                                Map.of("code", "SAFE_AREA_OVERFLOW", "message", "C 超出安全区")
                        ),
                        "warnings", List.of(Map.of("code", "LOW_MOTION", "message", "局部动效偏静"))
                ),
                "level2Vlm", Map.of("skipped", false, "passed", false, "defects", List.of(
                        Map.of("frame", "帧2", "issue", "版面拥挤")
                ))
        ));

        Map<String, Object> entry = VideoSceneHistoryMemory.buildHistoryMetaEntry(histSnap, 0, s -> s);
        assertThat(entry.get("qcIssueCount")).isEqualTo(4);
        assertThat(entry.get("isChecklistFix")).isEqualTo(true);

        Map<String, Object> curScene = Map.of("qcReport", histSnap.get("qcReport"));
        List<String> neg = VideoSceneHistoryMemory.collectNegativeMemory(curScene);
        assertThat(neg).anyMatch(s -> s.contains("TEXT_OVERLAP") || s.contains("文字重叠"));
        assertThat(neg).anyMatch(s -> s.contains("安全区"));
        assertThat(neg).anyMatch(s -> s.contains("视觉审片"));
    }
}
