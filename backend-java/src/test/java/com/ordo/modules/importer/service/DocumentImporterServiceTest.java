package com.ordo.modules.importer.service;

import com.ordo.common.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.Deflater;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static org.junit.jupiter.api.Assertions.*;

class DocumentImporterServiceTest {

    private final DocumentImporterService service = new DocumentImporterService();

    @Test
    void extractsTxtAndMarkdownWithH1Title() {
        String txt = "\uFEFF第一行内容\r\n第二行内容\r\n";
        Map<String, Object> txtRes = service.extractDocumentSource(
                "C:\\docs\\周报整理.txt",
                Base64.getEncoder().encodeToString(txt.getBytes(StandardCharsets.UTF_8))
        );
        assertEquals("周报整理", txtRes.get("title"));
        assertEquals("第一行内容\n第二行内容", txtRes.get("content"));
        assertEquals("txt", txtRes.get("fileType"));
        assertEquals(false, txtRes.get("exceedsLimit"));

        String md = "# 一人公司复盘方法\n\n正文内容超过十个字。";
        Map<String, Object> mdRes = service.extractDocumentSource(
                "notes.md",
                Base64.getEncoder().encodeToString(md.getBytes(StandardCharsets.UTF_8))
        );
        assertEquals("一人公司复盘方法", mdRes.get("title"));
        assertEquals("md", mdRes.get("fileType"));
    }

    @Test
    void extractsSrtAndVttSubtitles() {
        String srt = """
                1
                00:00:01,000 --> 00:00:03,500
                大家好，今天分享三个选题方法。

                2
                00:00:04,000 --> 00:00:07,200
                第一点是先整理自己的真实素材。
                """;
        Map<String, Object> srtRes = service.extractDocumentSource(
                "script.srt",
                Base64.getEncoder().encodeToString(srt.getBytes(StandardCharsets.UTF_8))
        );
        assertEquals("script", srtRes.get("title"));
        assertEquals("srt", srtRes.get("fileType"));
        assertEquals("大家好，今天分享三个选题方法。 第一点是先整理自己的真实素材。", srtRes.get("content"));

        String vtt = """
                WEBVTT

                00:01.000 --> 00:04.000
                <00:01.500>先看标题，再看开头三秒。
                """;
        Map<String, Object> vttRes = service.extractDocumentSource(
                "clip.vtt",
                Base64.getEncoder().encodeToString(vtt.getBytes(StandardCharsets.UTF_8))
        );
        assertEquals("vtt", vttRes.get("fileType"));
        assertEquals("先看标题，再看开头三秒。", vttRes.get("content"));
    }

    @Test
    void extractsValidDocxXmlWithEntitiesAndTables() throws Exception {
        String xml = """
                <?xml version="1.0" encoding="UTF-8"?>
                <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                  <w:body>
                    <w:p><w:r><w:t>标题 &amp; 概览</w:t></w:r></w:p>
                    <w:tbl><w:tr><w:tc><w:p><w:r><w:t>指标</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1200</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                  </w:body>
                </w:document>
                """;
        byte[] docx = buildZip(Map.of("word/document.xml", xml.getBytes(StandardCharsets.UTF_8)));
        Map<String, Object> res = service.extractDocumentSource(
                "sample.docx",
                Base64.getEncoder().encodeToString(docx)
        );
        assertEquals("sample", res.get("title"));
        assertEquals("docx", res.get("fileType"));
        String content = (String) res.get("content");
        assertTrue(content.contains("标题 & 概览"));
        assertTrue(content.contains("指标"));
        assertTrue(content.contains("1200"));
    }

    @Test
    void rejectsOversizedFileWith413() {
        byte[] big = new byte[DocumentImporterService.MAX_IMPORT_BYTES + 100];
        java.util.Arrays.fill(big, (byte) 'a');
        String b64 = Base64.getEncoder().encodeToString(big);
        ApiException ex = assertThrows(ApiException.class, () -> service.extractDocumentSource("big.txt", b64));
        assertEquals(HttpStatus.PAYLOAD_TOO_LARGE, ex.getStatus());
    }

    @Test
    void blocksDocxZipBombEvenWhenHeaderLiesAboutUncompressedSize() {
        // 5 MB of repeated 'A' compresses to ~5 KB (well under 2 MB upload limit),
        // but violates the 4 MB decompressed XML limit. We also forge the ZIP central
        // directory uncompressedSize to 100 bytes to verify streaming inflate defense!
        byte[] fiveMbPayload = new byte[5 * 1024 * 1024];
        java.util.Arrays.fill(fiveMbPayload, (byte) 'A');
        byte[] forgedZip = buildForgedZipBomb("word/document.xml", fiveMbPayload, 100);
        assertTrue(forgedZip.length < 50_000, "Compressed bomb should be tiny");

        String b64 = Base64.getEncoder().encodeToString(forgedZip);
        ApiException ex = assertThrows(ApiException.class, () -> service.extractDocumentSource("bomb.docx", b64));
        assertEquals(HttpStatus.PAYLOAD_TOO_LARGE, ex.getStatus());
    }

