package com.ordo.modules.item.service;

import com.ordo.common.ApiException;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class LocalStoryboardServiceTest {

    private final LocalStoryboardService service = new LocalStoryboardService();

    @Test
    void rejectsEmptyBody() {
        ApiException ex = assertThrows(ApiException.class, () -> service.buildLocalStoryboard("空标题", "   \n  "));
        assertEquals(400, ex.getStatus().value());
        assertTrue(ex.getMessage().contains("正文为空"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void parsesBracketedMathSectionsFiltersSourceLineAndNormalizesSpeech() {
        String body = """
                【原题】求定积分 ∫₀^π x·sin²x dx 的值。

                【简单思路】先用区间再现公式把 x 换元成 π-x；两式相加消掉 x，得到 2I = π ∫₀^π sin²x dx；再套华里士公式直接出结果。

                【最终答案】π²/4

                复制制图源码：$I = \\int_0^\\pi x \\sin^2 x \\mathrm{d}x$
                """;
        List<Map<String, Object>> scenes = service.buildLocalStoryboard("高数高频题｜区间再现秒杀", body);

        assertEquals(4, scenes.size());
        assertEquals("开场", scenes.get(0).get("badge"));
        assertEquals("highlight", ((Map<String, Object>) scenes.get(0).get("motion")).get("type"));

        // 原题 contains ∫ and sin -> curve motion
        assertEquals("原题", scenes.get(1).get("badge"));
        Map<String, Object> m1 = (Map<String, Object>) scenes.get(1).get("motion");
        assertEquals("curve", m1.get("type"));
        assertEquals("0 → π", m1.get("xLabel"));
        String nar1 = (String) scenes.get(1).get("narration");
        assertFalse(nar1.contains("∫"));
        assertFalse(nar1.contains("π"));
        assertTrue(nar1.contains("定积分"));

        // 简单思路 -> steps motion
        assertEquals("简单思路", scenes.get(2).get("badge"));
        Map<String, Object> m2 = (Map<String, Object>) scenes.get(2).get("motion");
        assertEquals("steps", m2.get("type"));
        assertTrue(((List<?>) m2.get("items")).size() >= 2);

        // 最终答案 -> stat motion, narration converts π²/4 -> 4 分之派的平方
        assertEquals("最终答案", scenes.get(3).get("badge"));
        Map<String, Object> m3 = (Map<String, Object>) scenes.get(3).get("motion");
        assertEquals("stat", m3.get("type"));
        assertEquals("π²/4", m3.get("value"));
        String nar3 = (String) scenes.get(3).get("narration");
        assertTrue(nar3.contains("4 分之派的平方"));

        // Ensure "复制制图源码" paragraph was filtered out
        assertTrue(scenes.stream().noneMatch(sc -> String.valueOf(sc.get("narration")).contains("复制制图源码")));
    }

    @Test
    void normalizesAllSixVisualBlocksAndRejectsUnknownTypes() {
        assertEquals("highlight", service.normalizeMotion(Map.of("type", "highlight", "text", "核心金句", "keyword", "金句"), null).get("type"));
        assertEquals("steps", service.normalizeMotion(Map.of("type", "steps", "items", List.of("第一步", "第二步")), null).get("type"));
        assertEquals("compare", service.normalizeMotion(Map.of("type", "compare", "leftText", "硬背", "rightText", "先理解"), null).get("type"));
        assertEquals("stat", service.normalizeMotion(Map.of("type", "stat", "value", "85%", "label", "完成率", "percent", 85), null).get("type"));
        assertEquals("bars", service.normalizeMotion(Map.of("type", "bars", "items", List.of(
                Map.of("label", "方案A", "value", 30, "display", "30%"),
                Map.of("label", "方案B", "value", 85, "display", "85%")
        )), null).get("type"));
        assertEquals("curve", service.normalizeMotion(Map.of("type", "curve", "title", "增长曲线", "points", List.of(10, 30, 60, 90)), null).get("type"));

        // Unknown / malicious motion type falls back to none
        assertEquals("none", service.normalizeMotion(Map.of("type", "hack_script", "evil", true), null).get("type"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void infersCompareAndStatAndHandlesSingleSentenceArticle() {
        Map<String, Object> cmp = service.inferMotionForScene("避坑", "常见误区", "千万别只列清单，而是先定下一步动作", "", 2);
        assertEquals("compare", cmp.get("type"));

        Map<String, Object> stat = service.inferMotionForScene("数据", "效率提升", "通过三分类方法实测每周节省 45% 的整理与规划时间", "", 2);
        assertEquals("stat", stat.get("type"));
        assertEquals("45%", stat.get("value"));
        assertEquals(45, stat.get("percent"));

        List<Map<String, Object>> single = service.buildLocalStoryboard("一页纸复盘", "只写最重要的一件事就够了。");
        assertEquals(2, single.size());
        assertEquals("开场", single.get(0).get("badge"));
        assertEquals("总结", single.get(1).get("badge"));
    }
}
