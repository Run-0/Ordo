package com.ordo.modules.importer.service;

import com.ordo.common.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;

import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class MetricsImporterServiceTest {

    private final MetricsImporterService service = new MetricsImporterService();

    @Test
    void parsesPastedXiaohongshuWebTableWithMultilineTitleAndUnits() {
        String raw = String.join("\n",
                "笔记标题\t曝光量\t观看量\t封面点击率\t点赞\t评论\t收藏\t涨粉\t人均观看时长",
                "待办越写越多？试试先分成这三类",
                "发布于2026-04-01 18:30\t1.5万\t2,300\t15.3%\t180\t22\t95\t14\t1分25秒",
                "用一页纸规划明天\t8000\t950\t11.8%\t60\t8\t30\t5\t0:42"
        );

        MetricsImporterService.ExtractedMetrics res = service.extractMetricsFromInput("", "", raw);
        assertEquals("table_paste", res.sourceKind());
        assertEquals(2, res.rows().size());

        Map<String, Object> r0 = res.rows().get(0);
        assertEquals("待办越写越多？试试先分成这三类", r0.get("title"));
        assertEquals("2026-04-01T10:30:00Z", r0.get("publishedAt"));
        assertEquals(15000, r0.get("impressions"));
        assertEquals(2300, r0.get("views"));
        assertEquals(0.153, (Double) r0.get("coverCtr"), 1e-6);
        assertEquals(180, r0.get("likes"));
        assertEquals(22, r0.get("comments"));
        assertEquals(95, r0.get("saves"));
        assertEquals(14, r0.get("newFollowers"));
        assertEquals(85, r0.get("avgWatchSeconds"));

        Map<String, Object> r1 = res.rows().get(1);
        assertEquals(42, r1.get("avgWatchSeconds"));
    }

    @Test
    void parsesGb18030CsvAndXlsxFile() throws Exception {
        String csv = "笔记标题,观看量,点赞,收藏,发布时间\n早起复盘清单,1200,88,45,2026年04月05日 09时15分\n";
        byte[] gbkBytes = csv.getBytes(Charset.forName("GB18030"));
        MetricsImporterService.ExtractedMetrics csvRes = service.extractMetricsFromInput(
                "xhs-export.csv",
                Base64.getEncoder().encodeToString(gbkBytes),
                ""
        );
        assertEquals("xiaohongshu_export", csvRes.sourceKind());
        assertEquals(1, csvRes.rows().size());
        assertEquals("早起复盘清单", csvRes.rows().get(0).get("title"));
        assertEquals("2026-04-05T01:15:00Z", csvRes.rows().get(0).get("publishedAt"));

        // Minimal valid XLSX archive
        String workbookXml = """
                <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
                  <sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>
                </workbook>
                """;
        String relsXml = """
                <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
                  <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
                </Relationships>
                """;
        String sharedStrings = """
                <sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                  <si><t>笔记标题</t></si>
                  <si><t>观看量</t></si>
                  <si><t>点赞</t></si>
                  <si><t>收藏</t></si>
                  <si><t>首次发布时间</t></si>
                  <si><t>极简一页纸工作法</t></si>
                </sst>
                """;
        String sheetXml = """
                <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                  <sheetData>
                    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>
                    <row r="2"><c r="A2" t="s"><v>5</v></c><c r="B2"><v>3600</v></c><c r="C2"><v>210</v></c><c r="D2"><v>130</v></c><c r="E2"><v>46113.5</v></c></row>
                  </sheetData>
                </worksheet>
                """;
        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("xl/workbook.xml", workbookXml.getBytes(StandardCharsets.UTF_8));
        files.put("xl/_rels/workbook.xml.rels", relsXml.getBytes(StandardCharsets.UTF_8));
        files.put("xl/sharedStrings.xml", sharedStrings.getBytes(StandardCharsets.UTF_8));
        files.put("xl/worksheets/sheet1.xml", sheetXml.getBytes(StandardCharsets.UTF_8));
        byte[] xlsx = DocumentImporterServiceTest.buildZip(files);

        MetricsImporterService.ExtractedMetrics xlsxRes = service.extractMetricsFromInput(
                "creator-metrics.xlsx",
                Base64.getEncoder().encodeToString(xlsx),
                ""
        );
        assertEquals(1, xlsxRes.rows().size());
        assertEquals("极简一页纸工作法", xlsxRes.rows().get(0).get("title"));
        assertEquals(3600, xlsxRes.rows().get(0).get("views"));
        assertNotNull(xlsxRes.rows().get(0).get("publishedAt"));
    }

    @Test
    void matchesRowsOneToOneByAliasPriorityAndBigramSimilarity() {
        List<Map<String, Object>> parsed = List.of(
                Map.of("rowIndex", 2, "title", "平台爆款标题：一页纸规划明天"),
                Map.of("rowIndex", 3, "title", "完全不相关的新外部记录")
        );
        List<Map<String, Object>> items = List.of(
                Map.of("id", "item-1", "title", "用一页纸规划明天", "publishedTitle", "平台爆款标题：一页纸规划明天", "status", "published", "archived", false),
                Map.of("id", "item-2", "title", "用一页纸规划明天", "publishedTitle", "", "status", "draft", "archived", true)
        );

        MetricsImporterService.MatchResult matched = service.matchImportedMetricRows(parsed, items);
        assertEquals(1, matched.matchedCount());
        assertEquals(1, matched.unmatchedCount());
        assertEquals("exact", matched.rows().get(0).get("matchType"));
        assertEquals("publishedTitle", matched.rows().get(0).get("matchedVia"));
        assertEquals("item-1", matched.rows().get(0).get("matchedItemId"));
        assertEquals("unmatched", matched.rows().get(1).get("matchType"));
        assertNull(matched.rows().get(1).get("matchedItemId"));
    }

    @Test
    void blocksXlsxZipBombAndMissingHeaders() {
        byte[] fiveMb = new byte[5 * 1024 * 1024];
        java.util.Arrays.fill(fiveMb, (byte) 'B');
        byte[] bombXlsx = DocumentImporterServiceTest.buildForgedZipBomb("xl/worksheets/sheet1.xml", fiveMb, 64);
        ApiException bombEx = assertThrows(ApiException.class, () ->
                service.extractMetricsFromInput("bomb.xlsx", Base64.getEncoder().encodeToString(bombXlsx), ""));
        assertEquals(HttpStatus.PAYLOAD_TOO_LARGE, bombEx.getStatus());

        ApiException headerEx = assertThrows(ApiException.class, () ->
                service.extractMetricsFromInput("", "", "列A,列B\n1,2"));
        assertEquals(HttpStatus.BAD_REQUEST, headerEx.getStatus());
    }
}
