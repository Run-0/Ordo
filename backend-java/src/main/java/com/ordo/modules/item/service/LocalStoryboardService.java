package com.ordo.modules.item.service;

import com.ordo.common.ApiException;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Zero-cost deterministic local video storyboard splitter and 6-block visual motion matcher.
 * Direct port of video-tts.mjs (normalizeMotion, inferMotionForScene, normalizeSpeechText, buildLocalStoryboard).
 */
@Service
public class LocalStoryboardService {

    public static final Set<String> VALID_MOTION_TYPES = Set.of(
            "highlight", "steps", "compare", "stat", "bars", "curve", "none"
    );

    private static final Pattern CODE_FENCE_RE = Pattern.compile("```[\\s\\S]*?```");
    private static final Pattern LATEX_FRAC_RE = Pattern.compile("\\\\frac\\{([^{}]+)\\}\\{([^{}]+)\\}");
    private static final Pattern LATEX_INT_BOUNDS_RE = Pattern.compile("\\\\int_\\{?([^{}\\s^]+)\\}?\\^\\{?([^{}\\s]+)\\}?");
    private static final Pattern LATEX_SQRT_RE = Pattern.compile("\\\\sqrt\\{([^{}]+)\\}");
    private static final Pattern UNICODE_INT_PI_RE = Pattern.compile("∫\\s*[₀0]\\s*\\^\\s*π");
    private static final Pattern UNICODE_INT_VAR_RE = Pattern.compile("∫\\s*[₀0]\\s*\\^\\s*([a-zA-Z0-9]+)");
    private static final Pattern PI_SQ_DIV_RE = Pattern.compile("π\\s*[²2]\\s*/\\s*(\\d+)");
    private static final Pattern PI_DIV_RE = Pattern.compile("π\\s*/\\s*(\\d+)");
    private static final Pattern TRIG_SQ_RE = Pattern.compile("(sin|cos|tan)\\s*(?:²|\\^2)\\s*([a-zA-Z])?", Pattern.CASE_INSENSITIVE);
    private static final Pattern MUL_RE = Pattern.compile("([a-zA-Z])\\s*[·*×]\\s*");
    private static final Pattern SQ_RE = Pattern.compile("([a-zA-Z0-9])\\s*(?:²|\\^2)");
    private static final Pattern CUBE_RE = Pattern.compile("([a-zA-Z0-9])\\s*(?:³|\\^3)");
    private static final Pattern POW_RE = Pattern.compile("\\^([a-zA-Z0-9]+)");
    private static final Pattern DIFF_RE = Pattern.compile("\\bd([xyzut])\\b");
    private static final Pattern TWO_I_RE = Pattern.compile("\\b2I\\b");
    private static final Pattern BRACKET_ANY_RE = Pattern.compile("【([^】]{1,14})】\\s*");
    private static final Pattern VAR_DIV_PAREN_RE = Pattern.compile("([a-zA-Z])\\s*/\\s*\\(([^)]+)\\)");
    private static final Pattern NUM_FRAC_RE = Pattern.compile("(\\d+)\\s*/\\s*(\\d+)");

    private static final Pattern COPY_SOURCE_LINE_RE = Pattern.compile("^复制.*源码[：:]?");
    private static final Pattern BRACKET_PREFIX_RE = Pattern.compile("^【[^】]{1,14}】");
    private static final Pattern BRACKET_CAPTURE_RE = Pattern.compile("^【([^】]{1,14})】\\s*([\\s\\S]*)$");
    private static final Pattern SENTENCE_SPLIT_RE = Pattern.compile("(?<=[。！？!?；;])");

