package com.ordo.modules.importer.service;

import com.ordo.common.ApiException;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Service
public class DocumentImporterService {

    public static final int MAX_IMPORT_BYTES = SafeZipReader.MAX_IMPORT_BYTES;
    public static final int MAX_BASE64_CHARS = (int) Math.ceil(MAX_IMPORT_BYTES * 1.4);
    private static final Set<String> ALLOWED_EXTENSIONS = Set.of(".txt", ".md", ".markdown", ".docx", ".srt", ".vtt");

    private static final Pattern XML_TOKEN_RE = Pattern.compile("<[^>]+>|[^<]+");
    private static final Pattern MD_H1_RE = Pattern.compile("(?m)^#\\s+([^\\n]+)");
    private static final Pattern WEBVTT_HEADER_RE = Pattern.compile("(?i)^WEBVTT[^\\n]*\\n+");
    private static final Pattern SRT_INDEX_RE = Pattern.compile("(?m)^\\d+\\r?\\n(?=\\d{1,2}:\\d{2})");
    private static final Pattern SRT_TIME_LONG_RE = Pattern.compile("(?m)^\\d{1,2}:\\d{2}:\\d{2}[,.]\\d{3}\\s*-->\\s*\\d{1,2}:\\d{2}:\\d{2}[,.]\\d{3}[^\\r\\n]*$");
    private static final Pattern SRT_TIME_SHORT_RE = Pattern.compile("(?m)^\\d{1,2}:\\d{2}[,.]\\d{3}\\s*-->\\s*\\d{1,2}:\\d{2}[,.]\\d{3}[^\\r\\n]*$");
    private static final Pattern SOLO_NUMBER_LINE_RE = Pattern.compile("(?m)^\\s*\\d+\\s*$");
    private static final Pattern INLINE_TIMESTAMP_TAG_RE = Pattern.compile("</?\\d{2}:\\d{2}[^>]*>");

    public Map<String, Object> extractDocumentSource(String fileName, String base64) {
        if (fileName == null || fileName.isBlank() || fileName.length() > 255 || fileName.indexOf('\0') >= 0) {
            throw ApiException.badRequest("文件名无效。");
        }
        if (base64 == null || base64.isBlank()) {
            throw ApiException.badRequest("文件内容为空。");
        }
        if (base64.length() > MAX_BASE64_CHARS) {
            throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, "文件体积超过 2 MB 上限，请精简后再导入。");
        }

        String safeName = extractBaseName(fileName.trim());
        String ext = extractExtension(safeName).toLowerCase(Locale.ROOT);
        if (!ALLOWED_EXTENSIONS.contains(ext)) {
            throw ApiException.badRequest("仅支持导入 .txt、.md、.docx、.srt 或 .vtt 文件；暂不支持 PDF 或旧版 .doc。");
        }

