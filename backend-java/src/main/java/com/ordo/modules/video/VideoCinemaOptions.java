package com.ordo.modules.video;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoSceneHistoryMemory.collectAppliedMemory;

/**
 * Resolves cinema visual options stored in project factBundle without requiring DB schema changes:
 * subtitleStyle (cinematic_serif | clean_sans | pill | none) and cross-segment sharedVisualCode.
 */
final class VideoCinemaOptions {

    static final Set<String> VALID_SUBTITLE_STYLES = Set.of(
            "cinematic_serif",
            "clean_sans",
            "pill",
            "cinema_bar",
            "karaoke_gold",
            "viral_pop",
            "marker_highlight",
            "editorial_mono",
            "none"
    );
    static final String DEFAULT_SUBTITLE_STYLE = "cinematic_serif";
    static final Set<String> VALID_VOICE_IDS = Set.of(
            "zh-CN-XiaoxiaoNeural",
            "zh-CN-XiaoxiaoNeural:warm",
            "zh-CN-YunxiNeural",
            "zh-CN-YunjianNeural",
            "zh-CN-YunjianNeural:cinema",
            "zh-TW-HsiaoChenNeural",
            "zh-TW-YunJheNeural",
            "en-US-AndrewMultilingualNeural",
            "en-US-AvaMultilingualNeural"
    );
    static final Map<String, String> LEGACY_VOICE_REMAP = Map.of(
            "zh-CN-XiaoyiNeural", "zh-CN-XiaoxiaoNeural:warm",
            "zh-CN-YunyangNeural", "zh-CN-YunjianNeural"
    );
    static final String DEFAULT_VOICE_ID = "zh-CN-XiaoxiaoNeural";
    static final Set<String> VALID_CAMERA_PRESETS = Set.of(
            "auto", "slow_push", "slow_pull", "drift_left", "drift_right",
            "focus_pull", "beat_pulse", "handheld_calm", "static"
    );
    static final Set<String> VALID_CUE_TRANSITIONS = Set.of(
            "blur_dissolve", "soft_slide", "zoom_through", "cut"
    );
    static final Map<String, String> CAMERA_LABELS = Map.of(
            "auto", "智能电影感",
            "slow_push", "缓推聚焦",
            "slow_pull", "缓拉全景",
            "drift_left", "左移视差",
            "drift_right", "右移视差",
            "focus_pull", "虚实拉焦",
            "beat_pulse", "节拍轻震",
            "handheld_calm", "呼吸微晃",
            "static", "静止锁定"
    );
    private static final Pattern HEX_COLOR_PATTERN = Pattern.compile("#[0-9a-fA-F]{6}\\b");
    private static final List<String> VFX_PRIMITIVE_TOKENS = List.of(
            "mountAtmosphere", "drawSmokeRibbon", "createParticleField", "drawParticles",
            "drawRadialGlow", "focusBlur", "noise2D", "fbm2D"
    );

    private VideoCinemaOptions() {
    }

    static String normalizeVoiceId(Object raw) {
        String clean = stringVal(raw).trim();
        String mapped = LEGACY_VOICE_REMAP.getOrDefault(clean, clean);
        return VALID_VOICE_IDS.contains(mapped) ? mapped : DEFAULT_VOICE_ID;
    }

    static String normalizeSubtitleStyle(Object raw) {
        String clean = stringVal(raw).trim().toLowerCase();
        return VALID_SUBTITLE_STYLES.contains(clean) ? clean : DEFAULT_SUBTITLE_STYLE;
    }

    static String resolveSubtitleStyle(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("subtitleStyle") != null) {
            String candidate = stringVal(body.get("subtitleStyle")).trim().toLowerCase();
            if (VALID_SUBTITLE_STYLES.contains(candidate)) {
                return candidate;
            }
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            String stored = stringVal(fb.get("subtitleStyle")).trim().toLowerCase();
            if (VALID_SUBTITLE_STYLES.contains(stored)) {
                return stored;
            }
        }
        return DEFAULT_SUBTITLE_STYLE;
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> enrichStyleMeta(Map<String, Object> style, Map<String, Object> project) {
        Map<String, Object> meta = new LinkedHashMap<>();
        if (style != null && style.get("meta") instanceof Map<?, ?> rawMeta) {
            meta.putAll((Map<String, Object>) rawMeta);
        }
        meta.put("subtitleStyle", resolveSubtitleStyle(null, project));
        return meta;
    }