    private static final Pattern METRIC_RE = Pattern.compile("(\\d+(?:\\.\\d+)?\\s*(?:%|倍|万|天|小时|分钟|元|步|个))");
    private static final Pattern SHORT_ANSWER_BADGE_RE = Pattern.compile("答案|结论|结果");
    private static final Pattern SHORT_ANSWER_SYM_RE = Pattern.compile("[0-9π²√]");
    private static final Pattern STEP_BADGE_RE = Pattern.compile("思路|步骤|推导|流程|方法");
    private static final Pattern STEP_SKIP_METRIC_RE = Pattern.compile("思路|步骤");
    private static final Pattern CURVE_RE = Pattern.compile("∫|积分|sin|cos|曲线|趋势|增长|复利|遗忘|走势|变化");
    private static final Pattern SIN_RE = Pattern.compile("sin", Pattern.CASE_INSENSITIVE);
    private static final Pattern COS_RE = Pattern.compile("cos", Pattern.CASE_INSENSITIVE);
    private static final Pattern DECAY_RE = Pattern.compile("遗忘|下降|衰减");
    private static final Pattern COMPARE_RE = Pattern.compile("误区|不要|千万别|而不是|相比|对比|负号|容易错|踩坑|注意");
    private static final Pattern METHOD_RE = Pattern.compile("思路|步骤|方法|公式|先.*再");

