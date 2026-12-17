package com.ordo.modules.importer.service;

import com.ordo.common.ApiException;
import org.springframework.http.HttpStatus;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.Predicate;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.DataFormatException;
import java.util.zip.Inflater;

/**
 * Memory-bounded, ZIP-bomb-resistant OOXML ZIP reader.
 * Parses the ZIP central directory directly and streams raw DEFLATE bytes through a bounded Inflater,
 * preventing oversized-output bombs even when ZIP headers forge small uncompressed sizes.
 */
public final class SafeZipReader {

    public static final int MAX_IMPORT_BYTES = 2 * 1024 * 1024;
    public static final int MAX_XML_BYTES = 4 * 1024 * 1024;
    public static final int MAX_CD_ENTRIES = 4096;

    private static final long EOCD_SIG = 0x06054b50L;
    private static final long CD_SIG = 0x02014b50L;
    private static final long LOCAL_SIG = 0x04034b50L;
    private static final Pattern XML_ENTITY_RE = Pattern.compile("&(#x[0-9a-fA-F]+|#\\d+|amp|lt|gt|quot|apos);");

    private SafeZipReader() {
    }

    public record ZipReadResult(Map<String, String> contents, boolean hasEncryptedPackage) {
    }

    private record EntryHeader(
            String name,
            int flags,
            int method,
            long compressedSize,
            long uncompressedSize,
            long localOffset
    ) {
    }

    public static ZipReadResult readZipEntries(byte[] buffer, Predicate<String> matchEntry, String formatLabel) {
        return readZipEntries(buffer, matchEntry, formatLabel, MAX_XML_BYTES);
    }

    public static ZipReadResult readZipEntries(
            byte[] buffer,
            Predicate<String> matchEntry,
            String formatLabel,
            int maxEntryXmlBytes
    ) {
        if (buffer == null || buffer.length < 22 || readUInt16LE(buffer, 0) != 0x4b50) {
            throw ApiException.badRequest("不是有效的 " + formatLabel + " 文件（文件头损坏）。");
        }
        int eocdOffset = findEocdOffset(buffer);
        if (eocdOffset < 0) {
            throw ApiException.badRequest("不是有效的 " + formatLabel + " 文件（缺少压缩目录）。");
        }

        int diskNo = readUInt16LE(buffer, eocdOffset + 4);
        int cdDisk = readUInt16LE(buffer, eocdOffset + 6);
        int cdEntries = readUInt16LE(buffer, eocdOffset + 10);
        long cdSize = readUInt32LE(buffer, eocdOffset + 12);
        long cdOffset = readUInt32LE(buffer, eocdOffset + 16);

        if (diskNo != 0 || cdDisk != 0) {
            throw ApiException.badRequest("不支持分卷压缩的 " + formatLabel + " 文件。");
        }
        if (cdEntries > MAX_CD_ENTRIES || cdOffset + cdSize > eocdOffset) {
            throw ApiException.badRequest("该 " + formatLabel + " 文件目录结构异常，已拒绝解析。");
        }

        int cursor = (int) cdOffset;
        boolean hasEncryptedPackage = false;
        List<EntryHeader> matched = new ArrayList<>();

        for (int i = 0; i < cdEntries; i++) {
            if (cursor + 46 > eocdOffset || readUInt32LE(buffer, cursor) != CD_SIG) {
                throw ApiException.badRequest("该 " + formatLabel + " 压缩目录损坏，无法安全读取。");
            }
            int flags = readUInt16LE(buffer, cursor + 8);
            int method = readUInt16LE(buffer, cursor + 10);
            long compressedSize = readUInt32LE(buffer, cursor + 20);
            long uncompressedSize = readUInt32LE(buffer, cursor + 24);
            int nameLen = readUInt16LE(buffer, cursor + 28);
            int extraLen = readUInt16LE(buffer, cursor + 30);
            int commentLen = readUInt16LE(buffer, cursor + 32);
            long localOffset = readUInt32LE(buffer, cursor + 42);
            int entryEnd = cursor + 46 + nameLen + extraLen + commentLen;
            if (entryEnd > eocdOffset || entryEnd < cursor) {
                throw ApiException.badRequest("该 " + formatLabel + " 文件目录越界，已拒绝读取。");
            }

            String name = new String(buffer, cursor + 46, nameLen, StandardCharsets.UTF_8);
            if ("encryptedpackage".equals(name.toLowerCase(Locale.ROOT))) {
                hasEncryptedPackage = true;
            }
            if (matchEntry.test(name)) {
                matched.add(new EntryHeader(name, flags, method, compressedSize, uncompressedSize, localOffset));
            }
            cursor = entryEnd;
        }

        Map<String, String> contents = new LinkedHashMap<>();
        long totalUncompressed = 0;
        long maxCumulativeBytes = (long) maxEntryXmlBytes * 2L;

        for (EntryHeader found : matched) {
            if ((found.flags() & 0x0001) != 0) {
                throw ApiException.badRequest("该 " + formatLabel + " 文件已加密，请先取消密码保护后再导入。");
            }
            if (found.uncompressedSize() > maxEntryXmlBytes || found.compressedSize() > MAX_IMPORT_BYTES) {
                throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE,
                        "该 " + formatLabel + " 正文体积过大（超出 4 MB 解压上限），请拆分文档后再导入。");
            }
            if (found.localOffset() + 30 > buffer.length || readUInt32LE(buffer, (int) found.localOffset()) != LOCAL_SIG) {
                throw ApiException.badRequest("该 " + formatLabel + " 数据块损坏，无法读取正文。");
            }

            int localOff = (int) found.localOffset();
            int localNameLen = readUInt16LE(buffer, localOff + 26);
            int localExtraLen = readUInt16LE(buffer, localOff + 28);
            long dataStartLong = found.localOffset() + 30L + localNameLen + localExtraLen;
            long dataEndLong = dataStartLong + found.compressedSize();
            if (dataStartLong < 0 || dataEndLong > buffer.length) {
                throw ApiException.badRequest("该 " + formatLabel + " 数据长度异常，已停止解析。");
            }

            int dataStart = (int) dataStartLong;
            int dataLen = (int) found.compressedSize();
            byte[] entryBytes;

            if (found.method() == 0) {
                if (dataLen > maxEntryXmlBytes) {
                    throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE,
                            "该 " + formatLabel + " 正文体积过大，已拒绝读取。");
                }
                entryBytes = new byte[dataLen];
                System.arraycopy(buffer, dataStart, entryBytes, 0, dataLen);
            } else if (found.method() == 8) {
                entryBytes = inflateBounded(buffer, dataStart, dataLen, maxEntryXmlBytes, formatLabel);
            } else {
                throw ApiException.badRequest("暂不支持该 " + formatLabel + " 使用的压缩方式（method " + found.method() + "）。");
            }

