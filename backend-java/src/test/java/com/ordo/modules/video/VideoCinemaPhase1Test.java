package com.ordo.modules.video;

import org.junit.jupiter.api.Test;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
}