    static String extractSharedVisualCode(Map<String, Object> project) {
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            return stringVal(fb.get("sharedVisualCode")).trim();
        }
        return "";
    }

    static String extractPilotStyleAnchor(Map<String, Object> firstScene, Map<String, Object> project) {
        if (firstScene == null) return "";
        String code = stringVal(firstScene.get("codeContent")).trim();
        if (code.isBlank()) return "";

        String aspectRatio = project != null && !stringVal(project.get("aspectRatio")).isBlank()
                ? stringVal(project.get("aspectRatio")).trim() : "16:9";
        String subStyle = resolveSubtitleStyle(null, project);

        Set<String> colors = new LinkedHashSet<>();
        Matcher cm = HEX_COLOR_PATTERN.matcher(code);
        while (cm.find() && colors.size() < 6) {
            colors.add(cm.group().toUpperCase());
        }

        List<String> vfx = new ArrayList<>();
        for (String token : VFX_PRIMITIVE_TOKENS) {
            if (code.contains(token)) vfx.add(token);
        }
        if (code.contains("<canvas")) vfx.add("Canvas2D");
        if (code.contains("<svg")) vfx.add("SVG");

        List<String> applied = collectAppliedMemory(firstScene, 2);
        List<String> parts = new ArrayList<>();
        parts.add("画幅:" + aspectRatio);
        parts.add("字幕:" + subStyle);
        if (!colors.isEmpty()) parts.add("主色:" + String.join(",", colors));
        if (!vfx.isEmpty()) parts.add("动效材质:" + String.join("/", vfx.subList(0, Math.min(5, vfx.size()))));
        if (!applied.isEmpty()) parts.add("首段已确认微调:" + String.join("；", applied));

        String anchor = "首段样片已确认视觉锚点（" + String.join("｜", parts)
                + "），后续段落须延续同一画风、配色与光影质感。";
        return anchor.length() > 280 ? anchor.substring(0, 280) : anchor;
    }

    static String composeEffectiveVisualBible(Map<String, Object> project, int sceneOrder) {
        if (project == null || !(project.get("factBundle") instanceof Map<?, ?> fb)) {
            return "";
        }
        String base = stringVal(fb.get("visualBible")).trim();
        if (sceneOrder <= 1) return base;
        String anchor = stringVal(fb.get("pilotStyleAnchor")).trim();
        if (anchor.isBlank() || base.contains(anchor)) return base;
        return base.isBlank() ? anchor : base + "\n" + anchor;
    }

    @SuppressWarnings("unchecked")
    static String persistPilotStyleAnchorIfPresent(
            VideoRepository repository,
            long userId,
            String projectId,
            Map<String, Object> project,
            Map<String, Object> firstScene
    ) {
        String anchor = extractPilotStyleAnchor(firstScene, project);
        if (anchor.isBlank() || repository == null || project == null) {
            return anchor;
        }
        Map<String, Object> factBundle = new LinkedHashMap<>(
                project.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        if (anchor.equals(stringVal(factBundle.get("pilotStyleAnchor")).trim())) {
            return anchor;
        }
        factBundle.put("pilotStyleAnchor", anchor);
        String status = stringVal(project.get("status")).isBlank() ? "STORYBOARD_READY" : stringVal(project.get("status"));
        repository.updateProjectFactsAndStatus(userId, projectId, factBundle, status);
        return anchor;
    }

    static String normalizeCameraPreset(Object raw) {
        String clean = stringVal(raw).trim().toLowerCase();
        return VALID_CAMERA_PRESETS.contains(clean) ? clean : "auto";
    }

    static String normalizeCueTransition(Object raw) {
        String clean = stringVal(raw).trim().toLowerCase();
        return VALID_CUE_TRANSITIONS.contains(clean) ? clean : "blur_dissolve";
    }

    record CameraTweakResult(boolean changed, List<Map<String, Object>> subtitles, String summary) {}

    @SuppressWarnings("unchecked")
    static CameraTweakResult applyCameraTweaksToSubtitles(Object rawSubtitles, Object rawCameraTweaks) {
        if (!(rawSubtitles instanceof List<?> subList) || subList.isEmpty() || !(rawCameraTweaks instanceof List<?> tweakList) || tweakList.isEmpty()) {
            return new CameraTweakResult(false, List.of(), "");
        }
        List<Map<String, Object>> nextSubs = new ArrayList<>();
        for (Object item : subList) {
            if (item instanceof Map<?, ?> m) {
                nextSubs.add(new LinkedHashMap<>((Map<String, Object>) m));
            }
        }
        if (nextSubs.isEmpty()) {
            return new CameraTweakResult(false, List.of(), "");
        }
        boolean changed = false;
        List<String> desc = new ArrayList<>();
        for (Object tObj : tweakList) {
            if (!(tObj instanceof Map<?, ?> tm)) continue;
            int idx = tm.get("cueIndex") instanceof Number n ? n.intValue() : -1;
            if (idx < 0 || idx >= nextSubs.size()) continue;
            Map<String, Object> cue = nextSubs.get(idx);
            String oldPreset = normalizeCameraPreset(cue.get("cameraPreset"));
            String oldTrans = normalizeCueTransition(cue.get("cueTransition"));
            String nextPreset = tm.containsKey("cameraPreset") ? normalizeCameraPreset(tm.get("cameraPreset")) : oldPreset;
            String nextTrans = tm.containsKey("cueTransition") ? normalizeCueTransition(tm.get("cueTransition")) : oldTrans;
            if (!nextPreset.equals(oldPreset) || !nextTrans.equals(oldTrans)) {
                cue.put("cameraPreset", nextPreset);
                cue.put("cueTransition", nextTrans);
                changed = true;
                if (desc.size() < 3) {
                    desc.add("第" + (idx + 1) + "句运镜:" + CAMERA_LABELS.getOrDefault(nextPreset, nextPreset));
                }
            }
        }
        return new CameraTweakResult(changed, nextSubs, String.join("、", desc));
    }
}