            totalUncompressed += entryBytes.length;
            if (totalUncompressed > maxCumulativeBytes) {
                throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE,
                        "该 " + formatLabel + " 解析内容累计体积超出安全上限。");
            }
            contents.put(found.name(), new String(entryBytes, StandardCharsets.UTF_8));
        }

        return new ZipReadResult(contents, hasEncryptedPackage);
    }

    private static byte[] inflateBounded(byte[] buffer, int offset, int length, int maxOutputBytes, String formatLabel) {
        Inflater inflater = new Inflater(true);
        try {
            inflater.setInput(buffer, offset, length);
            ByteArrayOutputStream out = new ByteArrayOutputStream(Math.min(Math.max(length * 2, 1024), 65536));
            byte[] chunk = new byte[8192];
            int total = 0;
            while (!inflater.finished()) {
                int produced = inflater.inflate(chunk);
                if (produced > 0) {
                    total += produced;
                    if (total > maxOutputBytes) {
                        throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE,
                                "该 " + formatLabel + " 解压后体积超过安全上限，已停止解析。");
                    }
                    out.write(chunk, 0, produced);
                } else if (inflater.needsInput() || inflater.needsDictionary()) {
                    if (!inflater.finished()) {
                        throw ApiException.badRequest("该 " + formatLabel + " 文件解压失败，可能已损坏。");
                    }
                    break;
                }
            }
            return out.toByteArray();
        } catch (DataFormatException ex) {
            throw ApiException.badRequest("该 " + formatLabel + " 文件解压失败，可能已损坏。");
        } finally {
            inflater.end();
        }
    }

    public static String decodeXmlEntities(String value) {
        if (value == null || value.indexOf('&') < 0) {
            return value == null ? "" : value;
        }
        Matcher m = XML_ENTITY_RE.matcher(value);
        StringBuilder sb = new StringBuilder(value.length());
        while (m.find()) {
            String entity = m.group(1);
            String replacement = switch (entity) {
                case "amp" -> "&";
                case "lt" -> "<";
                case "gt" -> ">";
                case "quot" -> "\"";
                case "apos" -> "'";
                default -> {
                    try {
                        int code = entity.startsWith("#x")
                                ? Integer.parseInt(entity.substring(2), 16)
                                : Integer.parseInt(entity.substring(1), 10);
                        if (code <= 0 || code > 0x10ffff) {
                            yield "";
                        }
                        yield new String(Character.toChars(code));
                    } catch (Exception ex) {
                        yield "";
                    }
                }
            };
            m.appendReplacement(sb, Matcher.quoteReplacement(replacement));
        }
        m.appendTail(sb);
        return sb.toString();
    }

    private static int findEocdOffset(byte[] buffer) {
        int minOffset = Math.max(0, buffer.length - 65557);
        for (int offset = buffer.length - 22; offset >= minOffset; offset--) {
            if (readUInt32LE(buffer, offset) == EOCD_SIG) {
                return offset;
            }
        }
        return -1;
    }

    private static int readUInt16LE(byte[] buf, int offset) {
        return (buf[offset] & 0xFF) | ((buf[offset + 1] & 0xFF) << 8);
    }

    private static long readUInt32LE(byte[] buf, int offset) {
        return (buf[offset] & 0xFFL)
                | ((buf[offset + 1] & 0xFFL) << 8)
                | ((buf[offset + 2] & 0xFFL) << 16)
                | ((buf[offset + 3] & 0xFFL) << 24);
    }
}
