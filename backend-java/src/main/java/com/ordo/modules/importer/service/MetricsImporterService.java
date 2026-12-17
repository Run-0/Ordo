package com.ordo.modules.importer.service;

import com.ordo.common.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.nio.charset.CharsetDecoder;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Service
public class MetricsImporterService {

    public static final int MAX_ROWS = 1000;
    public static final int MAX_RAW_TEXT_BYTES = 512 * 1024;
    private static final int MAX_IMPORT_BYTES = SafeZipReader.MAX_IMPORT_BYTES;
    private static final int MAX_BASE64_CHARS = (int) Math.ceil(MAX_IMPORT_BYTES * 1.4);
    private static final Set<String> ALLOWED_EXTENSIONS = Set.of(".xlsx", ".csv", ".txt", ".tsv");
    private static final Set<String> NON_METRIC_FIELDS = Set.of("title", "publishedAt", "noteFormat");

    private static final Map<String, String> HEADER_ALIASES = buildHeaderAliases();
    private static final Map<String, Integer> STATUS_MATCH_PRIORITY = Map.of(
            "published", 5,
            "approved", 4,
            "reviewed", 3,
            "draft", 2,
            "idea", 1
    );

    private static final Pattern PUBLISH_PREFIX_RE = Pattern.compile("^\\s*发布于\\s*\\d{4}");
    private static final Pattern SI_RE = Pattern.compile("(?is)<si(?:\\s[^>]*)?>([\\s\\S]*?)</si>");
    private static final Pattern T_RE = Pattern.compile("(?is)<t(?:\\s[^>]*)?>([\\s\\S]*?)</t>");
    private static final Pattern FIRST_SHEET_RE = Pattern.compile("(?i)<sheet\\b[^>]*\\br:id=\"([^\"]+)\"");
    private static final Pattern REL_TAG_RE = Pattern.compile("(?i)<Relationship\\b[^>]*>");
    private static final Pattern ATTR_ID_RE = Pattern.compile("(?i)\\bId=\"([^\"]+)\"");
    private static final Pattern ATTR_TARGET_RE = Pattern.compile("(?i)\\bTarget=\"([^\"]+)\"");
    private static final Pattern SHEET_PATH_RE = Pattern.compile("(?i)^xl/worksheets/sheet[^/]+\\.xml$");
    private static final Pattern ROW_RE = Pattern.compile("(?is)<row(?:\\s[^>]*)?>([\\s\\S]*?)</row>");
    private static final Pattern CELL_RE = Pattern.compile("(?is)<c\\b([^>]*)(?:/>|>([\\s\\S]*?)</c>)");
    private static final Pattern CELL_REF_RE = Pattern.compile("(?i)\\br=\"([A-Z]+)\\d+\"");
    private static final Pattern CELL_TYPE_RE = Pattern.compile("(?i)\\bt=\"([^\"]+)\"");
    private static final Pattern CELL_V_RE = Pattern.compile("(?is)<v(?:\\s[^>]*)?>([\\s\\S]*?)</v>");
    private static final Pattern WAN_RE = Pattern.compile("(?i)^(\\d+(?:\\.\\d+)?)\\s*[w万]$");
    private static final Pattern DURATION_CN_RE = Pattern.compile("(?i)^(?:(\\d+)分)?\\s*(\\d+(?:\\.\\d+)?)\\s*[s秒]?$");
    private static final Pattern DURATION_COLON_RE = Pattern.compile("^(\\d+):(\\d{1,2})$");
    private static final Pattern EXCEL_SERIAL_RE = Pattern.compile("^\\d{5}(?:\\.\\d+)?$");
    private static final Pattern ZH_DATE_RE = Pattern.compile("(\\d{4})年(\\d{1,2})月(\\d{1,2})日(?:\\s*(\\d{1,2})时(\\d{1,2})分(?:(\\d{1,2})秒)?)?");
    private static final Pattern ISO_LIKE_DATE_RE = Pattern.compile("(\\d{4})[-/](\\d{1,2})[-/](\\d{1,2})(?:[T\\s](\\d{1,2}):(\\d{1,2})(?::(\\d{1,2}))?)?");
    private static final Pattern COMPACT_STRIP_RE = Pattern.compile("[\\s|:#·\\-—()（）\\[\\]【】]");

    public record ExtractedMetrics(String sourceKind, List<Map<String, Object>> rows) {
    }

    public record MatchResult(List<Map<String, Object>> rows, int matchedCount, int unmatchedCount) {
    }

    private record HeaderMapping(int headerRowIndex, Map<String, Integer> colMap) {
    }

