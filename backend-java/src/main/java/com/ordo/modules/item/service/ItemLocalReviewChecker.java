package com.ordo.modules.item.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * Package-private deterministic local review rules for content items (zero LLM cost).
 */
final class ItemLocalReviewChecker {

    private static final Pattern PLACEHOLDER_RE = Pattern.compile("\\[待补充[：:]");
    private static final Pattern EXAGGERATED_RE = Pattern.compile("(100[%％]|保证|稳赚|全网第一|永久免费|完全免费|零风险)");
    private static final Pattern CONCISE_MODE_RE = Pattern.compile("极简|短卡|每日一题");

    List<Map<String, Object>> runLocalReviewChecks(
            String rawTitle,
            String rawBody,
            List<String> boundSourceIds,
            List<Map<String, Object>> allSources,
            Map<String, Object> profile,
            Map<String, Object> aiMeta
    ) {
        String title = rawTitle == null ? "" : rawTitle;
        String body = rawBody == null ? "" : rawBody;
        List<String> sourceIds = boundSourceIds == null ? List.of() : boundSourceIds;
        List<Map<String, Object>> sources = allSources == null ? List.of() : allSources;

        List<Map<String, Object>> checks = new ArrayList<>();
        if (title.trim().isEmpty() || body.trim().isEmpty()) {
            checks.add(check("blocker", "标题和正文不能为空。"));
        }
        if (PLACEHOLDER_RE.matcher(body).find()) {
            checks.add(check("blocker", "正文仍有“[待补充：…]”占位内容，请写成真实内容后再确认。"));
        }
        if (!body.isEmpty() && body.length() < 80) {
            checks.add(check("warning", "正文较短，请确认是否讲清问题、步骤和适用范围。"));
        }
        if (EXAGGERATED_RE.matcher(title + "\n" + body).find()) {
            checks.add(check("warning", "发现可能夸大或需证据支持的用语，请逐一核实。这不是平台完整合规检测。"));
        }
        if (sourceIds.isEmpty()) {
            checks.add(check("warning", "没有关联参考资料，请自行核实事实依据。"));
        }

        Map<String, Map<String, Object>> sourceById = new LinkedHashMap<>();
        for (Map<String, Object> s : sources) {
            sourceById.put(String.valueOf(s.get("id")), s);
        }
        boolean usesBuiltin = sourceIds.stream()
                .map(sourceById::get)
                .anyMatch(s -> s != null && "builtin".equals(s.get("kind")));
        if (usesBuiltin) {
            checks.add(check("warning", "引用了内置演示资料，不是外部权威证据；正式发布前请替换或自行验证。"));
        }

        boolean weakGrounded = false;
        if (aiMeta != null) {
            Object g = aiMeta.get("groundedness");
            if ("weak".equals(g) || "ungrounded".equals(g)) {
                weakGrounded = true;
            }
            if (aiMeta.get("evidence") instanceof Map<?, ?> ev && "weak".equals(ev.get("grade"))) {
                weakGrounded = true;
            }
        }
        if (weakGrounded) {
            checks.add(check(
                    "warning",
                    "本稿是在「资料依据偏弱」情况下经确认生成的弱依据草稿，存在较多通用表述或未充分佐证的内容，发布前请务必逐条人工核实事实与数据。"
            ));
        }

        if (checks.stream().noneMatch(c -> "blocker".equals(c.get("level")))) {
            checks.add(check("pass", "基础完整性检查通过；不代表事实、版权或平台审核通过。"));
        }

        if (aiMeta != null && aiMeta.get("citations") instanceof List<?> citations && !citations.isEmpty()) {
            List<Map<String, Object>> refPool = new ArrayList<>();
            if (!sourceIds.isEmpty()) {
                for (String sid : sourceIds) {
                    Map<String, Object> s = sourceById.get(sid);
                    if (s != null) {
                        refPool.add(s);
                    }
                }
            } else {
                refPool.addAll(sources);
            }
            StringBuilder hayBuilder = new StringBuilder();
            for (Map<String, Object> s : refPool) {
                hayBuilder.append(s.getOrDefault("title", "")).append(s.getOrDefault("content", ""));
            }
            String haystack = ItemServiceSupport.normalizeWhitespace(hayBuilder.toString());

            List<String> mismatchedQuotes = new ArrayList<>();
            for (Object cObj : citations) {
                if (cObj instanceof Map<?, ?> cm) {
                    String rawQuote = cm.get("quote") == null ? "" : String.valueOf(cm.get("quote"));
                    String q = ItemServiceSupport.normalizeWhitespace(rawQuote);
                    if (q.length() >= 2 && !haystack.contains(q)) {
                        mismatchedQuotes.add(rawQuote);
                    }
                }
            }
            if (!mismatchedQuotes.isEmpty()) {
                String sample = ItemServiceSupport.sliceUtf16(mismatchedQuotes.get(0), 24);
                checks.add(check(
                        "warning",
                        "引用原文核对异常：有 " + mismatchedQuotes.size() + " 条引文（如“" + sample + "”）未能在关联资料原文中找到精确原句，请发布前手工比对核实。"
                ));
            } else {
                checks.add(check("pass", "本地引用原文核对通过：AI 列出的引文摘录均存在于知识库原文中。"));
            }
        }

        if (aiMeta != null && aiMeta.get("cautions") instanceof List<?> cautions) {
            for (Object c : cautions) {
                if (c instanceof String msg && !msg.isEmpty()) {
                    checks.add(check("warning", msg));
                }
            }
        }

        int bodyPoints = body.codePointCount(0, body.length());
        String profileText = String.valueOf(profile != null ? profile.getOrDefault("positioning", "") : "") + "\n"
                + String.valueOf(profile != null ? profile.getOrDefault("tone", "") : "") + "\n"
                + String.valueOf(profile != null ? profile.getOrDefault("writingRules", "") : "");
        boolean conciseMode = CONCISE_MODE_RE.matcher(profileText).find();

        if (aiMeta != null) {
            if (!conciseMode && bodyPoints < 300) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），严重短于本次起草目标 400—650 字，缺少充分的步骤展开，请人工补充。"));
            } else if (!conciseMode && bodyPoints < 400) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），略低于本次起草目标 400—650 字，建议补充具体操作细节或使用注意。"));
            } else if (bodyPoints > 650) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），超出本次起草目标 400—650 字，建议精简冗余表述。"));
            }
        }

        checks.add(check("warning", "本次检查只运行本地文字规则，未调用 AI 核查，也未联网核查；请人工核实内容并按平台要求标注 AI 使用情况。"));
        return checks;
    }

    static Map<String, Object> check(String level, String message) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("level", level);
        c.put("message", message);
        return c;
    }
}
