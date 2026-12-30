package com.ordo.modules.video;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.UnaryOperator;

import static com.ordo.modules.video.VideoExecutionSupport.extractAppliedInstruction;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;

/**
 * Shared helpers for scene code version snapshots, M+/M- edit memory hygiene,
 * selected cue index parsing, and QC metadata preservation.
 */
final class VideoSceneHistoryMemory {

    private VideoSceneHistoryMemory() {
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> readCodeHistory(Map<String, Object> scene) {
        List<Map<String, Object>> history = new ArrayList<>();
        if (scene != null && scene.get("codeHistory") instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> m) {
                    history.add((Map<String, Object>) m);
                }
            }
        }
        return history;
    }

    static Map<String, Object> buildHistorySnapshot(Map<String, Object> scene, String codeContent, String appliedInstruction) {
        Map<String, Object> snap = new LinkedHashMap<>();
        snap.put("codeVersion", scene.getOrDefault("codeVersion", 1));
        snap.put("codeContent", codeContent);
        snap.put("sfxEvents", scene.getOrDefault("sfxEvents", List.of()));
        snap.put("qcReport", scene.getOrDefault("qcReport", Map.of()));
        snap.put("previewFrames", scene.getOrDefault("previewFrames", List.of()));
        snap.put("contactSheetUrl", stringVal(scene.get("contactSheetUrl")));
        snap.put("blindContactSheetUrl", stringVal(scene.get("blindContactSheetUrl")));
        snap.put("previewClipUrl", stringVal(scene.get("previewClipUrl")));
        snap.put("status", stringVal(scene.get("status")));
        snap.put("instruction", (appliedInstruction == null || appliedInstruction.isBlank()) ? "初版生成" : appliedInstruction);
        snap.put("savedAt", Instant.now().toString());
        return snap;
    }

    static List<Map<String, Object>> prependHistorySnapshot(Map<String, Object> scene, String existingCode) {
        List<Map<String, Object>> nextHistory = new ArrayList<>();
        if (existingCode != null && !existingCode.isBlank()) {
            nextHistory.add(buildHistorySnapshot(scene, existingCode, extractAppliedInstruction(scene)));
        }
        for (Map<String, Object> item : readCodeHistory(scene)) {
            if (nextHistory.size() >= 8) break;
            nextHistory.add(item);
        }
        return nextHistory;
    }

    static Map<String, Object> preserveQcMetadata(Map<String, Object> scene, Map<String, Object> freshQc) {
        Map<String, Object> mergedQc = new LinkedHashMap<>(freshQc != null ? freshQc : Map.of());
        mergedQc.remove("previewWarning");
        mergedQc.remove("previewStyleStale");
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> oldQc) {
            for (String key : List.of("userIntent", "isAutoVlmRefine", "qcDismissed", "level2Vlm", "attempts", "qcAttempts")) {
                if (oldQc.containsKey(key) && !mergedQc.containsKey(key)) {
                    mergedQc.put(key, oldQc.get(key));
                }
            }
        }
        String prevApplied = extractAppliedInstruction(scene);
        if (!prevApplied.isBlank()) mergedQc.put("appliedInstruction", prevApplied);
        List<String> prevNeg = extractRejectedMemory(scene);
        if (!prevNeg.isEmpty()) mergedQc.put("rejectedMemory", prevNeg);
        return mergedQc;
    }

    static boolean isPreviewStyleStale(Map<String, Object> scene) {
        return scene != null
                && scene.get("qcReport") instanceof Map<?, ?> qc
                && Boolean.TRUE.equals(qc.get("previewStyleStale"));
    }

    static List<Integer> extractSelectedCueIndices(Map<String, Object> body, Map<String, Object> scene) {
        if (body == null) return List.of();
        Object raw = body.get("selectedCueIndices");
        if (!(raw instanceof List<?> list) || list.isEmpty()) {
            return List.of();
        }
        int maxCues = (scene != null && scene.get("subtitles") instanceof List<?> subs) ? subs.size() : 0;
        Set<Integer> seen = new LinkedHashSet<>();
        for (Object item : list) {
            if (item instanceof Boolean) continue;
            int idx;
            if (item instanceof Number n) {
                idx = n.intValue();
            } else {
                try {
                    idx = Integer.parseInt(String.valueOf(item).trim());
                } catch (NumberFormatException ex) {
                    continue;
                }
            }
            if (idx < 0) continue;
            if (maxCues > 0 && idx >= maxCues) continue;
            seen.add(idx);
            if (seen.size() >= 12) break;
        }
        List<Integer> sorted = new ArrayList<>(seen);
        Collections.sort(sorted);
        return sorted;
    }

    static List<String> extractRejectedMemory(Map<String, Object> scene) {
        List<String> out = new ArrayList<>();
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> qc && qc.get("rejectedMemory") instanceof List<?> list) {
            for (Object item : list) {
                String s = stringVal(item).trim();
                if (!s.isBlank() && !out.contains(s)) {
                    out.add(s);
                }
                if (out.size() >= 3) break;
            }
        }
        return out;
    }

    static String extractPositiveMemoryIntent(Map<?, ?> qc, String fallbackInstruction) {
        if (qc != null) {
            String explicitIntent = stringVal(qc.get("userIntent")).trim();
            if (!explicitIntent.isBlank()) {
                return explicitIntent;
            }
            if (Boolean.TRUE.equals(qc.get("isAutoVlmRefine"))) {
                return "";
            }
        }
        String raw = stringVal(fallbackInstruction).trim();
        if (raw.isBlank() || "初版生成".equals(raw)) {
            return "";
        }
        // Legacy VLM refine entries already persisted in DB: keep ONLY the user's explicit focus line,
        // never re-inject stale machine audit diagnostics into M+!
        if (raw.startsWith("VLM精修:") || raw.startsWith("VLM 看图精修") || raw.contains("【VLM 视觉导演看图精修指令")) {
            int focusIdx = raw.indexOf("用户重点关注：");
            if (focusIdx >= 0) {
                String tail = raw.substring(focusIdx + "用户重点关注：".length()).trim();
                int endIdx = tail.indexOf('\n');
                if (endIdx >= 0) {
                    tail = tail.substring(0, endIdx).trim();
                }
                int vlmConcIdx = tail.indexOf("视觉审片结论：");
                if (vlmConcIdx >= 0) {
                    tail = tail.substring(0, vlmConcIdx).trim();
                }
                return tail;
            }
            return "";
        }
        return raw;
    }

    static List<String> collectAppliedMemory(Map<String, Object> scene, int maxItems) {
        List<String> chron = new ArrayList<>();
        if (scene == null) return chron;
        Object rawHist = scene.get("codeHistory");
        if (rawHist instanceof List<?> hist) {
            for (int i = hist.size() - 1; i >= 0; i--) {
                if (hist.get(i) instanceof Map<?, ?> m) {
                    Map<?, ?> snapQc = m.get("qcReport") instanceof Map<?, ?> q ? q : null;
                    String ins = extractPositiveMemoryIntent(snapQc, stringVal(m.get("instruction")));
                    Object ver = m.get("codeVersion");
                    if (!ins.isBlank()) {
                        String label = (ver != null ? ("v" + ver + ": ") : "") + truncateText(ins, 180);
                        if (!chron.contains(label)) chron.add(label);
                    }
                }
            }
        }
        Map<?, ?> curQc = scene.get("qcReport") instanceof Map<?, ?> q ? q : null;
        String cur = extractPositiveMemoryIntent(curQc, extractAppliedInstruction(scene));
        if (!cur.isBlank()) {
            Object ver = scene.get("codeVersion");
            String label = (ver != null ? ("v" + ver + ": ") : "") + truncateText(cur, 180);
            if (!chron.contains(label)) chron.add(label);
        }
        if (chron.size() > maxItems) {
            return new ArrayList<>(chron.subList(chron.size() - maxItems, chron.size()));
        }
        return chron;
    }

    static boolean isChecklistFixInstruction(Map<?, ?> qc, String instruction) {
        if (qc != null && Boolean.TRUE.equals(qc.get("isChecklistFix"))) {
            return true;
        }
        String raw = stringVal(instruction).trim();
        return raw.startsWith("请仅针对以下质检清单精准修复")
                || raw.startsWith("请根据上一轮质检反馈修复");
    }

    static int countActiveQcIssues(Map<?, ?> qc) {
        if (qc == null) return 0;
        Set<String> seen = new LinkedHashSet<>();
        Object rawL1 = qc.get("level1") instanceof Map<?, ?> l1 ? l1 : qc;
        if (rawL1 instanceof Map<?, ?> l1) {
            if (l1.get("issues") instanceof List<?> issues) {
                for (Object it : issues) {
                    if (it instanceof Map<?, ?> m) {
                        String key = !stringVal(m.get("userMessage")).isBlank()
                                ? stringVal(m.get("userMessage")).trim()
                                : stringVal(m.get("message")).trim();
                        if (!key.isBlank()) seen.add("i:" + key);
                    }
                }
            }
            if (l1.get("warnings") instanceof List<?> warnings) {
                for (Object it : warnings) {
                    if (it instanceof Map<?, ?> m) {
                        String key = !stringVal(m.get("userMessage")).isBlank()
                                ? stringVal(m.get("userMessage")).trim()
                                : stringVal(m.get("message")).trim();
                        if (!key.isBlank()) seen.add("w:" + key);
                    }
                }
            }
        }
        if (qc.get("level2Vlm") instanceof Map<?, ?> vlm
                && !Boolean.TRUE.equals(vlm.get("skipped"))
                && Boolean.FALSE.equals(vlm.get("passed"))) {
            int addedDefects = 0;
            if (vlm.get("defects") instanceof List<?> defects) {
                for (Object d : defects) {
                    if (d instanceof Map<?, ?> dm) {
                        String summary = !stringVal(dm.get("issue")).isBlank()
                                ? stringVal(dm.get("issue")).trim()
                                : stringVal(dm.get("fixInstruction")).trim();
                        if (!summary.isBlank()) {
                            seen.add("v:" + summary);
                            addedDefects++;
                            if (addedDefects >= 5) break;
                        }
                    }
                }
            }
            if (addedDefects == 0) {
                String fb = stringVal(vlm.get("feedback")).trim();
                if (!fb.isBlank()) seen.add("v:" + fb);
            }
        }
        return seen.size();
    }

    static Map<String, Object> buildHistoryMetaEntry(Map<?, ?> m, int idx, UnaryOperator<String> signUrl) {
        Map<String, Object> entry = new LinkedHashMap<>();
        entry.put("historyIndex", idx);
        entry.put("codeVersion", m.get("codeVersion"));
        String instruction = stringVal(m.get("instruction"));
        entry.put("instruction", instruction);
        entry.put("status", stringVal(m.get("status")));
        entry.put("savedAt", stringVal(m.get("savedAt")));
        String rawClip = stringVal(m.get("previewClipUrl")).trim();
        String rawSheet = stringVal(m.get("contactSheetUrl")).trim();
        String rawBlind = stringVal(m.get("blindContactSheetUrl")).trim();
        entry.put("hasPreview", !rawClip.isBlank());
        entry.put("previewClipUrl", rawClip.isBlank() ? "" : signUrl.apply(rawClip));
        entry.put("contactSheetUrl", rawSheet.isBlank() ? "" : signUrl.apply(rawSheet));
        entry.put("blindContactSheetUrl", rawBlind.isBlank() ? "" : signUrl.apply(rawBlind));
        if (m.get("previewFrames") instanceof List<?> histFrames && !histFrames.isEmpty()) {
            entry.put("previewFrames", histFrames.stream().map(f -> signUrl.apply(stringVal(f))).toList());
        }
        Map<?, ?> histQc = m.get("qcReport") instanceof Map<?, ?> q ? q : null;
        if (histQc != null) {
            String histPw = stringVal(histQc.get("previewWarning")).trim();
            if (!histPw.isBlank()) {
                entry.put("previewWarning", histPw);
            }
            entry.put("qcIssueCount", countActiveQcIssues(histQc));
            entry.put("isChecklistFix", isChecklistFixInstruction(histQc, instruction));
            entry.put("isDirectTweak", Boolean.TRUE.equals(histQc.get("isDirectTweak")));
        } else {
            entry.put("qcIssueCount", 0);
            entry.put("isChecklistFix", isChecklistFixInstruction(null, instruction));
            entry.put("isDirectTweak", false);
        }
        return entry;
    }

    static List<String> collectNegativeMemory(Map<String, Object> scene) {
        List<String> neg = new ArrayList<>(extractRejectedMemory(scene));
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> qc) {
            if (qc.get("level1") instanceof Map<?, ?> l1 && l1.get("issues") instanceof List<?> issues) {
                for (Object it : issues) {
                    if (it instanceof Map<?, ?> m) {
                        String code = stringVal(m.get("code"));
                        if ("SLOW_FRAME_PERF".equals(code)) {
                            String note = "性能避坑: 上版曾触发单帧过慢，请减少海量 SVG 滤镜/阴影与每帧 DOM 重建，改用轻量矢量节点与 CSS transform 动画";
                            if (!neg.contains(note)) neg.add(note);
                        } else if ("SUBTITLE_BAND_POLLUTION".equals(code)) {
                            String note = "构图避坑: 上版曾触发主体严重沉底侵入底部字幕带，请将核心主体上移至 y=40..840 舞台区，并避免镜头 zoom 与局部 scale 叠加过大";
                            if (!neg.contains(note)) neg.add(note);
                        } else if ("TEXT_OVERLAP".equals(code)) {
                            String note = "排版避坑: 上版曾触发多段文字重叠，请换用更稀疏清爽的版面结构，减少同屏卡片与标签数量并拉开元素间距";
                            if (!neg.contains(note)) neg.add(note);
                        } else if ("SAFE_AREA_OVERFLOW".equals(code)) {
                            String note = "安全区避坑: 上版曾触发文字或主体贴边溢出，请留足四周安全留白并控制主体尺寸在画布中心 80% 区域内";
                            if (!neg.contains(note)) neg.add(note);
                        }
                    }
                }
            }
            if (qc.get("level2Vlm") instanceof Map<?, ?> vlm
                    && !Boolean.TRUE.equals(vlm.get("skipped"))
                    && Boolean.FALSE.equals(vlm.get("passed"))) {
                String vlmNote = "视觉审片避坑: 上版视觉审片未通过，请简化复杂度、保持清晰的视觉层次与充足留白";
                if (!neg.contains(vlmNote)) neg.add(vlmNote);
            }
        }
        return neg.size() > 4 ? new ArrayList<>(neg.subList(0, 4)) : neg;
    }
}