    private record CandidateItem(
            String id,
            String title,
            String publishedTitle,
            String status,
            boolean externalRecord,
            String norm,
            String pubNorm,
            int priority
    ) {
    }

    private record CandidatePair(int rowIdx, CandidateItem item, double score, boolean viaAlias) {
    }

    private static Map<String, String> buildHeaderAliases() {
        Map<String, String> m = new HashMap<>();
        for (String k : List.of("笔记标题", "笔记名称", "标题", "内容标题", "笔记基础信息", "笔记信息", "内容", "title")) {
            m.put(k, "title");
        }
        for (String k : List.of("首次发布时间", "发布时间", "publishtime", "publishedat")) {
            m.put(k, "publishedAt");
        }
        for (String k : List.of("体裁", "笔记体裁", "笔记类型", "类型")) {
            m.put(k, "noteFormat");
        }
        for (String k : List.of("曝光", "曝光量", "曝光数", "impressions")) {
            m.put(k, "impressions");
        }
        for (String k : List.of("观看量", "观看", "观看数", "浏览量", "浏览", "阅读量", "播放量", "views")) {
            m.put(k, "views");
        }
        for (String k : List.of("封面点击率", "点击率", "ctr", "coverctr")) {
            m.put(k, "coverCtr");
        }
        for (String k : List.of("点赞", "点赞数", "点赞量", "likes")) {
            m.put(k, "likes");
        }
        for (String k : List.of("评论", "评论数", "评论量", "comments")) {
            m.put(k, "comments");
        }
        for (String k : List.of("收藏", "收藏数", "收藏量", "saves")) {
            m.put(k, "saves");
        }
        for (String k : List.of("涨粉", "涨粉数", "新增粉丝", "直接涨粉", "newfollowers")) {
            m.put(k, "newFollowers");
        }
        for (String k : List.of("分享", "分享数", "分享量", "转发", "转发数", "shares")) {
            m.put(k, "shares");
        }
        for (String k : List.of("人均观看时长", "平均观看时长", "观看时长", "avgwatchseconds")) {
            m.put(k, "avgWatchSeconds");
        }
        for (String k : List.of("弹幕", "弹幕数", "弹幕量", "danmaku")) {
            m.put(k, "danmaku");
        }
        return Map.copyOf(m);
    }