    public List<Map<String, Object>> buildLocalStoryboard(String title, String body) {
        String cleanTitle = title == null ? "" : title.trim();
        if (cleanTitle.isEmpty()) {
            cleanTitle = "知识要点分享";
        }
        String cleanBody = body == null ? "" : body.replaceAll("\\r\\n?", "\n").trim();
        if (cleanBody.isEmpty()) {
            throw ApiException.badRequest("当前正文为空，请先写一点正文内容或 AI 起草后再生成分镜。");
        }

        List<String> rawParagraphs = new ArrayList<>();
        for (String p : cleanBody.split("\\n{2,}")) {
            String trimmed = p.trim();
            if (!trimmed.isEmpty() && !COPY_SOURCE_LINE_RE.matcher(trimmed).find()) {
                rawParagraphs.add(trimmed);
            }
        }
        List<String> paragraphs = rawParagraphs.isEmpty() ? List.of(cleanBody) : rawParagraphs;
        List<Map<String, Object>> scenes = new ArrayList<>();

        List<String> bracketed = new ArrayList<>();
        for (String p : paragraphs) {
            if (BRACKET_PREFIX_RE.matcher(p).find()) {
                bracketed.add(p);
            }
        }

        if (bracketed.size() >= 2) {
            String firstContent = bracketed.get(0).replaceFirst("^【[^】]+】\\s*", "").trim();
            String openingVisual = trimPoint(cleanTitle.replaceAll("[｜|]", " "), 24);
            scenes.add(makeScene(
                    "开场",
                    openingVisual,
                    trimPoint(cleanTitle, 20),
                    cleanNarrationForSpeech("今天带你看一道高频题，" + cleanTitle.replaceAll("[｜|]", "，") + "。"),
                    inferMotionForScene("开场", openingVisual, cleanTitle, "", 0)
            ));

            int limit = Math.min(paragraphs.size(), 6);
            for (int i = 0; i < limit; i++) {
                String para = paragraphs.get(i);
                Matcher m = BRACKET_CAPTURE_RE.matcher(para);
                String label = m.matches() ? m.group(1).trim() : "要点";
                String rest = m.matches() ? m.group(2).trim() : para;
                if (rest.isEmpty()) {
                    continue;
                }
                List<String> sents = splitSentences(rest);
                boolean isShortFormula = rest.codePointCount(0, rest.length()) <= 42;
                String visualText = isShortFormula ? rest : trimPoint(sents.isEmpty() ? label : sents.get(0), 28);
                String narration = sliceUtf16(cleanNarrationForSpeech(label + "：" + rest), 140);
                scenes.add(makeScene(
                        trimPoint(label, 8),
                        visualText,
                        trimPoint(sents.isEmpty() ? label : sents.get(0), 18),
                        narration,
                        inferMotionForScene(label, visualText, rest, narration, scenes.size())
                ));
            }
            if (!firstContent.isEmpty() && scenes.size() == 1) {
                scenes.get(0).put("visualText", trimPoint(firstContent, 28));
            }
            return scenes.size() > 7 ? new ArrayList<>(scenes.subList(0, 7)) : scenes;
        }

        List<String> firstSents = splitSentences(paragraphs.get(0));
        String openNar = sliceUtf16(cleanNarrationForSpeech(firstSents.isEmpty() ? cleanTitle : firstSents.get(0)), 120);
        String titleVisual = trimPoint(cleanTitle, 22);
        scenes.add(makeScene(
                "开场",
                titleVisual,
                trimPoint(cleanTitle, 20),
                openNar,
                inferMotionForScene("开场", titleVisual, cleanTitle, openNar, 0)
        ));

        List<String> bodyBlocks = paragraphs.size() > 1
                ? paragraphs.subList(1, paragraphs.size())
                : (firstSents.size() > 1 ? firstSents.subList(1, firstSents.size()) : List.of());
        int pickedCount = Math.min(bodyBlocks.size(), 5);
        for (int idx = 0; idx < pickedCount; idx++) {
            String block = bodyBlocks.get(idx);
            List<String> sents = splitSentences(block);
            String shortAnchor = trimPoint(sents.isEmpty() ? block : sents.get(0), 22);
            String badge = idx == pickedCount - 1 ? "总结" : "第 " + (idx + 1) + " 步";
            String nar = sliceUtf16(cleanNarrationForSpeech(block), 140);
            scenes.add(makeScene(
                    badge,
                    shortAnchor,
                    shortAnchor,
                    nar,
                    inferMotionForScene(badge, shortAnchor, block, nar, scenes.size())
            ));
        }

        if (scenes.size() < 2) {
            String sumNar = sliceUtf16(cleanNarrationForSpeech(cleanBody), 140);
            scenes.add(makeScene(
                    "总结",
                    "核心回顾",
                    "核心回顾",
                    sumNar,
                    inferMotionForScene("总结", "核心回顾", cleanBody, sumNar, 1)
            ));
        }

        return scenes.size() > 7 ? new ArrayList<>(scenes.subList(0, 7)) : scenes;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> normalizeMotion(Map<String, Object> raw, Map<String, Object> fallback) {
        if (raw == null) {
            return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
        }
        String rawType = raw.get("type") instanceof String s ? s : "none";
        String type = VALID_MOTION_TYPES.contains(rawType) ? rawType : "none";
        if ("none".equals(type)) {
            return Map.of("type", "none");
        }

        if ("highlight".equals(type)) {
            String text = sliceUtf16(strOf(raw.get("text")).trim(), 44);
            if (text.isEmpty()) {
                return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
            }
            String keyword = sliceUtf16(strOf(raw.get("keyword")).trim(), 14);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "highlight");
            out.put("text", text);
            out.put("keyword", keyword);
            return out;
        }

        if ("steps".equals(type)) {
            List<String> items = new ArrayList<>();
            if (raw.get("items") instanceof List<?> list) {
                for (Object o : list) {
                    String s = sliceUtf16(strOf(o).trim(), 34);
                    if (!s.isEmpty()) {
                        items.add(s);
                        if (items.size() >= 4) {
                            break;
                        }
                    }
                }
            }
            if (items.isEmpty()) {
                return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "steps");
            out.put("items", items);
            return out;
        }

        if ("compare".equals(type)) {
            String leftText = sliceUtf16(strOf(raw.get("leftText")).trim(), 34);
            String rightText = sliceUtf16(strOf(raw.get("rightText")).trim(), 34);
            if (leftText.isEmpty() && rightText.isEmpty()) {
                return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
            }
            String leftLabel = sliceUtf16(strOf(raw.get("leftLabel")).trim(), 10);
            String rightLabel = sliceUtf16(strOf(raw.get("rightLabel")).trim(), 10);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "compare");
            out.put("leftLabel", leftLabel.isEmpty() ? "常见误区" : leftLabel);
            out.put("leftText", leftText.isEmpty() ? "凭感觉硬做" : leftText);
            out.put("rightLabel", rightLabel.isEmpty() ? "正确做法" : rightLabel);
            out.put("rightText", rightText.isEmpty() ? "按方法一步到位" : rightText);
            return out;
        }

