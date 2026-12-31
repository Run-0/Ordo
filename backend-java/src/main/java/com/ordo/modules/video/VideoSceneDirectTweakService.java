package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;
import static com.ordo.modules.video.VideoSceneHistoryMemory.extractRejectedMemory;
import static com.ordo.modules.video.VideoSceneHistoryMemory.prependHistorySnapshot;

/**
 * 0-Token deterministic text & layout direct tweak service.
 * Allows non-developer creators to fix on-screen typos/numbers and nudge stage scale/position
 * without invoking any LLM, while archiving previous versions and running local QC + preview render.
 */
final class VideoSceneDirectTweakService {

    private static final int MAX_CODE_CHARS = 64_000;
    private static final int MAX_TEXT_EDITS = 40;
    private static final int MAX_EDIT_TEXT_LEN = 400;
    private static final double MIN_SCALE = 0.75;
    private static final double MAX_SCALE = 1.25;
    private static final int MAX_OFFSET_PX = 160;
    private static final int MAX_CUE_INDEX = 64;

    private static final ObjectMapper JSON = new ObjectMapper();

    private static final Pattern EXISTING_LAYOUT_STYLE_RE = Pattern.compile(
            "(?is)\\s*<style\\s+id=[\"']ordo-user-layout-tweak[\"'][^>]*>.*?</style>\\s*"
    );
    private static final Pattern SCRIPT_OR_STYLE_BLOCK_RE = Pattern.compile(
            "(?is)(<script\\b[^>]*>.*?</script>|<style\\b[^>]*>.*?</style>|<title\\b[^>]*>.*?</title>|<noscript\\b[^>]*>.*?</noscript>)"
    );
    private static final Pattern SCRIPT_BLOCK_RE = Pattern.compile(
            "(?is)(<script\\b[^>]*>)(.*?)(</script>)"
    );
    private static final Pattern JS_STRING_LITERAL_RE = Pattern.compile(
            "\"(?:\\\\.|[^\"\\\\\\r\\n])*\"|'(?:\\\\.|[^'\\\\\\r\\n])*'|`(?:\\\\.|[^`\\\\])*`"
    );
    private static final Pattern HTML_TAG_OR_TEXT_RE = Pattern.compile(
            "(?s)(<[^>]+>)|([^<]+)"
    );
    private static final Pattern FORBIDDEN_REPLACEMENT_RE = Pattern.compile(
            "(?i)(<\\s*/?\\s*script\\b|javascript\\s*:|\\bon(?:error|load|click|mouseover)\\s*=|\\beval\\s*\\(|\\bnew\\s+Function\\b|\\bfetch\\s*\\(|\\bXMLHttpRequest\\b|<\\s*(?:iframe|object|embed)\\b)"
    );
    private static final Pattern PLAIN_NUMBER_RE = Pattern.compile("^-?\\d+(?:\\.\\d+)?$");

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPreviewAndStyleService previewService;

