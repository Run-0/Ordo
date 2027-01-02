package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonVideoClient;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoPilotPhase3Test {

    private record Services(
            VideoExecutionSupport support,
            VideoPlanningService planningService,
            VideoRenderOrchestrator renderOrchestrator
    ) {}

    private Services buildServices(VideoRepository repo, PythonVideoClient py) {
        OrdoProperties props = new OrdoProperties(
                "phase3-pilot-test-secret-0123456789abcdef",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        VideoExecutionSupport support = new VideoExecutionSupport(repo, new VideoProgressHub(new ObjectMapper(), null), props);
        VideoPlanningService planningService = new VideoPlanningService(repo, py, support);
        VideoRenderOrchestrator renderOrchestrator = new VideoRenderOrchestrator(repo, py, support, planningService);
        return new Services(support, planningService, renderOrchestrator);
    }

    @Test
    void approveSampleExtractsPilotStyleAnchorAndPropagatesToSubsequentScenes() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_p3");
        proj.put("aspectRatio", "9:16");
        proj.put("status", "STORYBOARD_READY");
        proj.put("factBundle", new LinkedHashMap<>(Map.of(
                "visualBible", "深蓝夜空与暖光火柴隐喻",
                "subtitleStyle", "cinematic_serif"
        )));

        Map<String, Object> firstScene = new LinkedHashMap<>();
        firstScene.put("id", "vsc_1");
        firstScene.put("sceneOrder", 1);
        firstScene.put("previewClipUrl", "/api/video/media/u_1/projects/vproj_p3/scenes/vsc_1/preview_30fps.mp4");
        firstScene.put("codeContent", """
                <canvas id="c"></canvas>
                <script>
                  const bg = '#0B1221', warm = '#F59E0B';
                  OrdoMotion.mountAtmosphere(stage, { glow: '#F59E0B' });
                  OrdoMotion.drawSmokeRibbon(ctx, 1, 2, 3, {});
                </script>
                """);
        firstScene.put("codeHistory", List.of(
                Map.of("instruction", "背景再压暗一点，光晕偏暖琥珀色")
        ));

        when(repo.findProject(1L, "vproj_p3")).thenReturn(Optional.of(proj));
        when(repo.listScenes(1L, "vproj_p3")).thenReturn(List.of(firstScene));

        try {
            Map<String, Object> res = services.planningService().approveSample(1L, "vproj_p3");
            assertThat(res.get("sampleApproved")).isEqualTo(true);
            String anchor = String.valueOf(res.get("pilotStyleAnchor"));
            assertThat(anchor)
                    .contains("9:16")
                    .contains("cinematic_serif")
                    .contains("#0B1221")
                    .contains("#F59E0B")
                    .contains("mountAtmosphere")
                    .contains("drawSmokeRibbon")
                    .contains("背景再压暗一点");

            @SuppressWarnings("unchecked")
            ArgumentCaptor<Map<String, Object>> fbCap = ArgumentCaptor.forClass(Map.class);
            verify(repo).updateProjectFactsAndStatus(eq(1L), eq("vproj_p3"), fbCap.capture(), eq("STORYBOARD_READY"));
            assertThat(fbCap.getValue().get("pilotStyleAnchor")).isEqualTo(anchor);
            verify(repo).updateProjectSampleApproved(1L, "vproj_p3", true);

            // Scene 1 does not feed its own pilot anchor back into itself; Scenes 2..N inherit it automatically
            Map<String, Object> updatedProj = Map.of("factBundle", fbCap.getValue());
            assertThat(VideoCinemaOptions.composeEffectiveVisualBible(updatedProj, 1))
                    .isEqualTo("深蓝夜空与暖光火柴隐喻");
            assertThat(VideoCinemaOptions.composeEffectiveVisualBible(updatedProj, 2))
                    .contains("深蓝夜空与暖光火柴隐喻")
                    .contains(anchor);
        } finally {
            services.support().shutdownExecutor();
        }
    }

    @Test
    void generateAllScenesSupportsOptionalSkipSampleGateWhileKeepingDefaultStrict() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_skip");
        proj.put("aspectRatio", "16:9");
        proj.put("worldPreset", "nocturne");
        proj.put("styleId", "style_builtin_swiss");
        proj.put("sampleApproved", false);
        proj.put("audioMode", "cinema_sfx");
        proj.put("factBundle", Map.of("subtitleStyle", "cinematic_serif"));

        Map<String, Object> s1 = new LinkedHashMap<>(Map.of(
                "id", "vsc_s1", "projectId", "vproj_skip", "sceneOrder", 1,
                "codeContent", "", "durationSec", 10.0, "status", "TIMING_READY"
        ));
        Map<String, Object> s2 = new LinkedHashMap<>(Map.of(
                "id", "vsc_s2", "projectId", "vproj_skip", "sceneOrder", 2,
                "codeContent", "", "durationSec", 10.0, "status", "TIMING_READY"
        ));

        when(repo.findProject(1L, "vproj_skip")).thenReturn(Optional.of(proj));
        when(repo.listScenes(1L, "vproj_skip")).thenReturn(List.of(s1, s2));
        when(repo.findScene(1L, "vsc_s1")).thenReturn(Optional.of(s1));
        when(repo.findScene(1L, "vsc_s2")).thenReturn(Optional.of(s2));
        when(repo.findStyleAccessible(1L, "style_builtin_swiss")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_swiss", "slug", "swiss", "compiledStyleMarkdown", "# swiss", "meta", Map.of()
        )));
        when(py.generateSceneCode(anyMap(), anyString())).thenReturn(Map.of(
                "code", "OrdoMotion.registerScene({});",
                "status", "CODE_READY",
                "qcReport", Map.of("passed", true),
                "sfxEvents", List.of(),
                "previewFrames", List.of(),
                "contactSheetUrl", "",
                "blindContactSheetUrl", "",
                "previewClipUrl", ""
        ));

        try {
            // Default stays pilot-first
            assertThatThrownBy(() -> services.renderOrchestrator().generateAllScenes(1L, "vproj_skip", Map.of("useLlm", false)))
                    .isInstanceOf(ApiException.class)
                    .satisfies(ex -> assertThat(((ApiException) ex).getCode()).isEqualTo("SAMPLE_APPROVAL_REQUIRED"));

            // Explicit skipSampleGate unlocks and generates all scenes
            Map<String, Object> out = services.renderOrchestrator().generateAllScenes(1L, "vproj_skip", Map.of(
                    "useLlm", false,
                    "skipSampleGate", true
            ));
            verify(repo).updateProjectSampleApproved(1L, "vproj_skip", true);
            assertThat(out.get("generatedCount")).isEqualTo(2);
        } finally {
            services.support().shutdownExecutor();
        }
    }
}