        if ("stat".equals(type)) {
            String value = sliceUtf16(strOf(raw.get("value")).trim(), 14);
            if (value.isEmpty()) {
                return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
            }
            String label = sliceUtf16(strOf(raw.get("label")).trim(), 26);
            int percent = 82;
            Double parsedPct = parseFiniteDouble(raw.get("percent"));
            if (parsedPct != null) {
                percent = Math.max(10, Math.min(100, (int) Math.round(parsedPct)));
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "stat");
            out.put("value", value);
            out.put("label", label);
            out.put("percent", percent);
            return out;
        }

        if ("bars".equals(type)) {
            List<Map<String, Object>> items = new ArrayList<>();
            if (raw.get("items") instanceof List<?> list) {
                for (Object o : list) {
                    if (!(o instanceof Map<?, ?> m)) {
                        continue;
                    }
                    String label = sliceUtf16(strOf(m.get("label")).trim(), 10);
                    Double val = parseFiniteDouble(m.get("value"));
                    if (label.isEmpty() || val == null || val < 0) {
                        continue;
                    }
                    double clamped = Math.min(1_000_000.0, Math.round(val * 100.0) / 100.0);
                    String displayRaw = m.get("display") != null && !strOf(m.get("display")).trim().isEmpty()
                            ? strOf(m.get("display")).trim()
                            : (clamped == Math.floor(clamped) ? String.valueOf((long) clamped) : String.valueOf(clamped));
                    Map<String, Object> entry = new LinkedHashMap<>();
                    entry.put("label", label);
                    entry.put("value", clamped);
                    entry.put("display", sliceUtf16(displayRaw, 10));
                    items.add(entry);
                    if (items.size() >= 4) {
                        break;
                    }
                }
            }
            if (items.size() < 2) {
                return fallback != null ? normalizeMotion(fallback, null) : Map.of("type", "none");
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "bars");
            out.put("items", items);
            return out;
        }

        if ("curve".equals(type)) {
            List<Integer> points = new ArrayList<>();
            if (raw.get("points") instanceof List<?> rawPts) {
                for (Object o : rawPts) {
                    Double d = parseFiniteDouble(o);
                    if (d != null) {
                        points.add(Math.max(0, Math.min(100, (int) Math.round(d))));
                        if (points.size() >= 16) {
                            break;
                        }
                    }
                }
            }
            List<Integer> safePts = points.size() >= 4 ? points : List.of(12, 22, 38, 58, 76, 89, 96);
            boolean fill = !Boolean.FALSE.equals(raw.get("fill"));
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("type", "curve");
            out.put("title", sliceUtf16(strOf(raw.get("title")).trim(), 22));
            out.put("xLabel", sliceUtf16(strOf(raw.get("xLabel")).trim(), 10));
            out.put("yLabel", sliceUtf16(strOf(raw.get("yLabel")).trim(), 10));
            out.put("points", safePts);
            out.put("fill", fill);
            return out;
        }

