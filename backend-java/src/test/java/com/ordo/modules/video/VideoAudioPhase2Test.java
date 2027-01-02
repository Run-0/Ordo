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
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoAudioPhase2Test {

    private record Services(
            VideoAssetService assetService,
            VideoPlanningService planningService,
            VideoRenderOrchestrator renderOrchestrator
    ) {}

    private Services buildServices(VideoRepository repo, PythonVideoClient py) {
        OrdoProperties props = new OrdoProperties(
                "phase2-audio-test-secret-0123456789abcdef",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        VideoProgressHub hub = new VideoProgressHub(new ObjectMapper(), null);
        VideoExecutionSupport support = new VideoExecutionSupport(repo, hub, props);
        VideoAssetService assetService = new VideoAssetService(repo, py, support);
        VideoPlanningService planningService = new VideoPlanningService(repo, py, support);
        VideoRenderOrchestrator renderOrchestrator = new VideoRenderOrchestrator(repo, py, support, planningService);
        return new Services(assetService, planningService, renderOrchestrator);
    }

    @Test
    void createProjectPreservesNarratedAudioModeVoiceAndOptionalBgm() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        Map<String, Object> stored = new LinkedHashMap<>();
        stored.put("id", "vproj_nar1");
        stored.put("userId", 1L);
        stored.put("topic", "大数定律配音演示");
        stored.put("knowledgeMode", "NONE");
        stored.put("aspectRatio", "9:16");
        stored.put("worldPreset", "nocturne");
        stored.put("audioMode", "narrated");
        stored.put("voiceId", "zh-CN-YunxiNeural");
        stored.put("bgmId", "warm-study-96");
        stored.put("bgmBpm", 96);
        stored.put("bgmBeatOffsetMs", 0);
        stored.put("factBundle", Map.of("subtitleStyle", "cinematic_serif"));
        when(repo.findUserBgm(1L, "warm-study-96")).thenReturn(Optional.empty());
        when(repo.findProject(eq(1L), anyString())).thenReturn(Optional.of(stored));

        services.planningService().createProject(1L, Map.of(
                "topic", "大数定律配音演示",
                "knowledgeMode", "NONE",
                "aspectRatio", "9:16",
                "audioMode", "narrated",
                "voiceId", "zh-CN-YunxiNeural",
                "bgmId", "warm-study-96"
        ));

        @SuppressWarnings("unchecked")
        ArgumentCaptor<Map<String, Object>> cap = ArgumentCaptor.forClass(Map.class);
        verify(repo).insertProject(cap.capture());
        assertThat(cap.getValue().get("audioMode")).isEqualTo("narrated");
        assertThat(cap.getValue().get("voiceId")).isEqualTo("zh-CN-YunxiNeural");
        assertThat(cap.getValue().get("bgmId")).isEqualTo("warm-study-96");

        // generateStoryboard passes projectId and defaults synthesizeTts=true for narrated mode
        when(py.generateStoryboard(any(), any())).thenReturn(Map.of(
                "ok", true,
                "worldPreset", "nocturne",
                "scenes", List.of(Map.of("keyword", "抛硬币", "durationSec", 14.0, "audioUrl", "/api/video/media/u_1/projects/vproj_nar1/tts/s1.mp3"))
        ));
        when(repo.listScenes(1L, "vproj_nar1")).thenReturn(List.of(Map.of(
                "id", "vsc_1",
                "audioUrl", "/api/video/media/u_1/projects/vproj_nar1/tts/s1.mp3"
        )));

        Map<String, Object> sbOut = services.planningService().generateStoryboard(1L, "vproj_nar1", Map.of("useLlm", false));
        @SuppressWarnings("unchecked")
        ArgumentCaptor<Map<String, Object>> sbCap = ArgumentCaptor.forClass(Map.class);
        verify(py).generateStoryboard(sbCap.capture(), any());
        assertThat(sbCap.getValue().get("projectId")).isEqualTo("vproj_nar1");
        assertThat(sbCap.getValue().get("audioMode")).isEqualTo("narrated");
        assertThat(sbCap.getValue().get("voiceId")).isEqualTo("zh-CN-YunxiNeural");
        assertThat(sbCap.getValue().get("synthesizeTts")).isEqualTo(true);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> signedScenes = (List<Map<String, Object>>) sbOut.get("scenes");
        assertThat(String.valueOf(signedScenes.get(0).get("audioUrl"))).contains("?exp=").contains("&sig=");
    }

    @Test
    void updateSceneInNarratedModeRefreshesTtsAndPersistsAlignedSubtitles() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("id", "vsc_n1");
        scene.put("projectId", "vproj_n1");
        scene.put("badge", "第 1 段");
        scene.put("keyword", "相遇概率");
        scene.put("narration", "旧旁白");
        scene.put("visualIntent", "烟雾");
        scene.put("drawMode", "simulation_stage");
        scene.put("beatCount", 12);
        scene.put("durationSec", 14.0);
        scene.put("subtitles", List.of(Map.of("index", 1, "startSec", 0.2, "endSec", 3.5, "text", "旧字幕")));
        scene.put("sampleTimes", List.of(1.0, 5.0));

        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_n1");
        proj.put("audioMode", "narrated");
        proj.put("voiceId", "zh-CN-YunxiNeural");
        proj.put("bgmBpm", 96);
        proj.put("bgmBeatOffsetMs", 0);

        when(repo.findScene(1L, "vsc_n1")).thenReturn(Optional.of(scene));
        when(repo.findProject(1L, "vproj_n1")).thenReturn(Optional.of(proj));

        List<Map<String, Object>> alignedSubs = List.of(
                Map.of("index", 1, "startSec", 0.25, "endSec", 2.45, "text", "新旁白第一句")
        );
        when(py.refreshSceneTiming(any(), any())).thenReturn(Map.of(
                "ok", true,
                "beatCount", 10,
                "audioDurationMs", 5600,
                "beats", List.of(0.0, 0.625),
                "audioUrl", "/api/video/media/u_1/projects/vproj_n1/tts/vsc_n1_abc.mp3",
                "audioWords", List.of(Map.of("offsetMs", 250, "durationMs", 360, "text", "新旁白")),
                "subtitles", alignedSubs,
                "sampleTimes", List.of(1.2, 3.6)
        ));

        services.planningService().updateScene(1L, "vsc_n1", Map.of(
                "subtitles", List.of(Map.of("index", 1, "startSec", 0.0, "endSec", 3.0, "text", "新旁白第一句"))
        ));

        @SuppressWarnings("unchecked")
        ArgumentCaptor<Map<String, Object>> tCap = ArgumentCaptor.forClass(Map.class);
        verify(py).refreshSceneTiming(tCap.capture(), any());
        assertThat(tCap.getValue().get("audioMode")).isEqualTo("narrated");
        assertThat(tCap.getValue().get("voiceId")).isEqualTo("zh-CN-YunxiNeural");
        assertThat(tCap.getValue().get("synthesizeTts")).isEqualTo(true);

        verify(repo).updateSceneTiming(
                eq(1L), eq("vsc_n1"), eq(10), anyList(),
                eq("/api/video/media/u_1/projects/vproj_n1/tts/vsc_n1_abc.mp3"),
                eq(5600), anyList(), anyList()
        );
        verify(repo).updateSceneSubtitles(eq(1L), eq("vsc_n1"), eq(alignedSubs));
    }

    @Test
    void updateProjectSettingsSwitchesToNarratedPreservesBgmAndResyncsVoice() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        Map<String, Object> proj = new LinkedHashMap<>();
        proj.put("id", "vproj_set2");
        proj.put("userId", 1L);
        proj.put("audioMode", "cinema_sfx");
        proj.put("voiceId", "zh-CN-XiaoxiaoNeural");
        proj.put("bgmId", "");
        proj.put("bgmBpm", 120);
        proj.put("bgmBeatOffsetMs", 0);
        proj.put("targetFps", 60);
        proj.put("factBundle", Map.of("subtitleStyle", "cinematic_serif"));
        when(repo.findProject(1L, "vproj_set2")).thenReturn(Optional.of(proj));
        when(repo.findUserBgm(1L, "warm-study-96")).thenReturn(Optional.empty());
        when(repo.listScenes(1L, "vproj_set2")).thenReturn(List.of(Map.of(
                "id", "vsc_s1",
                "narration", "测试旁白",
                "subtitles", List.of(Map.of("index", 1, "startSec", 0.2, "endSec", 3.2, "text", "测试字幕")),
                "codeContent", "OrdoMotion.registerScene({});",
                "status", "CODE_READY",
                "qcReport", Map.of()
        )));
        when(py.refreshSceneTiming(any(), any())).thenReturn(Map.of(
                "ok", true,
                "beatCount", 12,
                "audioDurationMs", 6000,
                "beats", List.of(0.0, 0.5),
                "audioUrl", "/api/video/media/u_1/projects/vproj_set2/tts/vsc_s1.mp3",
                "audioWords", List.of(),
                "subtitles", List.of(Map.of("index", 1, "startSec", 0.25, "endSec", 3.4, "text", "测试字幕")),
                "sampleTimes", List.of(1.5)
        ));

        services.renderOrchestrator().updateProjectSettings(1L, "vproj_set2", Map.of(
                "audioMode", "narrated",
                "voiceId", "zh-CN-YunjianNeural:cinema",
                "bgmId", "warm-study-96"
        ));

        verify(repo).updateProjectSettings(eq(1L), eq("vproj_set2"), eq("narrated"), eq("warm-study-96"), eq(120), eq(0), eq(60), eq(true));
        verify(repo).updateProjectVoice(1L, "vproj_set2", "zh-CN-YunjianNeural:cinema");
        verify(repo).updateSceneTiming(eq(1L), eq("vsc_s1"), eq(12), anyList(), eq("/api/video/media/u_1/projects/vproj_set2/tts/vsc_s1.mp3"), eq(6000), anyList(), anyList());

        // Invalid voiceId is rejected
        assertThatThrownBy(() -> services.renderOrchestrator().updateProjectSettings(1L, "vproj_set2", Map.of("voiceId", "invalid-voice")))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("不支持的配音声线");
    }

    @Test
    void listBgmCatalogIncludesBuiltinLoFiAndUserUploads() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        Services services = buildServices(repo, py);

        when(repo.listUserBgms(1L)).thenReturn(List.of(Map.of(
                "id", "bgm_custom_1",
                "name", "我的自定义配乐",
                "bpm", 108,
                "beatOffsetMs", 0,
                "mediaUrl", "/api/video/media/u_1/bgm/bgm_custom_1.mp3",
                "filePath", "/tmp/secret/bgm_custom_1.mp3"
        )));
        when(py.listBgmCatalog(any())).thenReturn(Map.of("ok", true, "tracks", List.of()));

        Map<String, Object> res = services.assetService().listBgmCatalog(1L);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> tracks = (List<Map<String, Object>>) res.get("tracks");
        assertThat(tracks).extracting(t -> String.valueOf(t.get("id")))
                .contains("bgm_custom_1", "warm-study-96", "pulse-minimal-120", "data-drive-128");
        assertThat(tracks.get(0)).doesNotContainKey("filePath");
        assertThat(String.valueOf(tracks.get(0).get("mediaUrl"))).contains("?exp=").contains("&sig=");
    }
}
