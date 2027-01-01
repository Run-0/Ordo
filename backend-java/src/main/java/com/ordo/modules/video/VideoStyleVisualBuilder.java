package com.ordo.modules.video;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import static com.ordo.modules.video.VideoExecutionSupport.stringVal;

/**
 * 0-Token visual custom style sanitizer and deterministic Markdown spec builder.
 * Validates hex colors, typography tone, subtitle style, and local atmosphere textures.
 */
final class VideoStyleVisualBuilder {

    private static final Pattern HEX_PATTERN = Pattern.compile("^#[0-9a-fA-F]{6}$");

    private VideoStyleVisualBuilder() {
    }

    static String sanitizeHex(Object raw, String fallback) {
        String s = stringVal(raw).trim().toUpperCase();
        return HEX_PATTERN.matcher(s).matches() ? s : fallback;
    }

    private static double hexLuminance(String hex) {
        String h = hex.substring(1);
        double r = Integer.parseInt(h.substring(0, 2), 16) / 255.0;
        double g = Integer.parseInt(h.substring(2, 4), 16) / 255.0;
        double b = Integer.parseInt(h.substring(4, 6), 16) / 255.0;
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }

    private static String hexToRgba(String hex, double alpha) {
        String h = hex.substring(1);
        int r = Integer.parseInt(h.substring(0, 2), 16);
        int g = Integer.parseInt(h.substring(2, 4), 16);
        int b = Integer.parseInt(h.substring(4, 6), 16);
        return String.format("rgba(%d, %d, %d, %.2f)", r, g, b, alpha);
    }

