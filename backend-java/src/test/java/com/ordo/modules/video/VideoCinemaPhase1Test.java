package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class VideoCinemaPhase1Test {

    @Test
    void validAspectRatiosAllowBoth16x9And9x16() {
        assertTrue(VideoExecutionSupport.VALID_ASPECT_RATIOS.contains("16:9"));
        assertTrue(VideoExecutionSupport.VALID_ASPECT_RATIOS.contains("9:16"));
    }

    @Test
    void subtitleStyleDefaultsToCinematicSerifAndEnrichesStyleMeta() {
        Map<String, Object> emptyProject = Map.of("id", "vproj_1");
        assertEquals("cinematic_serif", VideoCinemaOptions.resolveSubtitleStyle(null, emptyProject));

        Map<String, Object> customProject = Map.of(
                "id", "vproj_2",
                "factBundle", Map.of(
                        "subtitleStyle", "clean_sans",
                        "sharedVisualCode", "<script>window.OrdoSharedMotif={};</script>"
                )
        );
        assertEquals("clean_sans", VideoCinemaOptions.resolveSubtitleStyle(null, customProject));
        assertEquals("pill", VideoCinemaOptions.resolveSubtitleStyle(Map.of("subtitleStyle", "pill"), customProject));
        assertEquals("<script>window.OrdoSharedMotif={};</script>", VideoCinemaOptions.extractSharedVisualCode(customProject));

        Map<String, Object> enriched = VideoCinemaOptions.enrichStyleMeta(
                Map.of("meta", Map.of("accent", "#F59E0B", "tone", "dark")),
                customProject
        );
        assertEquals("#F59E0B", enriched.get("accent"));
        assertEquals("clean_sans", enriched.get("subtitleStyle"));
    }

    @Test
    void expandedSubtitleStylesVisualModesAndVisualBuilderWorkAtZeroToken() {
        assertEquals(9, VideoCinemaOptions.VALID_SUBTITLE_STYLES.size());
        for (String sub : new String[]{"cinema_bar", "karaoke_gold", "viral_pop", "marker_highlight", "editorial_mono"}) {
            assertTrue(VideoCinemaOptions.VALID_SUBTITLE_STYLES.contains(sub), "missing subtitleStyle: " + sub);
        }
        assertEquals(20, VideoExecutionSupport.VALID_VISUAL_MODES.size());
        for (String vm : new String[]{
                "poetic_atmosphere", "optical_light_field", "cinematic_chapter", "editorial_spread",
                "archival_dossier", "spatial_map_trace", "strategy_matrix", "precision_blueprint",
                "radial_data_sculpt", "quote_spotlight", "anatomy_exploded"
        }) {
            assertTrue(VideoExecutionSupport.VALID_VISUAL_MODES.contains(vm), "missing visualMode: " + vm);
        }
        for (String retired : new String[]{"mindmap_canvas", "comic_storyboard", "whiteboard_sketch", "split_comparison"}) {
            assertTrue(!VideoExecutionSupport.VALID_VISUAL_MODES.contains(retired), "retired visualMode still present: " + retired);
        }

        Map<String, Object> sanitized = VideoStyleVisualBuilder.sanitizeVisualMeta(Map.of(
                "bgStops", java.util.List.of("#070b14", "#0f172a"),
                "textPrimary", "#f1ede4",
                "accent", "#e8b86d",
                "fontTone", "serif",
                "subtitleStyle", "karaoke_gold",
                "atmosphere", Map.of("vignette", true, "glow", true, "filmGrain", true, "scanlines", false)
        ));
        assertEquals("dark", sanitized.get("tone"));
        assertEquals("serif", sanitized.get("fontTone"));
        assertEquals("#E8B86D", sanitized.get("accent"));
        assertEquals("karaoke_gold", sanitized.get("subtitleStyle"));
        @SuppressWarnings("unchecked")
        Map<String, Object> atmo = (Map<String, Object>) sanitized.get("atmosphere");
        assertEquals(true, atmo.get("enabled"));
        assertEquals(true, atmo.get("filmGrain"));
        assertEquals(false, atmo.get("scanlines"));

        String md = VideoStyleVisualBuilder.buildDeterministicMarkdown("我的深夜风", sanitized);
        assertTrue(md.contains("# Ordo Style Spec: 我的深夜风"));
        assertTrue(md.contains("#E8B86D"));
        assertTrue(md.contains("胶片颗粒"));
    }

    @Test
    void visualBuilderImportPersistsWithSchemaAllowedSourceTypeAtZeroToken() throws Exception {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        VideoExecutionSupport support = mock(VideoExecutionSupport.class);
        when(repo.findStyleAccessible(eq(7L), anyString())).thenReturn(Optional.of(Map.of(
                "id", "style_vis1",
                "name", "深夜暖金",
                "sourceType", "visual_builder"
        )));
        when(support.signStyleUrls(anyMap())).thenAnswer(inv -> inv.getArgument(0));

        VideoAssetService assetService = new VideoAssetService(repo, py, support);
        Map<String, Object> resp = assetService.importStyle(7L, Map.of(
                "name", "深夜暖金",
                "useLlm", false,
                "meta", Map.of(
                        "bgStops", List.of("#090D16", "#161E31"),
                        "textPrimary", "#F5F1E8",
                        "accent", "#E8B86D",
                        "fontTone", "serif"
                )
        ));

        assertEquals(true, resp.get("ok"));
        verifyNoInteractions(py);
        verify(repo).insertStyle(
                anyString(), eq(7L), anyString(), eq("深夜暖金"),
                anyString(), eq("visual_builder"), anyString(), anyString(), any(), anyMap()
        );

        String v18Sql = Files.readString(Path.of("src/main/resources/db/migration/V18__video_styles_visual_builder_source_type.sql"));
        assertTrue(v18Sql.contains("'visual_builder'"), "V18 migration must allow visual_builder in video_styles.source_type CHECK");

        String v19Sql = Files.readString(Path.of("src/main/resources/db/migration/V19__video_luxury_styles_curated.sql"));
        for (String slug : new String[]{
                "ordo-leica-noir", "ordo-obsidian-gold", "ordo-a24-cinema", "ordo-kyoto-zen",
                "ordo-monocle-press", "ordo-morandi-arch", "ordo-bauhaus-museum", "ordo-abyss-minimal"
        }) {
            assertTrue(v19Sql.contains(slug), "V19 migration missing luxury style: " + slug);
        }
    }

    @Test
    void builtinBgmPreviewCachesResponseAndRejectsUnknownIds() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        VideoExecutionSupport support = mock(VideoExecutionSupport.class);
        when(repo.findUserBgm(eq(7L), anyString())).thenReturn(Optional.empty());
        when(py.previewBuiltinBgm(eq("boombap-vinyl-88"), anyString())).thenReturn(Map.of(
                "ok", true,
                "id", "boombap-vinyl-88",
                "mimeType", "audio/wav",
                "audioBase64", "UklGRg=="
        ));
        when(py.previewBuiltinBgm(eq("drill-uk-142"), anyString())).thenReturn(Map.of(
                "ok", true,
                "id", "drill-uk-142",
                "mimeType", "audio/wav",
                "audioBase64", "UklGRkQ="
        ));

        VideoAssetService assetService = new VideoAssetService(repo, py, support);
        Map<String, Object> first = assetService.previewBgm(7L, "boombap-vinyl-88");
        Map<String, Object> second = assetService.previewBgm(7L, "boombap-vinyl-88");
        assertEquals("UklGRg==", first.get("audioBase64"));
        assertEquals("UklGRg==", second.get("audioBase64"));
        verify(py, times(1)).previewBuiltinBgm(eq("boombap-vinyl-88"), anyString());
        assertEquals("UklGRkQ=", assetService.previewBgm(7L, "drill-uk-142").get("audioBase64"));

        assertThrows(ApiException.class, () -> assetService.previewBgm(7L, "unknown-track-999"));
    }

    @Test
    void applyProjectSettingsPersistsBatchChangesSynchronouslyWhenNoHeavyRenderNeeded() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        VideoExecutionSupport support = mock(VideoExecutionSupport.class);
        VideoPlanningService planning = mock(VideoPlanningService.class);
        VideoPreviewAndStyleService preview = new VideoPreviewAndStyleService(repo, py, support, planning);
        VideoSettingsApplyService applyService = new VideoSettingsApplyService(repo, py, support, planning, preview);

        Map<String, Object> project = Map.of(
                "id", "vproj_1",
                "styleId", "style_builtin_swiss",
                "worldPreset", "nocturne",
                "audioMode", "cinema_sfx",
                "voiceId", "zh-CN-XiaoxiaoNeural",
                "bgmId", "",
                "targetFps", 60,
                "status", "STORYBOARD_READY",
                "factBundle", Map.of("subtitleStyle", "cinematic_serif")
        );
        when(repo.findProject(7L, "vproj_1")).thenReturn(Optional.of(project));
        when(repo.findStyleAccessible(7L, "style_builtin_leica_noir")).thenReturn(Optional.of(Map.of(
                "id", "style_builtin_leica_noir",
                "slug", "ordo-leica-noir",
                "meta", Map.of("worldPreset", "nocturne")
        )));
        when(repo.listScenes(7L, "vproj_1")).thenReturn(List.of());
        when(planning.getProjectDetail(7L, "vproj_1")).thenReturn(Map.of("ok", true, "project", project, "scenes", List.of()));

        Map<String, Object> resp = applyService.applyProjectSettings(7L, "vproj_1", Map.of(
                "styleId", "style_builtin_leica_noir",
                "subtitleStyle", "cinema_bar",
                "audioMode", "silent",
                "targetFps", 30,
                "async", true
        ));

        assertEquals(false, resp.get("async"));
        verify(repo).updateProjectStyle(7L, "vproj_1", "style_builtin_leica_noir");
        verify(repo).updateProjectSettings(eq(7L), eq("vproj_1"), eq("silent"), eq(""), anyInt(), anyInt(), eq(30), eq(true));
        verify(repo).updateProjectFactsAndStatus(eq(7L), eq("vproj_1"), anyMap(), eq("STORYBOARD_READY"));
        verifyNoInteractions(py);

        assertEquals(9, VideoCinemaOptions.VALID_VOICE_IDS.size());
        assertEquals("zh-CN-YunjianNeural", VideoCinemaOptions.normalizeVoiceId("zh-CN-YunyangNeural"));
        assertEquals("zh-CN-XiaoxiaoNeural:warm", VideoCinemaOptions.normalizeVoiceId("zh-CN-XiaoyiNeural"));
    }

    @Test
    void applyProjectSettingsRejectsUnknownBgmAndRespectsPit0001CancellationGuard() {
        VideoRepository repo = mock(VideoRepository.class);
        PythonVideoClient py = mock(PythonVideoClient.class);
        VideoExecutionSupport support = mock(VideoExecutionSupport.class);
        VideoPlanningService planning = mock(VideoPlanningService.class);
        VideoPreviewAndStyleService preview = new VideoPreviewAndStyleService(repo, py, support, planning);
        VideoSettingsApplyService applyService = new VideoSettingsApplyService(repo, py, support, planning, preview);
        try {
            Map<String, Object> project = Map.of(
                    "id", "vproj_bgm",
                    "styleId", "style_builtin_swiss",
                    "worldPreset", "nocturne",
                    "audioMode", "cinema_sfx",
                    "voiceId", "zh-CN-XiaoxiaoNeural",
                    "bgmId", "",
                    "targetFps", 60,
                    "status", "STORYBOARD_READY"
            );
            when(repo.findProject(7L, "vproj_bgm")).thenReturn(Optional.of(project));
            when(repo.findUserBgm(7L, "evil-unknown-bgm")).thenReturn(Optional.empty());

            assertThrows(ApiException.class, () -> applyService.applyProjectSettings(7L, "vproj_bgm", Map.of(
                    "audioMode", "beat_sync",
                    "bgmId", "evil-unknown-bgm"
            )));

            // PIT-0001: if job is cancelled while Python TTS refresh is in-flight, DB must not be mutated
            when(repo.listScenes(7L, "vproj_bgm")).thenReturn(List.of(Map.of(
                    "id", "vsc_cancel",
                    "narration", "测试取消守卫",
                    "codeContent", "OrdoMotion.registerScene({});",
                    "status", "CODE_READY"
            )));
            when(support.isJobCancelled("vjob_c1")).thenReturn(false, true);
            when(py.refreshSceneTiming(anyMap(), anyString())).thenReturn(Map.of(
                    "ok", true,
                    "audioDurationMs", 5000,
                    "beatCount", 8,
                    "beats", List.of(0.0, 0.5),
                    "audioUrl", "/api/video/media/u_7/tts.mp3",
                    "audioWords", List.of(),
                    "sampleTimes", List.of(1.0)
            ));

            applyService.resyncNarratedScenesTimingParallel(7L, "vproj_bgm", "zh-CN-XiaoxiaoNeural", 120, 0, "vjob_c1", "");
            verify(repo, times(0)).updateSceneTiming(anyLong(), anyString(), anyInt(), any(), anyString(), anyInt(), any(), any());
        } finally {
            applyService.shutdown();
        }
    }
}
