package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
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
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoCameraRigTest {

    private static VideoRenderOrchestrator buildOrchestrator(VideoRepository repo, PythonVideoClient py) {
        OrdoProperties props = new OrdoProperties(
                "camera-rig-test-secret-0123456789abcdef",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        VideoExecutionSupport support = new VideoExecutionSupport(repo, new VideoProgressHub(new ObjectMapper(), null), props);
        VideoPlanningService planningService = new VideoPlanningService(repo, py, support);
        return new VideoRenderOrchestrator(repo, py, support, planningService);
    }

    @Test
    void directTweakCameraOnlyUpdatesSubtitlesWithoutMutatingSceneHtml() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        VideoRenderOrchestrator renderOrchestrator = buildOrchestrator(repo, py);

        String originalHtml = "<!doctype html><html><body><section data-ordo-cue=\"0\"><h1>保持原代码</h1></section></body></html>";
        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_cam1");
        scene.put("projectId", "vproj_cam1");
        scene.put("codeContent", originalHtml);
        scene.put("subtitles", List.of(
                Map.of("index", 1, "startSec", 0.0, "endSec", 3.0, "text", "第一句", "cameraPreset", "auto", "cueTransition", "blur_dissolve"),
                Map.of("index", 2, "startSec", 3.0, "endSec", 6.0, "text", "第二句", "cameraPreset", "auto", "cueTransition", "blur_dissolve")
        ));
        scene.put("sfxEvents", List.of());
        scene.put("codeHistory", List.of());

        Map<String, Object> project = new LinkedHashMap<>();
        project.put("id", "vproj_cam1");
        project.put("aspectRatio", "9:16");
        project.put("worldPreset", "nocturne");
        project.put("styleId", "ordo-swiss-cinema");
        project.put("audioMode", "narrated");
        project.put("factBundle", Map.of("subtitleStyle", "cinematic_serif"));

        when(repo.findScene(1L, "vsc_cam1")).thenReturn(Optional.of(scene));
        when(repo.findProject(1L, "vproj_cam1")).thenReturn(Optional.of(project));
        when(repo.listScenes(1L, "vproj_cam1")).thenReturn(List.of(scene));
        when(py.previewSceneOnly(any(), any())).thenReturn(Map.of(
                "ok", true,
                "previewClipUrl", "/api/video/media/u_1/projects/vproj_cam1/preview_cam.mp4",
                "qcReport", Map.of("level1", Map.of("passed", true))
        ));

        Map<String, Object> res = renderOrchestrator.directTweakScene(1L, "vsc_cam1", Map.of(
                "previewFps", 30,
                "cameraTweaks", List.of(
                        Map.of("cueIndex", 0, "cameraPreset", "focus_pull", "cueTransition", "soft_slide"),
                        Map.of("cueIndex", 1, "cameraPreset", "static", "cueTransition", "cut")
                )
        ));

        assertThat(res.get("ok")).isEqualTo(true);
        assertThat(String.valueOf(res.get("appliedSummary"))).contains("第1句运镜:虚实拉焦").contains("第2句运镜:静止锁定");

        @SuppressWarnings("unchecked")
        ArgumentCaptor<Map<String, Object>> pyCap = ArgumentCaptor.forClass(Map.class);
        verify(py).previewSceneOnly(pyCap.capture(), any());
        assertThat(pyCap.getValue().get("code")).isEqualTo(originalHtml);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> sentSubs = (List<Map<String, Object>>) pyCap.getValue().get("subtitles");
        assertThat(sentSubs.get(0).get("cameraPreset")).isEqualTo("focus_pull");
        assertThat(sentSubs.get(0).get("cueTransition")).isEqualTo("soft_slide");
        assertThat(sentSubs.get(1).get("cameraPreset")).isEqualTo("static");
        assertThat(sentSubs.get(1).get("cueTransition")).isEqualTo("cut");

        verify(repo).updateSceneSubtitles(eq(1L), eq("vsc_cam1"), eq(sentSubs));
        verify(repo).updateSceneCodeAndPreview(
                eq(1L), eq("vsc_cam1"), eq(originalHtml), any(), any(), any(), any(), any(), any(), eq("CODE_READY"), eq(List.of())
        );
    }
}