    private static String shiftHex(String hex, int delta) {
        String h = hex.substring(1);
        int r = Math.max(0, Math.min(255, Integer.parseInt(h.substring(0, 2), 16) + delta));
        int g = Math.max(0, Math.min(255, Integer.parseInt(h.substring(2, 4), 16) + delta));
        int b = Math.max(0, Math.min(255, Integer.parseInt(h.substring(4, 6), 16) + delta));
        return String.format("#%02X%02X%02X", r, g, b);
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> sanitizeVisualMeta(Map<?, ?> rawMeta) {
        Map<String, Object> raw = rawMeta != null ? (Map<String, Object>) rawMeta : Map.of();

        String bg0 = "#0B1221";
        String bg1 = "#162238";
        String bg2 = "#090E1A";
        if (raw.get("bgStops") instanceof List<?> stops && !stops.isEmpty()) {
            bg0 = sanitizeHex(stops.get(0), bg0);
            bg1 = stops.size() > 1 ? sanitizeHex(stops.get(1), shiftHex(bg0, 12)) : shiftHex(bg0, 12);
            bg2 = stops.size() > 2 ? sanitizeHex(stops.get(2), shiftHex(bg0, -8)) : shiftHex(bg0, -8);
        }

        String rawTone = stringVal(raw.get("tone")).trim().toLowerCase();
        boolean isLight = "light".equals(rawTone) || (!"dark".equals(rawTone) && hexLuminance(bg0) > 0.52);
        String tone = isLight ? "light" : "dark";

        String textPrimary = sanitizeHex(raw.get("textPrimary"), isLight ? "#1C1917" : "#F8FAFC");
        String textSecondary = sanitizeHex(raw.get("textSecondary"), isLight ? "#57534E" : "#94A3B8");
        String accent = sanitizeHex(raw.get("accent"), isLight ? "#DC2626" : "#F59E0B");
        String fontTone = "serif".equalsIgnoreCase(stringVal(raw.get("fontTone")).trim()) ? "serif" : "sans";
        String subtitleStyle = VideoCinemaOptions.normalizeSubtitleStyle(raw.get("subtitleStyle"));
        int bpm = raw.get("defaultBpm") instanceof Number n ? Math.max(70, Math.min(165, n.intValue())) : (isLight ? 96 : 112);

        Map<String, Object> atmosphere = new LinkedHashMap<>();
        if (raw.get("atmosphere") instanceof Map<?, ?> atmoRaw) {
            boolean vignette = Boolean.TRUE.equals(atmoRaw.get("vignette"));
            boolean glow = Boolean.TRUE.equals(atmoRaw.get("glow"));
            boolean halftone = Boolean.TRUE.equals(atmoRaw.get("halftone"));
            boolean filmGrain = Boolean.TRUE.equals(atmoRaw.get("filmGrain"));
            boolean scanlines = Boolean.TRUE.equals(atmoRaw.get("scanlines"));
            boolean paperFiber = Boolean.TRUE.equals(atmoRaw.get("paperFiber"));
            boolean anyOn = vignette || glow || halftone || filmGrain || scanlines || paperFiber;
            atmosphere.put("enabled", anyOn);
            atmosphere.put("vignette", vignette);
            atmosphere.put("glow", glow);
            atmosphere.put("halftone", halftone);
            atmosphere.put("filmGrain", filmGrain);
            atmosphere.put("scanlines", scanlines);
            atmosphere.put("paperFiber", paperFiber);
        } else {
            atmosphere.put("enabled", false);
        }

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("category", "custom");
        out.put("bgStops", List.of(bg0, bg1, bg2));
        out.put("surface", isLight ? "rgba(255, 255, 255, 0.92)" : hexToRgba(bg1, 0.86));
        out.put("surfaceBorder", hexToRgba(textPrimary, isLight ? 0.14 : 0.22));
        out.put("textPrimary", textPrimary);
        out.put("textSecondary", textSecondary);
        out.put("accent", accent);
        out.put("gridColor", hexToRgba(textPrimary, isLight ? 0.06 : 0.07));
        out.put("cardRadius", "serif".equals(fontTone) ? "10px" : "16px");
        out.put("tone", tone);
        out.put("fontTone", fontTone);
        out.put("defaultBgmId", bpm >= 120 ? "pulse-minimal-120" : "warm-study-96");
        out.put("defaultBpm", bpm);
        out.put("subtitleStyle", subtitleStyle);
        out.put("atmosphere", atmosphere);
        return out;
    }

    @SuppressWarnings("unchecked")
    static String buildDeterministicMarkdown(String name, Map<String, Object> meta) {
        List<String> bgStops = meta.get("bgStops") instanceof List<?> l && l.size() >= 3
                ? List.of(stringVal(l.get(0)), stringVal(l.get(1)), stringVal(l.get(2)))
                : List.of("#0B1221", "#162238", "#090E1A");
        String textPrimary = stringVal(meta.get("textPrimary"));
        String textSecondary = stringVal(meta.get("textSecondary"));
        String accent = stringVal(meta.get("accent"));
        boolean isLight = "light".equals(stringVal(meta.get("tone")));
        boolean isSerif = "serif".equals(stringVal(meta.get("fontTone")));
        int bpm = meta.get("defaultBpm") instanceof Number n ? n.intValue() : 112;

        List<String> atmoLabels = new ArrayList<>();
        if (meta.get("atmosphere") instanceof Map<?, ?> atmo && Boolean.TRUE.equals(atmo.get("enabled"))) {
            if (Boolean.TRUE.equals(atmo.get("vignette"))) atmoLabels.add("电影暗角");
            if (Boolean.TRUE.equals(atmo.get("glow"))) atmoLabels.add("径向微光");
            if (Boolean.TRUE.equals(atmo.get("filmGrain"))) atmoLabels.add("胶片颗粒");
            if (Boolean.TRUE.equals(atmo.get("scanlines"))) atmoLabels.add("CRT扫描线");
            if (Boolean.TRUE.equals(atmo.get("halftone"))) atmoLabels.add("印刷点阵");
            if (Boolean.TRUE.equals(atmo.get("paperFiber"))) atmoLabels.add("宣纸纤维");
        }
        String atmoDesc = atmoLabels.isEmpty() ? "纯净无纹理底幕" : "自动叠加 " + String.join(" / ", atmoLabels);

        return "# Ordo Style Spec: " + name + "\n\n"
                + "## 1. 材质与空间层次\n"
                + "- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` " + (isLight ? "浅色通透" : "深色电影") + "底幕，" + atmoDesc + "。\n"
                + "- 配色与材质自由服务于当前镜头画法，保持大留白与主体焦点，不强行画卡片框。\n\n"
                + "## 2. 配色逻辑\n"
                + "- 背景渐变：`" + bgStops.get(0) + "` → `" + bgStops.get(1) + "` → `" + bgStops.get(2) + "`\n"
                + "- 主文字与主线条：`" + textPrimary + "`（`var(--ink)`），次级标注：`" + textSecondary + "`（`var(--muted)`）\n"
                + "- 唯一强调色：`" + accent + "`（`var(--accent)`）\n\n"
                + "## 3. 字体与排印\n"
                + "- 标题优先使用 `" + (isSerif ? "var(--font-display)`（典雅衬线宋体）" : "var(--font-sans)`（现代无衬线粗体）")
                + "，数字与刻度使用 `var(--font-mono)`；" + (isLight ? "严禁浅底写白字。" : "保持高对比可读。") + "\n\n"
                + "## 4. 运动与节奏\n"
                + "- 默认节奏 " + bpm + " BPM，结合 `OrdoMotion.spring` / `OrdoMotion.camera` 平滑推进，禁止画面静止超过 1.0 秒。\n\n"
                + "## 5. 反空心卡片禁令\n"
                + "- 严禁画并排空心文字卡片框、禁止重写 `:root` 变量、禁止 CSS `transition` / `@keyframes` / `backdrop-filter`。";
    }
}
