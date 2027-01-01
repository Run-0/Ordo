package com.ordo.modules.video;

import com.ordo.gateway.PythonVideoClient;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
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
        assertEquals(16, VideoExecutionSupport.VALID_VISUAL_MODES.size());
        for (String vm : new String[]{"poetic_atmosphere", "comic_storyboard", "mindmap_canvas", "quote_spotlight", "anatomy_exploded"}) {
            assertTrue(VideoExecutionSupport.VALID_VISUAL_MODES.contains(vm), "missing visualMode: " + vm);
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
    }
}
