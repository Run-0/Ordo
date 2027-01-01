package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.modules.connection.service.ConnectionService;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;

/**
 * Manages visual styles (built-in + user imported/compiled) and custom BGM tracks for the video studio.
 */
@Service
public class VideoAssetService {

    private static final Set<String> ALLOWED_BGM_EXTS = Set.of(".mp3", ".wav", ".m4a", ".ogg", ".flac");
    private static final long MAX_BGM_BYTES = 20L * 1024L * 1024L;
    /**
     * Minimal offline fallback when Python BGM catalog is unreachable; authoritative names/hints live in
     * agent-python/app/video/audio/bgm_catalog.py (verified by scripts/arch-check.mjs).
     */
    private static final List<Map<String, Object>> FALLBACK_BUILTIN_BGMS = List.of(
            offlineBgm("boombap-vinyl-88", "复古黑胶 Boom Bap", 88, "hiphop_classic"),
            offlineBgm("boombap-midnight-92", "深夜电台 Boom Bap", 92, "hiphop_classic"),
            offlineBgm("jazzhop-nujabes-84", "Nujabes 爵士嘻哈", 84, "hiphop_classic"),
            offlineBgm("boombap-ny90s-90", "纽约 90s Boom Bap", 90, "hiphop_classic"),
            offlineBgm("trap-dark-136", "暗黑极简 Trap", 136, "hiphop_modern"),
            offlineBgm("trap-velvet-140", "丝绒节奏 Trap", 140, "hiphop_modern"),
            offlineBgm("drill-uk-142", "UK Drill", 142, "hiphop_modern"),
            offlineBgm("gfunk-westcoast-95", "西海岸 G-Funk", 95, "hiphop_modern"),
            offlineBgm("trap-cloud-130", "空灵云端 Trap", 130, "hiphop_modern"),
            offlineBgm("cinema-cello-76", "电影大提琴脉冲", 76, "cinema"),
            offlineBgm("zen-felt-piano-72", "京都毛毡钢琴", 72, "cinema"),
            offlineBgm("editorial-plucks-104", "刊物极简拨弦", 104, "cinema"),
            offlineBgm("warm-study-96", "轻盈 Lo-Fi 鼓点", 96, "classic"),
            offlineBgm("pulse-minimal-120", "极简鼓点", 120, "classic"),
            offlineBgm("data-drive-128", "利落卡点", 128, "classic")
    );
    private static final Set<String> BUILTIN_BGM_IDS = FALLBACK_BUILTIN_BGMS.stream()
            .map(m -> String.valueOf(m.get("id")))
            .collect(java.util.stream.Collectors.toUnmodifiableSet());
    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    // Single server-side preview cache (bounded strictly to the 15 static built-in BGM IDs).
    private final Map<String, Map<String, Object>> builtinBgmPreviewCache = new ConcurrentHashMap<>();

    private static Map<String, Object> offlineBgm(String id, String name, int bpm, String category) {
        return Map.of("id", id, "name", name, "bpm", bpm, "beatOffsetMs", 0, "category", category, "isBuiltin", true);
    }

    static boolean isBuiltinBgmId(String id) {
        return id != null && BUILTIN_BGM_IDS.contains(id.trim());
    }