        return Map.of("type", "none");
    }

    public Map<String, Object> inferMotionForScene(String badge, String visualText, String rawText, String narration, int index) {
        String badgeStr = badge == null ? "" : badge.trim();
        String display = visualText == null ? "" : visualText.trim();
        String source = !strOf(rawText).trim().isEmpty()
                ? rawText.trim()
                : (!display.isEmpty() ? display : strOf(narration).trim());
        if (source.isEmpty()) {
            return Map.of("type", "none");
        }

        // 1. Opening hook -> highlight
        if (index == 0) {
            String text = trimPoint(display.isEmpty() ? source : display, 26);
            return normalizeMotion(Map.of(
                    "type", "highlight",
                    "text", text,
                    "keyword", pickKeywordFromText(text)
            ), null);
        }

        // 2. Conclusion / Answer / Big Stat
        Matcher metricMatcher = METRIC_RE.matcher(source);
        boolean hasMetric = metricMatcher.find();
        boolean isShortAnswer = SHORT_ANSWER_BADGE_RE.matcher(badgeStr).find()
                || (source.codePointCount(0, source.length()) <= 14 && SHORT_ANSWER_SYM_RE.matcher(source).find());
        if (isShortAnswer) {
            String val = trimPoint(display.isEmpty() ? source : display, 12);
            return normalizeMotion(Map.of(
                    "type", "stat",
                    "value", val,
                    "label", badgeStr.isEmpty() ? "核心结论" : badgeStr,
                    "percent", 94
            ), null);
        }
        if (hasMetric && !STEP_SKIP_METRIC_RE.matcher(badgeStr).find()) {
            String matchedVal = metricMatcher.group(1);
            int pct = 84;
            if (matchedVal.contains("%")) {
                String numOnly = matchedVal.replaceAll("[^0-9.]", "");
                try {
                    pct = Math.max(18, Math.min(100, (int) Math.round(Double.parseDouble(numOnly))));
                } catch (NumberFormatException ignored) {
                    pct = 84;
                }
            }
            return normalizeMotion(Map.of(
                    "type", "stat",
                    "value", matchedVal.replaceAll("\\s+", ""),
                    "label", trimPoint(!display.isEmpty() ? display : (!badgeStr.isEmpty() ? badgeStr : source), 20),
                    "percent", pct
            ), null);
        }

        // 3. Explicit steps/method badge with >= 2 clauses
        List<String> stepClauses = new ArrayList<>();
        for (String clause : source.split("[。！？；;→\\n]+")) {
            String c = clause.trim();
            if (c.length() >= 3) {
                stepClauses.add(c);
            }
        }
        if (STEP_BADGE_RE.matcher(badgeStr).find() && stepClauses.size() >= 2) {
            List<String> items = new ArrayList<>();
            for (int i = 0; i < Math.min(stepClauses.size(), 4); i++) {
                items.add(trimPoint(stepClauses.get(i), 26));
            }
            return normalizeMotion(Map.of("type", "steps", "items", items), null);
        }

        // 4. Curve / trend / integral area
        if (CURVE_RE.matcher(source).find()) {
            List<Integer> points = List.of(12, 20, 32, 48, 66, 82, 92, 97);
            String xLabel = "进程";
            if (SIN_RE.matcher(source).find()) {
                points = List.of(0, 31, 59, 81, 95, 100, 95, 81, 59, 31, 0);
                xLabel = "0 → π";
            } else if (COS_RE.matcher(source).find()) {
                points = List.of(100, 92, 71, 42, 16, 4, 16, 42, 71, 92, 100);
                xLabel = "0 → 2π";
            } else if (DECAY_RE.matcher(source).find()) {
                points = List.of(100, 74, 56, 44, 36, 31, 28, 26);
                xLabel = "时间";
            }
            Map<String, Object> curve = new LinkedHashMap<>();
            curve.put("type", "curve");
            curve.put("title", trimPoint(!display.isEmpty() ? display : (!badgeStr.isEmpty() ? badgeStr : "趋势变化"), 20));
            curve.put("xLabel", xLabel);
            curve.put("yLabel", "");
            curve.put("points", points);
            curve.put("fill", true);
            return normalizeMotion(curve, null);
        }

        // 5. Pitfall / Comparison -> compare card
        if (COMPARE_RE.matcher(source).find()) {
            List<String> clauses = new ArrayList<>();
            for (String s : source.split("[，。！？；;]+")) {
                String c = s.trim();
                if (!c.isEmpty()) {
                    clauses.add(c);
                }
            }
            String leftText = trimPoint(clauses.isEmpty() ? source : clauses.get(0), 24);
            String rightText = trimPoint(clauses.size() > 1 ? clauses.get(1) : "先拆解关键条件再执行", 24);
            Map<String, Object> cmp = new LinkedHashMap<>();
            cmp.put("type", "compare");
            cmp.put("leftLabel", "容易忽略");
            cmp.put("leftText", leftText);
            cmp.put("rightLabel", "正确做法");
            cmp.put("rightText", rightText);
            return normalizeMotion(cmp, null);
        }

        // 6. General multi-step methodology -> steps
        if (stepClauses.size() >= 2 || METHOD_RE.matcher(badgeStr + " " + source).find()) {
            List<String> parts;
            if (stepClauses.size() >= 2) {
                parts = stepClauses;
            } else {
                parts = new ArrayList<>();
                for (String s : source.split("[，,：:]+")) {
                    String c = s.trim();
                    if (!c.isEmpty()) {
                        parts.add(c);
                    }
                }
            }
            List<String> items = new ArrayList<>();
            for (int i = 0; i < Math.min(parts.size(), 4); i++) {
                items.add(trimPoint(parts.get(i), 26));
            }
            if (items.size() >= 2) {
                return normalizeMotion(Map.of("type", "steps", "items", items), null);
            }
        }

        // 7. Default fallback -> highlight
        String text = trimPoint(display.isEmpty() ? source : display, 26);
        return normalizeMotion(Map.of(
                "type", "highlight",
                "text", text,
                "keyword", pickKeywordFromText(text)
        ), null);
    }

    public String cleanNarrationForSpeech(String raw) {
        return normalizeSpeechText(raw);
    }

    public String normalizeSpeechText(String raw) {
        String s = raw == null ? "" : raw.replaceAll("\\r\\n?", "\n");
        s = CODE_FENCE_RE.matcher(s).replaceAll(" ");
        s = LATEX_FRAC_RE.matcher(s).replaceAll("$2 分之 $1");
        s = LATEX_INT_BOUNDS_RE.matcher(s).replaceAll("从 $1 到 $2 的定积分 ");
        s = s.replace("\\int", "积分 ");
        s = s.replace("\\mathrm{d}", "d ");
        s = s.replace("\\pi", "派");
        s = s.replace("\\infty", "无穷大");
        s = LATEX_SQRT_RE.matcher(s).replaceAll("根号下 $1");
        s = s.replace("\\cdot", " 乘以 ");
        s = s.replace("\\times", " 乘以 ");
        s = s.replace("\\sin", "sin ");
        s = s.replace("\\cos", "cos ");
        s = s.replace("\\tan", "tan ");
        s = s.replace("\\ln", "自然对数 ");
        s = s.replaceAll("[$\\\\{}]", " ");

        s = UNICODE_INT_PI_RE.matcher(s).replaceAll("从 0 到派的定积分 ");
        s = UNICODE_INT_VAR_RE.matcher(s).replaceAll("从 0 到 $1 的定积分 ");
        s = s.replace("∫", "积分 ");
        s = PI_SQ_DIV_RE.matcher(s).replaceAll("$1 分之派的平方");
        s = PI_DIV_RE.matcher(s).replaceAll("$1 分之派");
        s = s.replace("π", "派");
        Matcher trigMatcher = TRIG_SQ_RE.matcher(s);
        StringBuilder trigBuf = new StringBuilder();
        while (trigMatcher.find()) {
            String fn = trigMatcher.group(1);
            String v = trigMatcher.group(2) == null ? "" : trigMatcher.group(2);
            String repl = (fn + " " + v + " 的平方").replaceAll("\\s+", " ");
            trigMatcher.appendReplacement(trigBuf, Matcher.quoteReplacement(repl));
        }
        trigMatcher.appendTail(trigBuf);
        s = trigBuf.toString();

        s = MUL_RE.matcher(s).replaceAll("$1 乘以 ");
        s = SQ_RE.matcher(s).replaceAll("$1 的平方");
        s = CUBE_RE.matcher(s).replaceAll("$1 的立方");
        s = POW_RE.matcher(s).replaceAll(" 的 $1 次方");
        s = s.replace("∞", "无穷大");
        s = s.replace("√", "根号 ");
        s = s.replace("≤", " 小于等于 ");
        s = s.replace("≥", " 大于等于 ");
        s = s.replace("≠", " 不等于 ");
        s = s.replace("≈", " 约等于 ");
        s = s.replace("±", " 正负 ");
        s = DIFF_RE.matcher(s).replaceAll("d $1");
        s = TWO_I_RE.matcher(s).replaceAll("2 倍的 I");

        s = s.replaceAll("【\\s*原题\\s*】\\s*", "先看原题，");
        s = s.replaceAll("【\\s*(?:简单)?思路\\s*】\\s*", "解题思路很简单，");
        s = s.replaceAll("【\\s*(?:最终)?答案\\s*】\\s*", "最终答案就是，");
        s = BRACKET_ANY_RE.matcher(s).replaceAll("$1，");

        s = s.replaceAll("[#*_`~<>|]", " ");
        s = s.replaceAll("\\[\\d+]", "");
        s = VAR_DIV_PAREN_RE.matcher(s).replaceAll("$1 除以 $2");
        s = NUM_FRAC_RE.matcher(s).replaceAll("$2 分之 $1");
        return s.replaceAll("\\s+", " ").trim();
    }

    private static Map<String, Object> makeScene(
            String badge,
            String visualText,
            String headline,
            String narration,
            Map<String, Object> motion
    ) {
        Map<String, Object> scene = new LinkedHashMap<>();
        scene.put("badge", badge);
        scene.put("visualText", visualText);
        scene.put("headline", headline);
        scene.put("points", List.of());
        scene.put("narration", narration);
        scene.put("motion", motion);
        return scene;
    }

    private static List<String> splitSentences(String paragraph) {
        List<String> out = new ArrayList<>();
        if (paragraph == null || paragraph.isEmpty()) {
            return out;
        }
        for (String part : SENTENCE_SPLIT_RE.split(paragraph)) {
            String trimmed = part.trim();
            if (!trimmed.isEmpty()) {
                out.add(trimmed);
            }
        }
        return out;
    }

    private static String pickKeywordFromText(String text) {
        String clean = text == null ? "" : text.trim();
        if (clean.isEmpty()) {
            return "";
        }
        List<String> parts = new ArrayList<>();
        for (String p : clean.split("[｜|：:，,、\\s]+")) {
            String t = p.trim();
            if (!t.isEmpty()) {
                parts.add(t);
            }
        }
        if (parts.isEmpty()) {
            return "";
        }
        String candidate = parts.size() > 1 ? parts.get(parts.size() - 1) : parts.get(0);
        return sliceCodePoints(candidate, 8);
    }

    private static String trimPoint(String text, int maxLen) {
        String clean = text == null ? "" : text.replaceAll("\\s+", " ").trim();
        int cpCount = clean.codePointCount(0, clean.length());
        if (cpCount <= maxLen) {
            return clean;
        }
        return sliceCodePoints(clean, maxLen - 1) + "…";
    }

    private static String sliceCodePoints(String s, int maxCp) {
        if (s == null || s.isEmpty() || maxCp <= 0) {
            return "";
        }
        int cpCount = s.codePointCount(0, s.length());
        if (cpCount <= maxCp) {
            return s;
        }
        int endIndex = s.offsetByCodePoints(0, maxCp);
        return s.substring(0, endIndex);
    }

    private static String sliceUtf16(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        return s.length() <= maxLen ? s : s.substring(0, maxLen);
    }

    private static String strOf(Object v) {
        return v == null ? "" : String.valueOf(v);
    }

    private static Double parseFiniteDouble(Object v) {
        if (v instanceof Number n) {
            double d = n.doubleValue();
            return Double.isFinite(d) ? d : null;
        }
        if (v instanceof String s && !s.isBlank()) {
            try {
                double d = Double.parseDouble(s.trim());
                return Double.isFinite(d) ? d : null;
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }
}