    public ExtractedMetrics extractMetricsFromInput(String fileName, String base64, String rawText) {
        List<List<String>> rawRows;
        String sourceKind;

        if (rawText != null && !rawText.isBlank()) {
            if (rawText.getBytes(StandardCharsets.UTF_8).length > MAX_RAW_TEXT_BYTES || rawText.indexOf('\0') >= 0) {
                throw ApiException.badRequest("粘贴的表格文本过长或包含非法字符。");
            }
            rawRows = preprocessPastedWebTable(rawText);
            sourceKind = "table_paste";
        } else {
            if (fileName == null || fileName.isBlank() || fileName.length() > 255 || fileName.indexOf('\0') >= 0) {
                throw ApiException.badRequest("文件名无效，或请粘贴表格内容。");
            }
            if (base64 == null || base64.isBlank()) {
                throw ApiException.badRequest("文件内容为空。");
            }
            if (base64.length() > MAX_BASE64_CHARS) {
                throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, "文件体积超过 2 MB 上限。");
            }
            String safeName = DocumentImporterService.extractBaseName(fileName.trim());
            String ext = DocumentImporterService.extractExtension(safeName).toLowerCase(Locale.ROOT);
            if (!ALLOWED_EXTENSIONS.contains(ext)) {
                throw ApiException.badRequest("仅支持导入 .xlsx、.csv（或 .tsv/.txt）导出表格文件。");
            }
            byte[] buffer;
            try {
                buffer = Base64.getDecoder().decode(base64.replaceAll("\\s+", ""));
            } catch (IllegalArgumentException ex) {
                throw ApiException.badRequest("文件内容 Base64 编码无效。");
            }
            if (buffer.length == 0) {
                throw ApiException.badRequest("读取到的文件内容为空。");
            }
            if (buffer.length > MAX_IMPORT_BYTES) {
                throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, "文件体积超过 2 MB 上限。");
            }
            if (".xlsx".equals(ext)) {
                rawRows = parseXlsxBuffer(buffer);
            } else {
                String text = decodeCsvBytes(buffer);
                rawRows = ".tsv".equals(ext) ? preprocessPastedWebTable(text) : parseDelimitedText(text, ',');
            }
            sourceKind = "xiaohongshu_export";
        }

        return new ExtractedMetrics(sourceKind, parseStructuredMetricRows(rawRows));
    }

    public MatchResult matchImportedMetricRows(List<Map<String, Object>> parsedRows, List<Map<String, Object>> items) {
        List<CandidateItem> candidates = new ArrayList<>();
        if (items != null) {
            for (Map<String, Object> item : items) {
                if (Boolean.TRUE.equals(item.get("archived"))) {
                    continue;
                }
                String id = String.valueOf(item.getOrDefault("id", ""));
                String title = String.valueOf(item.getOrDefault("title", ""));
                String publishedTitle = item.get("publishedTitle") instanceof String s ? s : "";
                String status = String.valueOf(item.getOrDefault("status", ""));
                boolean externalRecord = Boolean.TRUE.equals(item.get("externalRecord"));
                candidates.add(new CandidateItem(
                        id,
                        title,
                        publishedTitle,
                        status,
                        externalRecord,
                        normalizeTitleForMatch(title),
                        publishedTitle.isEmpty() ? "" : normalizeTitleForMatch(publishedTitle),
                        STATUS_MATCH_PRIORITY.getOrDefault(status, 0)
                ));
            }
        }

        List<CandidatePair> candidatePairs = new ArrayList<>();
        for (int rowIdx = 0; rowIdx < parsedRows.size(); rowIdx++) {
            String rowNorm = normalizeTitleForMatch(String.valueOf(parsedRows.get(rowIdx).getOrDefault("title", "")));
            for (CandidateItem item : candidates) {
                double titleScore = titleBigramSimilarity(rowNorm, item.norm());
                double aliasScore = item.pubNorm().isEmpty() ? 0.0 : titleBigramSimilarity(rowNorm, item.pubNorm());
                double score = Math.max(aliasScore, titleScore);
                if (score >= 0.72) {
                    candidatePairs.add(new CandidatePair(rowIdx, item, score, aliasScore > titleScore));
                }
            }
        }

        candidatePairs.sort((a, b) -> {
            if (Math.abs(b.score() - a.score()) > 0.001) {
                return Double.compare(b.score(), a.score());
            }
            int prioCmp = Integer.compare(b.item().priority(), a.item().priority());
            if (prioCmp != 0) {
                return prioCmp;
            }
            return Integer.compare(b.viaAlias() ? 1 : 0, a.viaAlias() ? 1 : 0);
        });

        Map<Integer, CandidatePair> assignedByRow = new HashMap<>();
        Set<String> claimedItems = new HashSet<>();
        for (CandidatePair pair : candidatePairs) {
            if (assignedByRow.containsKey(pair.rowIdx()) || claimedItems.contains(pair.item().id())) {
                continue;
            }
            assignedByRow.put(pair.rowIdx(), pair);
            claimedItems.add(pair.item().id());
        }

        List<Map<String, Object>> previewRows = new ArrayList<>(parsedRows.size());
        int matchedCount = 0;
        int unmatchedCount = 0;

        for (int rowIdx = 0; rowIdx < parsedRows.size(); rowIdx++) {
            Map<String, Object> outRow = new LinkedHashMap<>(parsedRows.get(rowIdx));
            CandidatePair hit = assignedByRow.get(rowIdx);
            if (hit != null) {
                matchedCount++;
                outRow.put("matchType", hit.score() >= 0.98 ? "exact" : "fuzzy");
                outRow.put("matchedVia", hit.viaAlias() ? "publishedTitle" : "title");
                outRow.put("similarity", (int) Math.round(hit.score() * 100));
                outRow.put("matchedItemId", hit.item().id());
                outRow.put("matchedItemTitle", hit.item().title());
                outRow.put("matchedItemPublishedTitle", hit.item().publishedTitle());
                outRow.put("matchedItemStatus", hit.item().status());
            } else {
                unmatchedCount++;
                outRow.put("matchType", "unmatched");
                outRow.put("matchedVia", "");
                outRow.put("similarity", 0);
                outRow.put("matchedItemId", null);
                outRow.put("matchedItemTitle", "");
                outRow.put("matchedItemPublishedTitle", "");
                outRow.put("matchedItemStatus", "");
            }
            previewRows.add(outRow);
        }

        return new MatchResult(previewRows, matchedCount, unmatchedCount);
    }

    private static String decodeCsvBytes(byte[] buffer) {
        for (byte b : buffer) {
            if (b == 0) {
                throw ApiException.badRequest("表格包含二进制空字符，无法按 CSV 读取（如果是 Excel 文件，请确保扩展名为 .xlsx）。");
            }
        }
        String text = tryDecodeStrict(buffer, StandardCharsets.UTF_8);
        if (text == null) {
            try {
                text = tryDecodeStrict(buffer, Charset.forName("GB18030"));
            } catch (Exception ignored) {
                text = null;
            }
        }
        if (text == null) {
            text = new String(buffer, StandardCharsets.UTF_8);
        }
        return text.replaceFirst("^\\uFEFF", "");
    }

    private static String tryDecodeStrict(byte[] bytes, Charset charset) {
        CharsetDecoder decoder = charset.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT);
        try {
            return decoder.decode(ByteBuffer.wrap(bytes)).toString();
        } catch (CharacterCodingException ex) {
            return null;
        }
    }

    private static List<List<String>> parseDelimitedText(String text, char delimiter) {
        List<List<String>> rows = new ArrayList<>();
        List<String> row = new ArrayList<>();
        StringBuilder field = new StringBuilder();
        boolean inQuotes = false;

        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            if (inQuotes) {
                if (ch == '"') {
                    if (i + 1 < text.length() && text.charAt(i + 1) == '"') {
                        field.append('"');
                        i++;
                    } else {
                        inQuotes = false;
                    }
                } else {
                    field.append(ch);
                }
                continue;
            }

            if (ch == '"' && field.isEmpty()) {
                inQuotes = true;
            } else if (ch == delimiter) {
                row.add(field.toString().trim());
                field.setLength(0);
            } else if (ch == '\r') {
                if (i + 1 < text.length() && text.charAt(i + 1) == '\n') {
                    i++;
                }
                row.add(field.toString().trim());
                if (hasNonEmptyCell(row)) {
                    rows.add(row);
                }
                row = new ArrayList<>();
                field.setLength(0);
            } else if (ch == '\n') {
                row.add(field.toString().trim());
                if (hasNonEmptyCell(row)) {
                    rows.add(row);
                }
                row = new ArrayList<>();
                field.setLength(0);
            } else {
                field.append(ch);
            }
        }

        row.add(field.toString().trim());
        if (hasNonEmptyCell(row)) {
            rows.add(row);
        }
        return rows;
    }

    private static List<List<String>> preprocessPastedWebTable(String rawText) {
        String clean = rawText.replaceFirst("^\\uFEFF", "").replaceAll("\\r\\n?", "\n");
        String[] lines = clean.split("\n", -1);
        String firstNonEmpty = "";
        boolean hasTabs = false;
        for (String line : lines) {
            if (firstNonEmpty.isEmpty() && !line.trim().isEmpty()) {
                firstNonEmpty = line;
            }
            if (countChar(line, '\t') >= 3) {
                hasTabs = true;
            }
        }
        if (firstNonEmpty.indexOf('\t') >= 0) {
            hasTabs = true;
        }
        if (!hasTabs) {
            return parseDelimitedText(clean, ',');
        }

        List<List<String>> rawRows = parseDelimitedText(clean, '\t');
        List<List<String>> mergedRows = new ArrayList<>();
        for (List<String> row : rawRows) {
            if (row.size() >= 2
                    && PUBLISH_PREFIX_RE.matcher(row.get(0)).find()
                    && !mergedRows.isEmpty()
                    && mergedRows.get(mergedRows.size() - 1).size() == 1) {
                List<String> prevTitleRow = mergedRows.remove(mergedRows.size() - 1);
                List<String> combined = new ArrayList<>(row);
                combined.set(0, prevTitleRow.get(0) + "\n" + row.get(0));
                mergedRows.add(combined);
            } else if (row.size() == 1
                    && PUBLISH_PREFIX_RE.matcher(row.get(0)).find()
                    && !mergedRows.isEmpty()) {
                List<String> prevRow = mergedRows.get(mergedRows.size() - 1);
                prevRow.set(0, prevRow.get(0) + "\n" + row.get(0));
            } else {
                mergedRows.add(new ArrayList<>(row));
            }
        }
        return mergedRows;
    }

    private static List<List<String>> parseXlsxBuffer(byte[] buffer) {
        SafeZipReader.ZipReadResult res = SafeZipReader.readZipEntries(
                buffer,
                name -> name.toLowerCase(Locale.ROOT).startsWith("xl/"),
                ".xlsx"
        );
        Map<String, String> contents = res.contents();
        String sheetPath = resolveFirstSheetPath(contents);
        if (sheetPath == null) {
            throw ApiException.badRequest(res.hasEncryptedPackage()
                    ? "该 .xlsx 文件已加密保护，请先取消密码保护后再导入。"
                    : "未能从 .xlsx 中读取到有效工作表数据。");
        }
        List<String> sharedStrings = parseSharedStrings(contents.get("xl/sharedStrings.xml"));
        return parseWorksheetRows(contents.get(sheetPath), sharedStrings);
    }

    private static List<String> parseSharedStrings(String xml) {
        List<String> strings = new ArrayList<>();
        if (xml == null || xml.isEmpty()) {
            return strings;
        }
        Matcher siMatcher = SI_RE.matcher(xml);
        while (siMatcher.find()) {
            String inner = siMatcher.group(1);
            StringBuilder parts = new StringBuilder();
            Matcher tMatcher = T_RE.matcher(inner);
            while (tMatcher.find()) {
                parts.append(SafeZipReader.decodeXmlEntities(tMatcher.group(1)));
            }
            strings.add(parts.toString());
        }
        return strings;
    }

    private static String resolveFirstSheetPath(Map<String, String> contents) {
        String wbXml = contents.get("xl/workbook.xml");
        String relsXml = contents.get("xl/_rels/workbook.xml.rels");
        if (wbXml != null && relsXml != null) {
            Matcher firstSheet = FIRST_SHEET_RE.matcher(wbXml);
            if (firstSheet.find()) {
                String rId = firstSheet.group(1);
                Matcher rels = REL_TAG_RE.matcher(relsXml);
                while (rels.find()) {
                    String tag = rels.group();
                    Matcher idMatch = ATTR_ID_RE.matcher(tag);
                    Matcher targetMatch = ATTR_TARGET_RE.matcher(tag);
                    if (idMatch.find() && rId.equals(idMatch.group(1)) && targetMatch.find()) {
                        String cleanTarget = targetMatch.group(1).replaceFirst("^/+", "");
                        String normalized = cleanTarget.startsWith("xl/") ? cleanTarget : "xl/" + cleanTarget;
                        if (contents.containsKey(normalized)) {
                            return normalized;
                        }
                    }
                }
            }
        }
        if (contents.containsKey("xl/worksheets/sheet1.xml")) {
            return "xl/worksheets/sheet1.xml";
        }
        return contents.keySet().stream()
                .filter(k -> SHEET_PATH_RE.matcher(k).matches())
                .sorted(Comparator.naturalOrder())
                .findFirst()
                .orElse(null);
    }

    private static List<List<String>> parseWorksheetRows(String sheetXml, List<String> sharedStrings) {
        List<List<String>> rows = new ArrayList<>();
        if (sheetXml == null || sheetXml.isEmpty()) {
            return rows;
        }
        Matcher rm = ROW_RE.matcher(sheetXml);
        while (rm.find()) {
            Map<Integer, String> cellMap = new HashMap<>();
            int maxCol = -1;
            int fallbackCol = 0;
            Matcher cm = CELL_RE.matcher(rm.group(1));
            while (cm.find()) {
                String attrs = cm.group(1) == null ? "" : cm.group(1);
                String body = cm.group(2) == null ? "" : cm.group(2);
                Matcher refMatch = CELL_REF_RE.matcher(attrs);
                int colIdx = refMatch.find() ? columnLettersToIndex(refMatch.group(1)) : fallbackCol;
                fallbackCol = Math.max(fallbackCol + 1, colIdx + 1);
                if (colIdx < 0 || colIdx > 128) {
                    continue;
                }

                Matcher typeMatch = CELL_TYPE_RE.matcher(attrs);
                String cellType = typeMatch.find() ? typeMatch.group(1) : "";
                String value = "";

                if ("inlineStr".equals(cellType)) {
                    StringBuilder parts = new StringBuilder();
                    Matcher tm = T_RE.matcher(body);
                    while (tm.find()) {
                        parts.append(SafeZipReader.decodeXmlEntities(tm.group(1)));
                    }
                    value = parts.toString();
                } else {
                    Matcher vm = CELL_V_RE.matcher(body);
                    if (vm.find()) {
                        String rawVal = SafeZipReader.decodeXmlEntities(vm.group(1)).trim();
                        if ("s".equals(cellType)) {
                            try {
                                int idx = Integer.parseInt(rawVal);
                                value = (idx >= 0 && idx < sharedStrings.size()) ? sharedStrings.get(idx) : "";
                            } catch (NumberFormatException ignored) {
                                value = "";
                            }
                        } else {
                            value = rawVal;
                        }
                    }
                }
                cellMap.put(colIdx, value.trim());
                if (colIdx > maxCol) {
                    maxCol = colIdx;
                }
            }
            if (maxCol >= 0) {
                List<String> normalized = new ArrayList<>(maxCol + 1);
                for (int i = 0; i <= maxCol; i++) {
                    normalized.add(cellMap.getOrDefault(i, ""));
                }
                if (hasNonEmptyCell(normalized)) {
                    rows.add(normalized);
                }
            }
        }
        return rows;
    }

    private static int columnLettersToIndex(String letters) {
        int idx = 0;
        String upper = letters.toUpperCase(Locale.ROOT);
        for (int i = 0; i < upper.length(); i++) {
            int code = upper.charAt(i) - 64;
            if (code < 1 || code > 26) {
                return -1;
            }
            idx = idx * 26 + code;
        }
        return idx - 1;
    }

    private static String normalizeHeaderCell(String cell) {
        if (cell == null) {
            return "";
        }
        return cell.replace("\uFEFF", "")
                .replaceAll("\\s+", "")
                .replaceAll("[？?()（）]", "")
                .toLowerCase(Locale.ROOT);
    }

    private static HeaderMapping locateHeaderMapping(List<List<String>> rows) {
        int scanLimit = Math.min(rows.size(), 15);
        for (int rowIdx = 0; rowIdx < scanLimit; rowIdx++) {
            List<String> row = rows.get(rowIdx);
            Map<String, Integer> colMap = new HashMap<>();
            int metricCols = 0;
            for (int colIdx = 0; colIdx < row.size(); colIdx++) {
                String normalized = normalizeHeaderCell(row.get(colIdx));
                String field = HEADER_ALIASES.get(normalized);
                if (field != null && !colMap.containsKey(field)) {
                    colMap.put(field, colIdx);
                    if (!NON_METRIC_FIELDS.contains(field)) {
                        metricCols++;
                    }
                }
            }
            if (colMap.containsKey("title") && metricCols >= 2) {
                return new HeaderMapping(rowIdx, colMap);
            }
        }
        throw ApiException.badRequest("未能识别小红书导出表头，请确认文件或粘贴内容包含「笔记标题」及至少两项指标列（如观看量、点赞、收藏）。");
    }

    private static List<Map<String, Object>> parseStructuredMetricRows(List<List<String>> rows) {
        HeaderMapping mapping = locateHeaderMapping(rows);
        Map<String, Integer> colMap = mapping.colMap();
        List<Map<String, Object>> parsed = new ArrayList<>();

        for (int i = mapping.headerRowIndex() + 1; i < rows.size(); i++) {
            if (parsed.size() >= MAX_ROWS) {
                break;
            }
            List<String> row = rows.get(i);
            String rawTitleCell = cellAt(row, colMap.get("title"));
            String[] split = splitTitleCell(rawTitleCell);
            String title = split[0];
            String extractedPublishedAt = split[1];
            if (title.isEmpty()) {
                continue;
            }

            String publishedAt = colMap.containsKey("publishedAt")
                    ? parsePublishedTimestamp(cellAt(row, colMap.get("publishedAt")))
                    : null;
            if (publishedAt == null) {
                publishedAt = extractedPublishedAt;
            }

            String rawFormat = colMap.containsKey("noteFormat")
                    ? truncate(cellAt(row, colMap.get("noteFormat")).trim(), 30)
                    : "";

            Integer viewsObj = parseMetricInt(cellAt(row, colMap.get("views")));
            Integer likesObj = parseMetricInt(cellAt(row, colMap.get("likes")));
            Integer commentsObj = parseMetricInt(cellAt(row, colMap.get("comments")));
            Integer savesObj = parseMetricInt(cellAt(row, colMap.get("saves")));

            int views = viewsObj == null ? 0 : viewsObj;
            int likes = likesObj == null ? 0 : likesObj;
            int comments = commentsObj == null ? 0 : commentsObj;
            int saves = savesObj == null ? 0 : savesObj;

            Integer impressions = colMap.containsKey("impressions") ? parseMetricInt(cellAt(row, colMap.get("impressions"))) : null;
            Double coverCtr = colMap.containsKey("coverCtr") ? parseCtr(cellAt(row, colMap.get("coverCtr"))) : null;
            Integer newFollowers = colMap.containsKey("newFollowers") ? parseMetricInt(cellAt(row, colMap.get("newFollowers"))) : null;
            Integer shares = colMap.containsKey("shares") ? parseMetricInt(cellAt(row, colMap.get("shares"))) : null;
            Integer avgWatchSeconds = colMap.containsKey("avgWatchSeconds") ? parseDurationSeconds(cellAt(row, colMap.get("avgWatchSeconds"))) : null;
            Integer danmaku = colMap.containsKey("danmaku") ? parseMetricInt(cellAt(row, colMap.get("danmaku"))) : null;

            Map<String, Object> record = new LinkedHashMap<>();
            record.put("rowIndex", i + 1);
            record.put("title", title);
            record.put("publishedAt", publishedAt);
            record.put("noteFormat", rawFormat);
            record.put("views", views);
            record.put("likes", likes);
            record.put("comments", comments);
            record.put("saves", saves);
            record.put("impressions", impressions);
            record.put("coverCtr", coverCtr);
            record.put("newFollowers", newFollowers);
            record.put("shares", shares);
            record.put("avgWatchSeconds", avgWatchSeconds);
            record.put("danmaku", danmaku);
            parsed.add(record);
        }

        if (parsed.isEmpty()) {
            throw ApiException.badRequest("表格里未读取到任何有效笔记数据行。");
        }
        return parsed;
    }

    private static String[] splitTitleCell(String rawTitleCell) {
        String normalized = (rawTitleCell == null ? "" : rawTitleCell).replaceAll("\\r\\n?", "\n");
        List<String> lines = new ArrayList<>();
        for (String line : normalized.split("\n")) {
            String t = line.trim();
            if (!t.isEmpty()) {
                lines.add(t);
            }
        }
        String title = lines.isEmpty() ? "" : lines.get(0);
        String extractedPublishedAt = null;
        for (int i = 1; i < lines.size(); i++) {
            if (PUBLISH_PREFIX_RE.matcher(lines.get(i)).find() && extractedPublishedAt == null) {
                extractedPublishedAt = parsePublishedTimestamp(lines.get(i));
            }
        }
        title = truncate(title.replace("\0", "").trim(), 200);
        return new String[]{title, extractedPublishedAt};
    }

    private static boolean isEmptyPlaceholder(String raw) {
        if (raw == null) {
            return true;
        }
        String s = raw.trim();
        return s.isEmpty() || "-".equals(s) || "--".equals(s) || "—".equals(s) || "/".equals(s);
    }

    static Integer parseMetricInt(String raw) {
        if (isEmptyPlaceholder(raw)) {
            return null;
        }
        String clean = raw.trim().replace(",", "");
        Matcher wanMatch = WAN_RE.matcher(clean);
        if (wanMatch.matches()) {
            try {
                long val = Math.round(Double.parseDouble(wanMatch.group(1)) * 10000.0);
                return val >= 0 && val <= 1_000_000_000L ? (int) val : null;
            } catch (NumberFormatException ex) {
                return null;
            }
        }
        try {
            double num = Double.parseDouble(clean);
            if (!Double.isFinite(num) || num < 0) {
                return null;
            }
            long rounded = Math.round(num);
            return rounded <= 1_000_000_000L ? (int) rounded : null;
        } catch (NumberFormatException ex) {
            return null;
        }
    }

    static Double parseCtr(String raw) {
        if (isEmptyPlaceholder(raw)) {
            return null;
        }
        String clean = raw.trim().replace(",", "");
        double ratio;
        try {
            if (clean.endsWith("%")) {
                ratio = Double.parseDouble(clean.substring(0, clean.length() - 1).trim()) / 100.0;
            } else {
                double num = Double.parseDouble(clean);
                if (!Double.isFinite(num)) {
                    return null;
                }
                ratio = (num > 1.0 && num <= 100.0) ? num / 100.0 : num;
            }
        } catch (NumberFormatException ex) {
            return null;
        }
        if (!Double.isFinite(ratio) || ratio < 0.0 || ratio > 1.0) {
            return null;
        }
        return Math.round(ratio * 1_000_000.0) / 1_000_000.0;
    }

    static Integer parseDurationSeconds(String raw) {
        if (isEmptyPlaceholder(raw)) {
            return null;
        }
        String clean = raw.trim().replace(",", "");
        Matcher cn = DURATION_CN_RE.matcher(clean);
        if (cn.matches()) {
            try {
                int mins = cn.group(1) != null ? Integer.parseInt(cn.group(1)) : 0;
                double secs = Double.parseDouble(cn.group(2));
                long total = Math.round(mins * 60.0 + secs);
                return total >= 0 && total <= 86400 ? (int) total : null;
            } catch (NumberFormatException ex) {
                return null;
            }
        }
        Matcher colon = DURATION_COLON_RE.matcher(clean);
        if (colon.matches()) {
            try {
                int total = Integer.parseInt(colon.group(1)) * 60 + Integer.parseInt(colon.group(2));
                return total >= 0 && total <= 86400 ? total : null;
            } catch (NumberFormatException ex) {
                return null;
            }
        }
        Integer fallback = parseMetricInt(clean);
        return fallback != null && fallback <= 86400 ? fallback : null;
    }

    public static String parsePublishedTimestamp(String raw) {
        if (raw == null) {
            return null;
        }
        String clean = raw.trim();
        if (clean.isEmpty()) {
            return null;
        }
        if (EXCEL_SERIAL_RE.matcher(clean).matches()) {
            return excelSerialToIso(Double.parseDouble(clean));
        }
        Matcher zh = ZH_DATE_RE.matcher(clean);
        if (zh.find()) {
            return parseBeijingParts(zh.group(1), zh.group(2), zh.group(3), zh.group(4), zh.group(5), zh.group(6));
        }
        String stripped = clean.replaceFirst("^发布于\\s*", "");
        Matcher isoLike = ISO_LIKE_DATE_RE.matcher(stripped);
        if (isoLike.find()) {
            return parseBeijingParts(isoLike.group(1), isoLike.group(2), isoLike.group(3), isoLike.group(4), isoLike.group(5), isoLike.group(6));
        }
        try {
            return OffsetDateTime.parse(clean).toInstant().toString();
        } catch (Exception ignored) {
            try {
                return Instant.parse(clean).toString();
            } catch (Exception ignored2) {
                return null;
            }
        }
    }

    private static String excelSerialToIso(double serial) {
        if (!Double.isFinite(serial) || serial < 25569.0 || serial > 80000.0) {
            return null;
        }
        long utcWallMs = Math.round((serial - 25569.0) * 86_400_000.0);
        long adjustedMs = utcWallMs - 8L * 3_600_000L;
        return Instant.ofEpochMilli(adjustedMs).toString();
    }

    private static String parseBeijingParts(String y, String m, String d, String hh, String mm, String ss) {
        String iso = String.format("%s-%s-%sT%s:%s:%s+08:00",
                y,
                pad2(m),
                pad2(d),
                pad2(hh == null ? "00" : hh),
                pad2(mm == null ? "00" : mm),
                pad2(ss == null ? "00" : ss));
        try {
            return OffsetDateTime.parse(iso).toInstant().toString();
        } catch (Exception ex) {
            return null;
        }
    }

    private static String pad2(String value) {
        return value.length() == 1 ? "0" + value : value;
    }

    public static String normalizeTitleForMatch(String rawTitle) {
        if (rawTitle == null || rawTitle.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(rawTitle.length());
        for (int i = 0; i < rawTitle.length(); i++) {
            char ch = rawTitle.charAt(i);
            if (ch >= '\uFF01' && ch <= '\uFF5E') {
                ch = (char) (ch - 0xFEE0);
            } else if (ch == '｜' || ch == '丨') {
                ch = '|';
            }
            if (ch == '“' || ch == '”' || ch == '‘' || ch == '’' || ch == '"' || ch == '\'' || ch == '`') {
                continue;
            }
            sb.append(ch);
        }
        return sb.toString().replaceAll("\\s+", " ").trim().toLowerCase(Locale.ROOT);
    }

    static double titleBigramSimilarity(String a, String b) {
        if (a == null || b == null || a.isEmpty() || b.isEmpty()) {
            return 0.0;
        }
        if (a.equals(b)) {
            return 1.0;
        }
        String compactA = COMPACT_STRIP_RE.matcher(a).replaceAll("");
        String compactB = COMPACT_STRIP_RE.matcher(b).replaceAll("");
        if (compactA.isEmpty() || compactB.isEmpty()) {
            return 0.0;
        }
        if (compactA.equals(compactB)) {
            return 0.98;
        }
        if (compactA.length() < 2 || compactB.length() < 2) {
            return 0.0;
        }
        String shorter = compactA.length() <= compactB.length() ? compactA : compactB;
        String longer = compactA.length() <= compactB.length() ? compactB : compactA;
        if (shorter.length() >= 5 && longer.contains(shorter)) {
            return Math.min(0.94, 0.78 + ((double) shorter.length() / longer.length()) * 0.16);
        }

        Map<String, Integer> mapA = new HashMap<>();
        for (int i = 0; i < compactA.length() - 1; i++) {
            String bg = compactA.substring(i, i + 2);
            mapA.merge(bg, 1, Integer::sum);
        }
        int overlap = 0;
        for (int i = 0; i < compactB.length() - 1; i++) {
            String bg = compactB.substring(i, i + 2);
            int cnt = mapA.getOrDefault(bg, 0);
            if (cnt > 0) {
                overlap++;
                mapA.put(bg, cnt - 1);
            }
        }
        return (2.0 * overlap) / ((compactA.length() - 1) + (compactB.length() - 1));
    }

    private static String cellAt(List<String> row, Integer index) {
        if (index == null || index < 0 || index >= row.size()) {
            return "";
        }
        String v = row.get(index);
        return v == null ? "" : v;
    }

    private static boolean hasNonEmptyCell(List<String> row) {
        for (String c : row) {
            if (c != null && !c.isEmpty()) {
                return true;
            }
        }
        return false;
    }

    private static int countChar(String s, char target) {
        int count = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == target) {
                count++;
            }
        }
        return count;
    }

    private static String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max);
    }
}
