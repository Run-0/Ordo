package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static com.ordo.modules.video.VideoExecutionSupport.extractAppliedInstruction;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;

/**
 * Multi-tenant video media path resolution and HMAC-SHA256 URL signing.
 */
@Component
public class VideoMediaSigner {

    private final OrdoProperties properties;

    public VideoMediaSigner(OrdoProperties properties) {
        this.properties = properties;
    }

    public Path resolveAuthorizedMediaFile(long userId, String relativeKey) {
        String clean = stringVal(relativeKey).replace('\\', '/').replaceAll("^/+", "");
        String expectedPrefix = "u_" + userId + "/";
        if (!clean.startsWith(expectedPrefix) || clean.contains("..")) {
            throw new ApiException(HttpStatus.FORBIDDEN, "无权访问该媒体资源。");
        }
        return resolveMediaPathInternal(clean);
    }

    public Path resolveMediaFileWithAuthOrSignature(Long authenticatedUserId, String relativeKey, Long exp, String sig) {
        String clean = stringVal(relativeKey).replace('\\', '/').replaceAll("^/+", "");
        if (clean.contains("..") || !clean.matches("^u_\\d+/.+")) {
            throw new ApiException(HttpStatus.FORBIDDEN, "无权访问该媒体资源。");
        }
        if (authenticatedUserId != null) {
            return resolveAuthorizedMediaFile(authenticatedUserId, clean);
        }
        if (exp == null || sig == null || sig.isBlank()) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录或使用有效签名链接访问媒体资源。");
        }
        if (Instant.now().getEpochSecond() > exp) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "媒体预览链接已过期，请刷新页面。");
        }
        String expected = computeMediaSignature(clean, exp);
        if (!MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8), sig.trim().getBytes(StandardCharsets.UTF_8))) {
            throw new ApiException(HttpStatus.FORBIDDEN, "媒体签名校验失败。");
        }
        return resolveMediaPathInternal(clean);
    }

    public String signMediaUrl(String rawUrl) {
        String clean = stringVal(rawUrl).trim();
        String prefix = "/api/video/media/";
        if (!clean.startsWith(prefix)) return clean;
        String base = clean.contains("?") ? clean.substring(0, clean.indexOf('?')) : clean;
        String key = base.substring(prefix.length());
        long exp = Instant.now().getEpochSecond() + 7200L;
        String sig = computeMediaSignature(key, exp);
        return base + "?exp=" + exp + "&sig=" + sig + VideoMediaFileHelper.resolveVersionParam(resolveMediaRoot(), key);
    }

    private String computeMediaSignature(String cleanKey, long exp) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            String secret = properties.auth().jwtSecret();
            mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            byte[] digest = mac.doFinal((cleanKey + "|" + exp).getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (Exception ex) {
            throw new IllegalStateException("HMAC signing failed", ex);
        }
    }

    Path resolveMediaRoot() {
        String envDir = System.getenv("VIDEO_MEDIA_DIR");
        return (envDir != null && !envDir.isBlank())
                ? Path.of(envDir).toAbsolutePath().normalize()
                : Path.of("..", ".local", "video_media").toAbsolutePath().normalize();
    }

    private Path resolveMediaPathInternal(String clean) {
        Path root = resolveMediaRoot();
        Path target = root.resolve(clean).normalize();
        if (!target.startsWith(root) || !Files.exists(target) || !Files.isRegularFile(target)) {
            throw ApiException.notFound("媒体文件不存在或已清理。");
        }
        return target;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> signStyleUrls(Map<String, Object> style) {
        Map<String, Object> copy = new LinkedHashMap<>(style);
        if (copy.get("meta") instanceof Map<?, ?> m) {
            Map<String, Object> meta = new LinkedHashMap<>((Map<String, Object>) m);
            if (meta.get("previewFrameUrl") instanceof String s && !s.isBlank()) {
                meta.put("previewFrameUrl", signMediaUrl(s));
            }
            if (meta.get("previewClipUrl") instanceof String s && !s.isBlank()) {
                meta.put("previewClipUrl", signMediaUrl(s));
            }
            copy.put("meta", meta);
        }
        return copy;
    }

    Map<String, Object> signProjectUrls(Map<String, Object> project) {
        Map<String, Object> copy = new LinkedHashMap<>(project);
        if (copy.get("previewVideoUrl") instanceof String s && !s.isBlank()) {
            copy.put("previewVideoUrl", signMediaUrl(s));
        }
        if (copy.get("outputVideoUrl") instanceof String s && !s.isBlank()) {
            copy.put("outputVideoUrl", signMediaUrl(s));
        }
        if (copy.get("outputSrtUrl") instanceof String s && !s.isBlank()) {
            copy.put("outputSrtUrl", signMediaUrl(s));
        }
        return copy;
    }

    Map<String, Object> signSceneUrls(Map<String, Object> scene) {
        Map<String, Object> copy = new LinkedHashMap<>(scene);
        for (String key : List.of("previewClipUrl", "contactSheetUrl", "blindContactSheetUrl", "renderedClipUrl", "audioUrl")) {
            if (copy.get(key) instanceof String s && !s.isBlank()) copy.put(key, signMediaUrl(s));
        }
        if (copy.get("previewFrames") instanceof List<?> frames) {
            List<String> signed = frames.stream()
                    .map(f -> signMediaUrl(stringVal(f)))
                    .toList();
            copy.put("previewFrames", signed);
        }
        if (copy.get("codeHistory") instanceof List<?> history) {
            List<Map<String, Object>> metaOnly = new ArrayList<>();
            int idx = 0;
            for (Object item : history) {
                if (item instanceof Map<?, ?> m) {
                    metaOnly.add(VideoSceneHistoryMemory.buildHistoryMetaEntry(m, idx++, this::signMediaUrl));
                }
            }
            copy.put("codeHistory", metaOnly);
        }
        String appliedIns = extractAppliedInstruction(copy);
        if (!appliedIns.isBlank()) {
            copy.put("currentInstruction", appliedIns);
        }
        if (copy.get("qcReport") instanceof Map<?, ?> qcMap) {
            String pw = stringVal(qcMap.get("previewWarning")).trim();
            if (!pw.isBlank()) {
                copy.put("previewWarning", pw);
            }
        }
        return copy;
    }
}