        byte[] buffer = decodeBase64(base64);
        if (buffer.length == 0) {
            throw ApiException.badRequest("读取到的文件内容为空。");
        }
        if (buffer.length > MAX_IMPORT_BYTES) {
            throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, "文件体积超过 2 MB 上限，请精简后再导入。");
        }

        String content;
        if (".docx".equals(ext)) {
            String xml = readDocxMainXml(buffer);
            content = extractTextFromDocxXml(xml);
        } else {
            if (containsNullByte(buffer)) {
                throw ApiException.badRequest("文件包含二进制空字符，不能作为纯文本文档导入。");
            }
            String decoded = new String(buffer, StandardCharsets.UTF_8)
                    .replaceFirst("^\\uFEFF", "")
                    .replaceAll("\\r\\n?", "\n");
            if (".srt".equals(ext) || ".vtt".equals(ext)) {
                content = cleanSubtitleText(decoded);
            } else {
                content = decoded.trim();
            }
        }

        if (content.isEmpty()) {
            throw ApiException.badRequest("未能从文档中提取到可读文字（可能是纯图片或空白文件）。");
        }

        String baseTitle = safeName.substring(0, safeName.length() - ext.length()).trim();
        String title = baseTitle.isEmpty() ? "导入文档" : baseTitle;
        if (".md".equals(ext) || ".markdown".equals(ext)) {
            Matcher h1 = MD_H1_RE.matcher(content);
            if (h1.find() && !h1.group(1).trim().isEmpty()) {
                title = h1.group(1).trim();
            }
        }
        if (title.length() > 200) {
            title = title.substring(0, 200);
        }

        int charCount = content.codePointCount(0, content.length());
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("title", title);
        result.put("content", content);
        result.put("fileType", ext.substring(1));
        result.put("charCount", charCount);
        result.put("maxChars", WorkspaceValidation.MAX_SOURCE_CHARS);
        result.put("exceedsLimit", charCount > WorkspaceValidation.MAX_SOURCE_CHARS);
        return result;
    }

    public static String extractTextFromDocxXml(String xml) {
        if (xml == null || xml.isEmpty()) {
            return "";
        }
        StringBuilder out = new StringBuilder();
        boolean inText = false;
        boolean paragraphStarted = false;
        Matcher matcher = XML_TOKEN_RE.matcher(xml);

        while (matcher.find()) {
            String token = matcher.group();
            if (token.startsWith("<")) {
                if (token.startsWith("<w:p ") || "<w:p>".equals(token)) {
                    paragraphStarted = true;
                } else if (token.startsWith("<w:t>") || token.startsWith("<w:t ") || token.startsWith("<m:t>") || token.startsWith("<m:t ")) {
                    inText = true;
                } else if ("</w:t>".equals(token) || "</m:t>".equals(token)) {
                    inText = false;
                } else if (token.startsWith("<w:tab")) {
                    if (paragraphStarted) {
                        out.append(' ');
                    }
                } else if (token.startsWith("<w:br") || token.startsWith("<w:cr")) {
                    out.append('\n');
                } else if ("</w:tc>".equals(token)) {
                    trimTrailingSpaces(out);
                    out.append("  ");
                } else if ("</w:p>".equals(token) || "</w:tr>".equals(token)) {
                    trimTrailingSpaces(out);
                    out.append('\n');
                    paragraphStarted = false;
                }
            } else if (inText) {
                out.append(SafeZipReader.decodeXmlEntities(token));
            }
        }

        return out.toString()
                .replaceAll("\\r\\n?", "\n")
                .replaceAll("\\n{3,}", "\n\n")
                .trim();
    }

    public static String cleanSubtitleText(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String t = WEBVTT_HEADER_RE.matcher(raw).replaceFirst("");
        t = SRT_INDEX_RE.matcher(t).replaceAll("");
        t = SRT_TIME_LONG_RE.matcher(t).replaceAll("");
        t = SRT_TIME_SHORT_RE.matcher(t).replaceAll("");
        t = SOLO_NUMBER_LINE_RE.matcher(t).replaceAll("");
        t = INLINE_TIMESTAMP_TAG_RE.matcher(t).replaceAll("");

        StringBuilder sb = new StringBuilder();
        for (String line : t.split("\\r?\\n")) {
            String clean = line.trim();
            if (!clean.isEmpty()) {
                if (!sb.isEmpty()) {
                    sb.append(' ');
                }
                sb.append(clean);
            }
        }
        return sb.toString().trim();
    }

    private String readDocxMainXml(byte[] buffer) {
        String targetName = "word/document.xml";
        SafeZipReader.ZipReadResult res = SafeZipReader.readZipEntries(
                buffer,
                name -> targetName.equals(name) || targetName.equalsIgnoreCase(name),
                ".docx"
        );
        String direct = res.contents().get(targetName);
        if (direct != null) {
            return direct;
        }
        for (Map.Entry<String, String> entry : res.contents().entrySet()) {
            if (targetName.equalsIgnoreCase(entry.getKey())) {
                return entry.getValue();
            }
        }
        throw ApiException.badRequest(res.hasEncryptedPackage()
                ? "该 .docx 文件已加密保护，请先在 Word 中取消密码保护后再导入。"
                : "无法在 .docx 中找到正文内容（word/document.xml）。");
    }

    private static byte[] decodeBase64(String base64) {
        String cleaned = base64.replaceAll("\\s+", "");
        try {
            return Base64.getDecoder().decode(cleaned);
        } catch (IllegalArgumentException ex) {
            throw ApiException.badRequest("文件内容 Base64 编码无效。");
        }
    }

    private static boolean containsNullByte(byte[] bytes) {
        for (byte b : bytes) {
            if (b == 0) {
                return true;
            }
        }
        return false;
    }

    private static void trimTrailingSpaces(StringBuilder sb) {
        int i = sb.length();
        while (i > 0 && (sb.charAt(i - 1) == ' ' || sb.charAt(i - 1) == '\t')) {
            i--;
        }
        sb.setLength(i);
    }

    static String extractBaseName(String rawPath) {
        int slash = Math.max(rawPath.lastIndexOf('/'), rawPath.lastIndexOf('\\'));
        return slash >= 0 ? rawPath.substring(slash + 1) : rawPath;
    }

    static String extractExtension(String fileName) {
        int dot = fileName.lastIndexOf('.');
        if (dot <= 0 || dot == fileName.length() - 1) {
            return "";
        }
        return fileName.substring(dot);
    }
}