    @Test
    void rejectsUnsupportedExtensionAndBinaryNullByte() {
        ApiException extEx = assertThrows(ApiException.class, () ->
                service.extractDocumentSource("a.pdf", Base64.getEncoder().encodeToString("hello".getBytes())));
        assertEquals(HttpStatus.BAD_REQUEST, extEx.getStatus());

        byte[] binary = new byte[]{'h', 'i', 0, 'x'};
        ApiException binEx = assertThrows(ApiException.class, () ->
                service.extractDocumentSource("a.txt", Base64.getEncoder().encodeToString(binary)));
        assertEquals(HttpStatus.BAD_REQUEST, binEx.getStatus());
    }

    @Test
    void rejectsEncryptedDocxPackage() throws Exception {
        byte[] encrypted = buildZip(Map.of("EncryptedPackage", "secret".getBytes(StandardCharsets.UTF_8)));
        ApiException ex = assertThrows(ApiException.class, () ->
                service.extractDocumentSource("locked.docx", Base64.getEncoder().encodeToString(encrypted)));
        assertEquals(HttpStatus.BAD_REQUEST, ex.getStatus());
        assertTrue(ex.getMessage().contains("加密"));
    }

    static byte[] buildZip(Map<String, byte[]> entries) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (ZipOutputStream zos = new ZipOutputStream(baos, StandardCharsets.UTF_8)) {
            for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                zos.putNextEntry(new ZipEntry(e.getKey()));
                zos.write(e.getValue());
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    /**
     * Constructs a raw ZIP with method=8 (DEFLATE) whose central directory lies about uncompressedSize.
     */
    static byte[] buildForgedZipBomb(String entryName, byte[] rawPayload, int forgedUncompressedSize) {
        Deflater deflater = new Deflater(Deflater.BEST_COMPRESSION, true);
        deflater.setInput(rawPayload);
        deflater.finish();
        ByteArrayOutputStream compressedOut = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        while (!deflater.finished()) {
            int n = deflater.deflate(buf);
            compressedOut.write(buf, 0, n);
        }
        deflater.end();
        byte[] compressed = compressedOut.toByteArray();
        byte[] nameBytes = entryName.getBytes(StandardCharsets.UTF_8);

        ByteArrayOutputStream zip = new ByteArrayOutputStream();
        // Local file header
        writeU32(zip, 0x04034b50L);
        writeU16(zip, 20); // version
        writeU16(zip, 0);  // flags
        writeU16(zip, 8);  // deflate
        writeU16(zip, 0);  // mod time
        writeU16(zip, 0);  // mod date
        writeU32(zip, 0);  // crc
        writeU32(zip, compressed.length);
        writeU32(zip, forgedUncompressedSize);
        writeU16(zip, nameBytes.length);
        writeU16(zip, 0);  // extra len
        zip.writeBytes(nameBytes);
        zip.writeBytes(compressed);

        int cdOffset = zip.size();
        // Central directory header
        writeU32(zip, 0x02014b50L);
        writeU16(zip, 20);
        writeU16(zip, 20);
        writeU16(zip, 0);  // flags
        writeU16(zip, 8);  // deflate
        writeU16(zip, 0);
        writeU16(zip, 0);
        writeU32(zip, 0);
        writeU32(zip, compressed.length);
        writeU32(zip, forgedUncompressedSize);
        writeU16(zip, nameBytes.length);
        writeU16(zip, 0);
        writeU16(zip, 0);
        writeU16(zip, 0);
        writeU16(zip, 0);
        writeU32(zip, 0);
        writeU32(zip, 0); // local offset
        zip.writeBytes(nameBytes);

        int cdSize = zip.size() - cdOffset;
        // EOCD
        writeU32(zip, 0x06054b50L);
        writeU16(zip, 0);
        writeU16(zip, 0);
        writeU16(zip, 1);
        writeU16(zip, 1);
        writeU32(zip, cdSize);
        writeU32(zip, cdOffset);
        writeU16(zip, 0);
        return zip.toByteArray();
    }

    private static void writeU16(ByteArrayOutputStream out, int v) {
        out.write(v & 0xFF);
        out.write((v >>> 8) & 0xFF);
    }

    private static void writeU32(ByteArrayOutputStream out, long v) {
        out.write((int) (v & 0xFF));
        out.write((int) ((v >>> 8) & 0xFF));
        out.write((int) ((v >>> 16) & 0xFF));
        out.write((int) ((v >>> 24) & 0xFF));
    }
}
