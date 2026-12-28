package com.ordo.modules.video;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * Boundary-checked media file helpers: cache-busting version tokens and best-effort disk cleanup.
 */
final class VideoMediaFileHelper {

    private static final Logger log = LoggerFactory.getLogger(VideoMediaFileHelper.class);
    private static final Pattern SAFE_ID_PATTERN = Pattern.compile("^[A-Za-z0-9_-]{1,64}$");
    private static final String MEDIA_URL_PREFIX = "/api/video/media/";

    private VideoMediaFileHelper() {}

    static String resolveVersionParam(Path mediaRoot, String cleanKey) {
        if (mediaRoot != null && cleanKey != null && !cleanKey.isBlank()) {
            try {
                Path root = mediaRoot.toAbsolutePath().normalize();
                Path target = root.resolve(cleanKey).normalize();
                if (target.startsWith(root) && Files.isRegularFile(target)) {
                    long mtime = Files.getLastModifiedTime(target).toMillis();
                    long size = Files.size(target);
                    return "&v=" + mtime + "-" + size;
                }
            } catch (Exception ignored) {
                // Fall back to timestamp nonce when file metadata is unavailable
            }
        }
        return "&v=" + System.currentTimeMillis();
    }

    static void deleteBgmFileQuietly(Path mediaRoot, String filePath, String mediaUrl) {
        if (mediaRoot == null) return;
        Path root = mediaRoot.toAbsolutePath().normalize();
        Path target = null;
        if (filePath != null && !filePath.isBlank()) {
            try {
                target = Path.of(filePath.trim()).toAbsolutePath().normalize();
            } catch (Exception ignored) {
                target = null;
            }
        }
        if ((target == null || !target.startsWith(root)) && mediaUrl != null && !mediaUrl.isBlank()) {
            String clean = mediaUrl.trim();
            if (clean.contains("?")) clean = clean.substring(0, clean.indexOf('?'));
            if (clean.startsWith(MEDIA_URL_PREFIX)) {
                String rel = clean.substring(MEDIA_URL_PREFIX.length());
                if (!rel.isBlank()) {
                    target = root.resolve(rel).normalize();
                }
            }
        }
        if (target == null || !target.startsWith(root) || target.equals(root)) return;
        try {
            if (Files.isRegularFile(target)) {
                Files.deleteIfExists(target);
            }
        } catch (Exception ex) {
            log.warn("Best-effort BGM disk cleanup failed for {}: {}", target, ex.getMessage());
        }
    }

    static void deleteProjectMediaQuietly(Path mediaRoot, long userId, String projectId) {
        if (mediaRoot == null || userId <= 0 || projectId == null || !SAFE_ID_PATTERN.matcher(projectId).matches()) {
            return;
        }
        Path root = mediaRoot.toAbsolutePath().normalize();
        Path projectDir = root.resolve("u_" + userId).resolve("projects").resolve(projectId).normalize();
        if (!projectDir.startsWith(root) || projectDir.equals(root) || !Files.isDirectory(projectDir)) {
            return;
        }
        try (Stream<Path> walk = Files.walk(projectDir)) {
            walk.sorted(Comparator.reverseOrder()).forEach(path -> {
                try {
                    Files.deleteIfExists(path);
                } catch (Exception ex) {
                    log.warn("Best-effort project media cleanup failed for {}: {}", path, ex.getMessage());
                }
            });
        } catch (Exception ex) {
            log.warn("Best-effort project media directory walk failed for {}: {}", projectDir, ex.getMessage());
        }
    }
}