    public VideoAssetService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
    }

    public Map<String, Object> listStyles(long userId) {
        List<Map<String, Object>> styles = repository.listStyles(userId).stream()
                .map(support::signStyleUrls)
                .toList();
        return Map.of(
                "styles", styles,
                "knowledgeSourceCount", repository.countKnowledgeSources(userId)
        );
    }

    public Map<String, Object> listBgmCatalog(long userId) {
        List<Map<String, Object>> merged = new ArrayList<>();
        Set<String> seenIds = new java.util.LinkedHashSet<>();
        for (Map<String, Object> b : repository.listUserBgms(userId)) {
            Map<String, Object> copy = new LinkedHashMap<>(b);
            copy.remove("filePath");
            copy.put("mediaUrl", support.signMediaUrl(stringVal(b.get("mediaUrl"))));
            copy.putIfAbsent("isBuiltin", false);
            String id = stringVal(copy.get("id"));
            if (!id.isBlank() && seenIds.add(id)) {
                merged.add(copy);
            }
        }
        List<Map<String, Object>> builtins = loadBuiltinBgms();
        for (Map<String, Object> item : builtins) {
            String id = stringVal(item.get("id"));
            if (!id.isBlank() && seenIds.add(id)) {
                Map<String, Object> copy = new LinkedHashMap<>(item);
                copy.put("isBuiltin", true);
                merged.add(copy);
            }
        }
        return Map.of("ok", true, "tracks", merged);
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> loadBuiltinBgms() {
        try {
            Map<String, Object> pyResp = pythonVideoClient.listBgmCatalog(currentTraceId());
            if (pyResp != null && pyResp.get("tracks") instanceof List<?> raw && !raw.isEmpty()) {
                List<Map<String, Object>> out = new ArrayList<>();
                for (Object o : raw) {
                    if (o instanceof Map<?, ?> m) {
                        out.add((Map<String, Object>) m);
                    }
                }
                if (!out.isEmpty()) {
                    return out;
                }
            }
        } catch (Exception ignored) {
            // Fall back to static built-in BGM metadata when Python service is unavailable
        }
        return FALLBACK_BUILTIN_BGMS;
    }

    public Map<String, Object> uploadBgm(long userId, MultipartFile file, String customName, Integer bpmOverride, Integer offsetOverride) {
        if (file == null || file.isEmpty()) {
            throw ApiException.badRequest("请选择要导入的配乐音频文件。");
        }
        if (file.getSize() > MAX_BGM_BYTES) {
            throw ApiException.badRequest("单个配乐文件不能超过 20MB。");
        }
        String original = file.getOriginalFilename() != null ? file.getOriginalFilename().trim() : "bgm.mp3";
        String lower = original.toLowerCase();
        String ext = ALLOWED_BGM_EXTS.stream().filter(lower::endsWith).findFirst().orElse("");
        if (ext.isEmpty()) {
            throw ApiException.badRequest("仅支持导入 mp3 / wav / m4a / ogg / flac 格式音频。");
        }

        String bgmId = "bgm_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        String name = (customName != null && !customName.isBlank())
                ? customName.trim()
                : original.replaceFirst("\\.[^.]+$", "");
        if (name.length() > 60) name = name.substring(0, 60);

        Path root = support.resolveMediaRoot();
        String relKey = "u_" + userId + "/bgm/" + bgmId + ext;
        Path dest = root.resolve(relKey).normalize();
        if (!dest.startsWith(root)) {
            throw ApiException.badRequest("非法文件路径。");
        }
        try {
            Files.createDirectories(dest.getParent());
            Files.copy(file.getInputStream(), dest, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException ex) {
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "保存配乐文件失败：" + ex.getMessage());
        }

        int bpm = bpmOverride != null && bpmOverride >= 60 && bpmOverride <= 200 ? bpmOverride : 120;
        int offsetMs = offsetOverride != null && offsetOverride >= 0 ? offsetOverride : 0;
        if (bpmOverride == null) {
            try {
                Map<String, Object> analyzed = pythonVideoClient.analyzeBgm(Map.of("filePath", dest.toString()), currentTraceId());
                if (analyzed.get("bpm") instanceof Number n) bpm = Math.max(60, Math.min(200, n.intValue()));
                if (offsetOverride == null && analyzed.get("beatOffsetMs") instanceof Number n) offsetMs = Math.max(0, n.intValue());
            } catch (Exception ignored) {
                // Keep default 120 BPM if audio detector fails
            }
        }

        String mediaUrl = "/api/video/media/" + relKey;
        repository.insertUserBgm(bgmId, userId, name, dest.toString(), mediaUrl, bpm, offsetMs, 0);
        Map<String, Object> saved = new LinkedHashMap<>(repository.findUserBgm(userId, bgmId).orElseThrow());
        saved.remove("filePath");
        saved.put("mediaUrl", support.signMediaUrl(mediaUrl));
        return Map.of("ok", true, "track", saved);
    }

    public Map<String, Object> previewBgm(long userId, String bgmId) {
        String cleanId = stringVal(bgmId).trim();
        if (cleanId.isEmpty()) {
            throw ApiException.badRequest("请选择要试听的配乐。");
        }
        var userBgm = repository.findUserBgm(userId, cleanId);
        if (userBgm.isPresent()) {
            Map<String, Object> track = userBgm.get();
            return Map.of(
                    "ok", true,
                    "id", cleanId,
                    "name", stringVal(track.get("name")),
                    "bpm", track.getOrDefault("bpm", 120),
                    "mediaUrl", support.signMediaUrl(stringVal(track.get("mediaUrl")))
            );
        }
        if (!BUILTIN_BGM_IDS.contains(cleanId)) {
            throw ApiException.notFound("配乐不存在或无权试听。");
        }
        Map<String, Object> cached = builtinBgmPreviewCache.get(cleanId);
        if (cached != null) {
            return cached;
        }
        try {
            Map<String, Object> res = pythonVideoClient.previewBuiltinBgm(cleanId, currentTraceId());
            if (res != null && res.get("audioBase64") instanceof String b64 && !b64.isBlank()) {
                builtinBgmPreviewCache.put(cleanId, res);
                return res;
            }
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "内置配乐试听片段生成失败，请稍后重试。");
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
    }

    public Map<String, Object> deleteBgm(long userId, String bgmId) {
        Map<String, Object> existing = repository.findUserBgm(userId, bgmId).orElse(null);
        int deleted = repository.deleteUserBgm(userId, bgmId);
        if (deleted == 0) throw ApiException.notFound("配乐不存在或无权删除。");
        if (existing != null) {
            VideoMediaFileHelper.deleteBgmFileQuietly(
                    support.resolveMediaRoot(),
                    stringVal(existing.get("filePath")),
                    stringVal(existing.get("mediaUrl"))
            );
        }
        return Map.of("ok", true, "deletedId", bgmId);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> importStyle(long userId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请提供风格名称与风格描述。");
        String name = stringVal(body.get("name")).trim();
        if (name.isEmpty()) name = "自定义风格";
        if (name.length() > 40) name = name.substring(0, 40);

        boolean wantLlm = body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        if (!wantLlm && body.get("meta") instanceof Map<?, ?> visualMetaRaw) {
            Map<String, Object> cleanMeta = VideoStyleVisualBuilder.sanitizeVisualMeta(visualMetaRaw);
            String customMd = stringVal(body.get("compiledStyleMarkdown")).trim();
            if (customMd.length() > 8000) throw ApiException.badRequest("编译后风格规范过长。");
            String finalMd = customMd.isEmpty()
                    ? VideoStyleVisualBuilder.buildDeterministicMarkdown(name, cleanMeta)
                    : customMd;
            String id = "style_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
            String slug = "custom-" + id.substring(6);
            String rawDesc = stringVal(body.get("rawInput")).trim();
            repository.insertStyle(id, userId, slug, name, "可视化自定义风格", "visual_builder", rawDesc, finalMd, List.of(), cleanMeta);
            Map<String, Object> saved = repository.findStyleAccessible(userId, id)
                    .orElseThrow(() -> new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "风格保存失败。"));
            return Map.of("ok", true, "style", support.signStyleUrls(saved), "adaptNotes", List.of());
        }

        String rawInput = stringVal(body.get("rawInput")).trim();
        if (rawInput.isEmpty()) throw ApiException.badRequest("请粘贴风格规范文档或输入风格描述。");
        if (rawInput.length() > 12000) throw ApiException.badRequest("风格描述不能超过 12000 字。");

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("name", name);
        payload.put("rawInput", rawInput);
        boolean hasActiveKey = false;
        ConnectionService connectionService = support.getConnectionService();
        if (wantLlm && connectionService != null) {
            try {
                connectionService.resolveActiveLlmConfig(userId);
                hasActiveKey = true;
            } catch (ApiException ignored) {
                // Style compiler still works cleanly deterministically even before connecting an API key
            }
        }

        Map<String, Object> compiled = support.runWithOptionalLlmGuard(userId, "视频风格编译", hasActiveKey, false, Map.of(), null, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.compileStyle(payload, traceId);
        });

        String id = "style_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        String slug = "custom-" + id.substring(6);
        String compiledName = stringVal(compiled.get("name")).isBlank() ? name : stringVal(compiled.get("name"));
        String compiledMd = stringVal(compiled.get("compiledStyleMarkdown"));
        List<Object> adaptNotes = compiled.get("adaptNotes") instanceof List<?> l ? new ArrayList<>(l) : List.of();
        Map<String, Object> meta = compiled.get("meta") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();

        repository.insertStyle(id, userId, slug, compiledName, "用户导入编译风格", "imported_md", rawInput, compiledMd, adaptNotes, meta);
        Map<String, Object> saved = repository.findStyleAccessible(userId, id)
                .orElseThrow(() -> new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "风格保存失败。"));
        return Map.of("ok", true, "style", support.signStyleUrls(saved), "adaptNotes", adaptNotes);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> updateStyle(long userId, String styleId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> existing = repository.findStyleAccessible(userId, styleId)
                .orElseThrow(() -> ApiException.notFound("风格不存在或无权访问。"));
        if (existing.get("userId") == null) {
            throw ApiException.badRequest("内置系统风格不可直接修改，请复制或导入新风格。");
        }
        String name = stringVal(body.get("name")).isBlank() ? stringVal(existing.get("name")) : stringVal(body.get("name")).trim();
        if (name.length() > 40) name = name.substring(0, 40);
        Map<String, Object> meta;
        if (body.get("meta") instanceof Map<?, ?> rawMeta) {
            meta = VideoStyleVisualBuilder.sanitizeVisualMeta(rawMeta);
        } else {
            meta = (Map<String, Object>) existing.getOrDefault("meta", Map.of());
        }
        String md;
        if (Boolean.TRUE.equals(body.get("regenerateMarkdown")) && body.get("meta") instanceof Map<?, ?>) {
            md = VideoStyleVisualBuilder.buildDeterministicMarkdown(name, meta);
        } else {
            md = stringVal(body.get("compiledStyleMarkdown")).isBlank()
                    ? stringVal(existing.get("compiledStyleMarkdown"))
                    : stringVal(body.get("compiledStyleMarkdown"));
        }
        if (md.length() > 8000) throw ApiException.badRequest("编译后风格规范过长。");

        int updated = repository.updateUserStyle(userId, styleId, name, md, meta);
        if (updated == 0) throw ApiException.notFound("风格不存在或无权修改。");
        Map<String, Object> saved = repository.findStyleAccessible(userId, styleId).orElseThrow();
        return Map.of("ok", true, "style", support.signStyleUrls(saved));
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> previewStyle(long userId, String styleId) {
        Map<String, Object> style = repository.findStyleAccessible(userId, styleId)
                .orElseThrow(() -> ApiException.notFound("风格不存在或无权访问。"));
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("styleId", styleId);
        payload.put("name", style.get("name"));
        payload.put("compiledStyleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("meta", style.getOrDefault("meta", Map.of()));

        Map<String, Object> res;
        try {
            res = pythonVideoClient.previewStyle(payload, currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }

        Map<String, Object> mergedMeta = new LinkedHashMap<>((Map<String, Object>) style.getOrDefault("meta", Map.of()));
        mergedMeta.put("previewFrameUrl", stringVal(res.get("previewFrameUrl")));
        mergedMeta.put("previewClipUrl", stringVal(res.get("previewClipUrl")));
        if (style.get("userId") != null) {
            repository.updateStylePreviewMeta(userId, styleId, mergedMeta);
        }
        return Map.of(
                "ok", true,
                "previewFrameUrl", support.signMediaUrl(stringVal(mergedMeta.get("previewFrameUrl"))),
                "previewClipUrl", support.signMediaUrl(stringVal(mergedMeta.get("previewClipUrl"))),
                "qcReport", res.getOrDefault("qcReport", Map.of())
        );
    }

    public Map<String, Object> deleteStyle(long userId, String styleId) {
        int deleted = repository.deleteUserStyle(userId, styleId);
        if (deleted == 0) {
            throw ApiException.badRequest("只能删除自己导入的自定义风格，内置风格不可删除。");
        }
        return Map.of("ok", true, "deletedId", styleId);
    }
}