    VideoSceneDirectTweakService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPreviewAndStyleService previewService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.previewService = previewService;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> directTweakScene(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String existingCode = stringVal(scene.get("codeContent")).trim();
        if (existingCode.isBlank()) {
            throw ApiException.badRequest("该段落尚未生成画面，请先生成预览。");
        }
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));

        List<Map<String, Object>> textEdits = extractTextEdits(body);
        Map<String, Object> layoutTweaks = body != null && body.get("layoutTweaks") instanceof Map<?, ?> m
                ? (Map<String, Object>) m
                : null;
        Object rawCameraTweaks = body != null ? body.get("cameraTweaks") : null;
        if (textEdits.isEmpty() && layoutTweaks == null && rawCameraTweaks == null) {
            throw ApiException.badRequest("请先修改至少一处画面文字、布局或分句运镜参数。");
        }

        List<String> summaryParts = new ArrayList<>();
        String patched = existingCode;
        int totalReplacements = 0;

        // Apply occurrence-indexed text edits from highest occurrence downward so earlier replacements never shift later indices
        List<Map<String, Object>> orderedEdits = new ArrayList<>(textEdits);
        orderedEdits.sort((a, b) -> {
            boolean aAll = "all".equalsIgnoreCase(stringVal(a.get("scope")).trim());
            boolean bAll = "all".equalsIgnoreCase(stringVal(b.get("scope")).trim());
            if (aAll != bAll) return aAll ? 1 : -1;
            Integer oa = parseOptionalInt(a.get("occurrence"));
            Integer ob = parseOptionalInt(b.get("occurrence"));
            if (oa != null && ob != null) return Integer.compare(ob, oa);
            return 0;
        });

        for (Map<String, Object> edit : orderedEdits) {
            String from = stringVal(edit.get("from"));
            String to = stringVal(edit.get("to"));
            String scope = stringVal(edit.get("scope")).trim().toLowerCase(Locale.ROOT);
            if (scope.isBlank()) scope = "text";
            Integer occurrence = parseOptionalInt(edit.get("occurrence"));
            if (from.isEmpty() || from.equals(to)) continue;
            if (from.length() > MAX_EDIT_TEXT_LEN || to.length() > MAX_EDIT_TEXT_LEN) {
                throw ApiException.badRequest("单条替换文字长度不能超过 400 字。");
            }
            if (FORBIDDEN_REPLACEMENT_RE.matcher(to).find()) {
                throw ApiException.badRequest("替换内容包含不安全脚本字符，已被拦截。");
            }

            PatchResult pr = "all".equals(scope)
                    ? replaceAcrossTextAndScript(patched, from, to)
                    : replaceInHtmlTextNodes(patched, from, to, occurrence);
            patched = pr.code;
            totalReplacements += pr.count;
            if (pr.count > 0 && summaryParts.size() < 4) {
                summaryParts.add(truncateText(from, 16) + "→" + truncateText(to, 16));
            }
        }

        boolean layoutChanged = false;
        if (layoutTweaks != null) {
            String beforeLayout = patched;
            LayoutSpec spec = parseLayoutSpec(layoutTweaks);
            patched = applyLayoutStyleOverride(patched, spec);
            layoutChanged = !patched.equals(beforeLayout);
            if (layoutChanged) {
                String layoutDesc = describeLayoutSpec(spec);
                if (!layoutDesc.isBlank()) {
                    summaryParts.add(layoutDesc);
                } else {
                    summaryParts.add("恢复默认布局");
                }
            }
        }

        VideoCinemaOptions.CameraTweakResult camRes = VideoCinemaOptions.applyCameraTweaksToSubtitles(
                scene.get("subtitles"), rawCameraTweaks
        );
        if (camRes.changed() && !camRes.summary().isBlank()) {
            summaryParts.add(camRes.summary());
        }
        boolean codeChanged = !patched.equals(existingCode) && (totalReplacements > 0 || layoutChanged);
        if (!codeChanged && !camRes.changed()) {
            throw ApiException.badRequest("未检测到有效的文字、布局或运镜修改。");
        }
        if (patched.length() > MAX_CODE_CHARS) {
            throw ApiException.badRequest("修改后的画面代码超过 64KB 安全上限，请缩短替换文字。");
        }

        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        int previewFps = body != null && body.get("previewFps") instanceof Number n
                ? Math.max(10, Math.min(30, n.intValue()))
                : 30;

        Map<String, Object> pPayload = VideoPreviewAndStyleService.buildPreviewPayload(
                userId, projectId, project, scene, aspectRatio, style, previewFps
        );
        pPayload.put("code", patched);
        if (camRes.changed()) {
            pPayload.put("subtitles", camRes.subtitles());
        }
        pPayload.put("versioned", true);

        Map<String, Object> prevRes;
        try {
            prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }

        List<Map<String, Object>> nextHistory = codeChanged
                ? prependHistorySnapshot(scene, existingCode)
                : (scene.get("codeHistory") instanceof List<?> oldH ? (List<Map<String, Object>>) oldH : List.of());
        if (camRes.changed()) {
            repository.updateSceneSubtitles(userId, sceneId, camRes.subtitles());
        }
        Map<String, Object> freshQc = new LinkedHashMap<>(
                prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
        );
        String summaryLabel = summaryParts.isEmpty()
                ? "文字与布局直改"
                : "文字与布局直改: " + String.join("；", summaryParts);
        freshQc.put("appliedInstruction", truncateText(summaryLabel, 240));
        freshQc.put("isDirectTweak", true);
        List<String> carryNeg = extractRejectedMemory(scene);
        if (!carryNeg.isEmpty()) {
            freshQc.put("rejectedMemory", carryNeg);
        }

        boolean l1Passed = !(freshQc.get("level1") instanceof Map<?, ?> l1) || !Boolean.FALSE.equals(l1.get("passed"));
        String nextStatus = l1Passed ? "CODE_READY" : "QC_WARN";

        repository.updateSceneCodeAndPreview(
                userId,
                sceneId,
                patched,
                scene.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                freshQc,
                prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                stringVal(prevRes.get("contactSheetUrl")),
                stringVal(prevRes.get("blindContactSheetUrl")),
                stringVal(prevRes.get("previewClipUrl")),
                nextStatus,
                nextHistory
        );

        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        String previewVideoUrl = previewService.tryAutoStitchFullPreview(userId, projectId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("scene", updatedScene);
        out.put("previewFps", previewFps);
        out.put("replacements", totalReplacements);
        out.put("layoutChanged", layoutChanged);
        out.put("appliedSummary", summaryLabel);
        if (!previewVideoUrl.isBlank()) {
            out.put("previewVideoUrl", previewVideoUrl);
        }
        return out;
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> extractTextEdits(Map<String, Object> body) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (body == null || !(body.get("textEdits") instanceof List<?> list)) return out;
        for (Object item : list) {
            if (item instanceof Map<?, ?> m) {
                out.add((Map<String, Object>) m);
                if (out.size() >= MAX_TEXT_EDITS) break;
            }
        }
        return out;
    }

    private static Integer parseOptionalInt(Object val) {
        if (val instanceof Number n) return n.intValue();
        if (val instanceof String s && !s.isBlank()) {
            try {
                return Integer.parseInt(s.trim());
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }

    static String escapeHtmlText(String s) {
        return s.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;");
    }

    static PatchResult replaceInHtmlTextNodes(String html, String from, String to, Integer targetOccurrence) {
        String safeTo = escapeHtmlText(to);
        String escapedFrom = escapeHtmlText(from);
        Matcher blockMatcher = SCRIPT_OR_STYLE_BLOCK_RE.matcher(html);
        StringBuilder out = new StringBuilder(html.length() + 64);
        int lastEnd = 0;
        int[] seen = new int[]{0};
        int[] replaced = new int[]{0};
        while (blockMatcher.find()) {
            String nonScript = html.substring(lastEnd, blockMatcher.start());
            out.append(replaceTextSegments(nonScript, from, escapedFrom, safeTo, targetOccurrence, seen, replaced));
            out.append(blockMatcher.group(1));
            lastEnd = blockMatcher.end();
        }
        if (lastEnd < html.length()) {
            out.append(replaceTextSegments(html.substring(lastEnd), from, escapedFrom, safeTo, targetOccurrence, seen, replaced));
        }
        return new PatchResult(out.toString(), replaced[0]);
    }

    private static String replaceTextSegments(
            String chunk,
            String rawFrom,
            String escapedFrom,
            String safeTo,
            Integer targetOccurrence,
            int[] seen,
            int[] replaced
    ) {
        Matcher m = HTML_TAG_OR_TEXT_RE.matcher(chunk);
        StringBuilder sb = new StringBuilder(chunk.length());
        while (m.find()) {
            if (m.group(1) != null) {
                sb.append(m.group(1));
            } else {
                String text = m.group(2);
                String needle = text.contains(rawFrom) ? rawFrom : (!escapedFrom.equals(rawFrom) && text.contains(escapedFrom) ? escapedFrom : null);
                if (needle == null) {
                    sb.append(text);
                } else {
                    sb.append(replaceOccurrencesInText(text, needle, safeTo, targetOccurrence, seen, replaced));
                }
            }
        }
        return sb.toString();
    }

    private static String replaceOccurrencesInText(
            String text,
            String needle,
            String replacement,
            Integer targetOccurrence,
            int[] seen,
            int[] replaced
    ) {
        StringBuilder sb = new StringBuilder(text.length());
        int pos = 0;
        int idx;
        while ((idx = text.indexOf(needle, pos)) >= 0) {
            sb.append(text, pos, idx);
            if (targetOccurrence == null || seen[0] == targetOccurrence) {
                sb.append(replacement);
                replaced[0]++;
            } else {
                sb.append(needle);
            }
            seen[0]++;
            pos = idx + needle.length();
        }
        sb.append(text, pos, text.length());
        return sb.toString();
    }

    static PatchResult replaceAcrossTextAndScript(String html, String from, String to) {
        PatchResult textRes = replaceInHtmlTextNodes(html, from, to, null);
        String cur = textRes.code;
        int count = textRes.count;

        boolean numericReplace = PLAIN_NUMBER_RE.matcher(from).matches() && PLAIN_NUMBER_RE.matcher(to).matches();
        Matcher scriptMatcher = SCRIPT_BLOCK_RE.matcher(cur);
        StringBuilder out = new StringBuilder(cur.length() + 64);
        int lastEnd = 0;
        while (scriptMatcher.find()) {
            out.append(cur, lastEnd, scriptMatcher.start());
            String openTag = scriptMatcher.group(1);
            String body = scriptMatcher.group(2);
            String closeTag = scriptMatcher.group(3);

            int[] scriptHits = new int[]{0};
            String patchedBody = replaceInsideJsStrings(body, from, to, scriptHits);
            if (numericReplace) {
                Pattern numTokenRe = Pattern.compile("(?<![\\w.$])" + Pattern.quote(from) + "(?![\\w.$])");
                Matcher nm = numTokenRe.matcher(patchedBody);
                StringBuilder nsb = new StringBuilder(patchedBody.length());
                int nPos = 0;
                while (nm.find()) {
                    nsb.append(patchedBody, nPos, nm.start()).append(to);
                    scriptHits[0]++;
                    nPos = nm.end();
                }
                nsb.append(patchedBody, nPos, patchedBody.length());
                patchedBody = nsb.toString();
            }
            count += scriptHits[0];
            out.append(openTag).append(patchedBody).append(closeTag);
            lastEnd = scriptMatcher.end();
        }
        if (lastEnd < cur.length()) {
            out.append(cur, lastEnd, cur.length());
        }
        return new PatchResult(out.toString(), count);
    }

    private static String replaceInsideJsStrings(String scriptBody, String from, String to, int[] hits) {
        Matcher sm = JS_STRING_LITERAL_RE.matcher(scriptBody);
        StringBuilder sb = new StringBuilder(scriptBody.length());
        int lastEnd = 0;
        while (sm.find()) {
            sb.append(scriptBody, lastEnd, sm.start());
            String lit = sm.group();
            char quote = lit.charAt(0);
            String inner = lit.substring(1, lit.length() - 1);
            if (inner.contains(from)) {
                String safeJsTo = escapeForJsLiteral(to, quote);
                String nextInner = inner.replace(from, safeJsTo);
                if (!nextInner.equals(inner)) {
                    hits[0] += countSubstring(inner, from);
                }
                sb.append(quote).append(nextInner).append(quote);
            } else {
                sb.append(lit);
            }
            lastEnd = sm.end();
        }
        if (lastEnd < scriptBody.length()) {
            sb.append(scriptBody, lastEnd, scriptBody.length());
        }
        return sb.toString();
    }

    private static String escapeForJsLiteral(String s, char quote) {
        String escaped = s.replace("\\", "\\\\")
                .replace("\r", "")
                .replace("\n", "\\n")
                .replace("</", "<\\/");
        if (quote == '"') escaped = escaped.replace("\"", "\\\"");
        else if (quote == '\'') escaped = escaped.replace("'", "\\'");
        else if (quote == '`') escaped = escaped.replace("`", "\\`").replace("${", "\\${");
        return escaped;
    }

    private static int countSubstring(String str, String sub) {
        int c = 0;
        int idx = 0;
        while ((idx = str.indexOf(sub, idx)) >= 0) {
            c++;
            idx += sub.length();
        }
        return c;
    }

    static LayoutSpec parseLayoutSpec(Map<String, Object> raw) {
        LayoutValues global = parseLayoutValues(raw != null && raw.get("global") instanceof Map<?, ?> m ? m : null);
        Map<Integer, LayoutValues> cues = new TreeMap<>();
        if (raw != null && raw.get("cues") instanceof Map<?, ?> rawCues) {
            for (Map.Entry<?, ?> entry : rawCues.entrySet()) {
                Integer cueIdx = parseOptionalInt(entry.getKey());
                if (cueIdx == null || cueIdx < 0 || cueIdx > MAX_CUE_INDEX) continue;
                if (entry.getValue() instanceof Map<?, ?> cm) {
                    LayoutValues lv = parseLayoutValues(cm);
                    if (!lv.isDefault()) {
                        cues.put(cueIdx, lv);
                    }
                }
            }
        }
        return new LayoutSpec(global, cues);
    }

    private static LayoutValues parseLayoutValues(Map<?, ?> m) {
        if (m == null) return LayoutValues.DEFAULT;
        double scale = 1.0;
        if (m.get("scale") instanceof Number n && Double.isFinite(n.doubleValue())) {
            scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, n.doubleValue()));
        }
        int offsetX = 0;
        if (m.get("offsetX") instanceof Number n && Double.isFinite(n.doubleValue())) {
            offsetX = Math.max(-MAX_OFFSET_PX, Math.min(MAX_OFFSET_PX, (int) Math.round(n.doubleValue())));
        }
        int offsetY = 0;
        if (m.get("offsetY") instanceof Number n && Double.isFinite(n.doubleValue())) {
            offsetY = Math.max(-MAX_OFFSET_PX, Math.min(MAX_OFFSET_PX, (int) Math.round(n.doubleValue())));
        }
        scale = Math.round(scale * 100.0) / 100.0;
        return new LayoutValues(scale, offsetX, offsetY);
    }

    static String applyLayoutStyleOverride(String html, LayoutSpec spec) {
        String cleaned = EXISTING_LAYOUT_STYLE_RE.matcher(html).replaceAll("\n").trim();
        if (spec.isDefault()) {
            return cleaned;
        }
        String globalSelector;
        if (cleaned.contains("data-ordo-cue")) {
            globalSelector = "[data-ordo-cue]";
        } else if (cleaned.contains("ordo-cue")) {
            globalSelector = ".ordo-cue";
        } else {
            globalSelector = "body > :not([data-ordo-backdrop]):not(.ordo-backdrop):not(#ordo-host-subtitle-zone):not([data-ordo-host-subtitle=\"true\"]):not(style):not(script)";
        }

        String metaJson;
        try {
            metaJson = JSON.writeValueAsString(spec.toJsonMap()).replace("*/", "");
        } catch (Exception ex) {
            metaJson = "{}";
        }
        StringBuilder css = new StringBuilder();
        css.append("<style id=\"ordo-user-layout-tweak\">\n");
        css.append("/*ORDO_LAYOUT:").append(metaJson).append("*/\n");
        if (!spec.global.isDefault()) {
            css.append(globalSelector)
                    .append(" { translate: ")
                    .append(spec.global.offsetX).append("px ").append(spec.global.offsetY)
                    .append("px !important; scale: ")
                    .append(String.format(Locale.ROOT, "%.2f", spec.global.scale))
                    .append(" !important; transform-origin: 50% 50% !important; }\n");
        }
        for (Map.Entry<Integer, LayoutValues> entry : spec.cues.entrySet()) {
            LayoutValues lv = entry.getValue();
            css.append("[data-ordo-cue=\"").append(entry.getKey()).append("\"]")
                    .append(" { translate: ")
                    .append(lv.offsetX).append("px ").append(lv.offsetY)
                    .append("px !important; scale: ")
                    .append(String.format(Locale.ROOT, "%.2f", lv.scale))
                    .append(" !important; transform-origin: 50% 50% !important; }\n");
        }
        css.append("</style>");

        String block = css.toString();
        int headClose = indexOfIgnoreCase(cleaned, "</head>");
        if (headClose >= 0) {
            return cleaned.substring(0, headClose) + "\n" + block + "\n" + cleaned.substring(headClose);
        }
        int bodyClose = indexOfIgnoreCase(cleaned, "</body>");
        if (bodyClose >= 0) {
            return cleaned.substring(0, bodyClose) + "\n" + block + "\n" + cleaned.substring(bodyClose);
        }
        return cleaned + "\n" + block;
    }

    private static int indexOfIgnoreCase(String haystack, String needle) {
        return haystack.toLowerCase(Locale.ROOT).lastIndexOf(needle.toLowerCase(Locale.ROOT));
    }

    private static String describeLayoutSpec(LayoutSpec spec) {
        List<String> parts = new ArrayList<>();
        if (!spec.global.isDefault()) {
            parts.add("整段" + formatLayoutValues(spec.global));
        }
        for (Map.Entry<Integer, LayoutValues> e : spec.cues.entrySet()) {
            if (parts.size() >= 3) break;
            parts.add("第" + (e.getKey() + 1) + "句" + formatLayoutValues(e.getValue()));
        }
        return String.join("、", parts);
    }

    private static String formatLayoutValues(LayoutValues lv) {
        List<String> items = new ArrayList<>();
        if (Math.abs(lv.scale - 1.0) > 0.001) {
            items.add("缩放" + Math.round(lv.scale * 100) + "%");
        }
        if (lv.offsetY != 0) {
            items.add((lv.offsetY < 0 ? "上移" : "下移") + Math.abs(lv.offsetY) + "px");
        }
        if (lv.offsetX != 0) {
            items.add((lv.offsetX < 0 ? "左移" : "右移") + Math.abs(lv.offsetX) + "px");
        }
        return String.join("/", items);
    }

    record PatchResult(String code, int count) {}

    record LayoutValues(double scale, int offsetX, int offsetY) {
        static final LayoutValues DEFAULT = new LayoutValues(1.0, 0, 0);

        boolean isDefault() {
            return Math.abs(scale - 1.0) <= 0.001 && offsetX == 0 && offsetY == 0;
        }

        Map<String, Object> toJsonMap() {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("scale", scale);
            m.put("offsetX", offsetX);
            m.put("offsetY", offsetY);
            return m;
        }
    }

    record LayoutSpec(LayoutValues global, Map<Integer, LayoutValues> cues) {
        boolean isDefault() {
            return global.isDefault() && cues.isEmpty();
        }

        Map<String, Object> toJsonMap() {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("global", global.toJsonMap());
            Map<String, Object> cueMap = new LinkedHashMap<>();
            for (Map.Entry<Integer, LayoutValues> e : cues.entrySet()) {
                cueMap.put(String.valueOf(e.getKey()), e.getValue().toJsonMap());
            }
            m.put("cues", cueMap);
            return m;
        }
    }
}
