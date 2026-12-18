package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import jakarta.annotation.PreDestroy;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@Service
public class VideoService {

    private static final Set<String> VALID_KNOWLEDGE_MODES = Set.of("NONE", "KB");
    private static final Set<String> VALID_AUDIO_MODES = Set.of("beat_sync", "narrated");
    private static final Set<Integer> PHASE12_ALLOWED_FPS = Set.of(30, 60);
    private static final Set<String> ALLOWED_BGM_EXTS = Set.of(".mp3", ".wav", ".m4a", ".ogg", ".flac");
    private static final long MAX_BGM_BYTES = 20L * 1024L * 1024L;

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoProgressHub progressHub;
    private final OrdoProperties properties;
    private final ExecutorService videoJobExecutor = Executors.newFixedThreadPool(4, r -> {
        Thread t = new Thread(r, "ordo-video-job");
        t.setDaemon(true);
        return t;
    });
    private ConnectionService connectionService;
    private ConnectionRepository connectionRepository;
    private AiConcurrencyLockService lockService;
    private AiDailyBudgetService budgetService;

    @PreDestroy
    public void shutdownExecutor() {
        videoJobExecutor.shutdownNow();
    }

    @org.springframework.beans.factory.annotation.Autowired(required = false)
    public void setConnectionService(ConnectionService connectionService) {
        this.connectionService = connectionService;
    }

    @org.springframework.beans.factory.annotation.Autowired(required = false)
    public void setConnectionRepository(ConnectionRepository connectionRepository) {
        this.connectionRepository = connectionRepository;
    }

    @org.springframework.beans.factory.annotation.Autowired(required = false)
    public void setLockService(AiConcurrencyLockService lockService) {
        this.lockService = lockService;
    }

    @org.springframework.beans.factory.annotation.Autowired(required = false)
    public void setBudgetService(AiDailyBudgetService budgetService) {
        this.budgetService = budgetService;
    }

    public VideoService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoProgressHub progressHub,
            OrdoProperties properties
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.progressHub = progressHub;
        this.properties = properties;
    }

    public Map<String, Object> listStyles(long userId) {
        List<Map<String, Object>> styles = repository.listStyles(userId).stream()
                .map(this::signStyleUrls)
                .toList();
        return Map.of(
                "styles", styles,
                "knowledgeSourceCount", repository.countKnowledgeSources(userId)
        );
    }

    public Map<String, Object> listBgmCatalog(long userId) {
        List<Map<String, Object>> uploaded = repository.listUserBgms(userId).stream()
                .map(b -> {
                    Map<String, Object> copy = new LinkedHashMap<>(b);
                    copy.remove("filePath");
                    copy.put("mediaUrl", signMediaUrl(stringVal(b.get("mediaUrl"))));
                    return copy;
                })
                .toList();
        return Map.of("ok", true, "tracks", uploaded);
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

        Path root = resolveMediaRoot();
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
        saved.put("mediaUrl", signMediaUrl(mediaUrl));
        return Map.of("ok", true, "track", saved);
    }

    public Map<String, Object> deleteBgm(long userId, String bgmId) {
        int deleted = repository.deleteUserBgm(userId, bgmId);
        if (deleted == 0) throw ApiException.notFound("配乐不存在或无权删除。");
        return Map.of("ok", true, "deletedId", bgmId);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> importStyle(long userId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请提供风格名称与风格描述。");
        String rawInput = stringVal(body.get("rawInput")).trim();
        if (rawInput.isEmpty()) throw ApiException.badRequest("请粘贴风格规范文档或输入风格描述。");
        if (rawInput.length() > 12000) throw ApiException.badRequest("风格描述不能超过 12000 字。");
        String name = stringVal(body.get("name")).trim();
        if (name.isEmpty()) name = "自定义风格";
        if (name.length() > 40) name = name.substring(0, 40);

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("name", name);
        payload.put("rawInput", rawInput);
        boolean wantLlm = body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        boolean hasActiveKey = false;
        if (wantLlm && connectionService != null) {
            try {
                connectionService.resolveActiveLlmConfig(userId);
                hasActiveKey = true;
            } catch (ApiException ignored) {
                // Style compiler still works cleanly deterministically even before connecting an API key
            }
        }

        Map<String, Object> compiled = runWithOptionalLlmGuard(userId, "视频风格编译", hasActiveKey, (llmCfg, traceId) -> {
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
        return Map.of("ok", true, "style", saved, "adaptNotes", adaptNotes);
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
        String md = stringVal(body.get("compiledStyleMarkdown")).isBlank()
                ? stringVal(existing.get("compiledStyleMarkdown"))
                : stringVal(body.get("compiledStyleMarkdown"));
        if (md.length() > 8000) throw ApiException.badRequest("编译后风格规范过长。");
        Map<String, Object> meta = body.get("meta") instanceof Map<?, ?> m
                ? (Map<String, Object>) m
                : (Map<String, Object>) existing.getOrDefault("meta", Map.of());

        int updated = repository.updateUserStyle(userId, styleId, name, md, meta);
        if (updated == 0) throw ApiException.notFound("风格不存在或无权修改。");
        return Map.of("ok", true, "style", repository.findStyleAccessible(userId, styleId).orElseThrow());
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
                "previewFrameUrl", signMediaUrl(stringVal(mergedMeta.get("previewFrameUrl"))),
                "previewClipUrl", signMediaUrl(stringVal(mergedMeta.get("previewClipUrl"))),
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

    public Map<String, Object> listProjects(long userId) {
        return Map.of(
                "projects", repository.listProjects(userId),
                "knowledgeSourceCount", repository.countKnowledgeSources(userId)
        );
    }

    public Map<String, Object> getProjectDetail(long userId, String projectId) {
        Map<String, Object> project = signProjectUrls(repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。")));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId).stream()
                .map(this::signSceneUrls)
                .toList();
        return Map.of("ok", true, "project", project, "scenes", scenes);
    }

    public Map<String, Object> createProject(long userId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");

        // Mandatory explicit knowledgeMode selection (NONE | KB)
        String knowledgeMode = stringVal(body.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(knowledgeMode)) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    "创建视频前必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
                    "KNOWLEDGE_MODE_REQUIRED"
            );
        }

        // Front-gate empty KB interception
        if ("KB".equals(knowledgeMode) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(
                    HttpStatus.UNPROCESSABLE_ENTITY,
                    "当前工作区知识库资料为 0，请先上传知识库资料或改选「独立创作」模式。",
                    "EMPTY_KNOWLEDGE_BASE"
            );
        }

        String topic = stringVal(body.get("topic")).trim();
        if (topic.isEmpty() || topic.length() > 240) {
            throw ApiException.badRequest("视频选题不能为空，且不超过 240 字。");
        }

        String audioMode = stringVal(body.get("audioMode")).isBlank() ? "beat_sync" : stringVal(body.get("audioMode")).trim();
        if (!VALID_AUDIO_MODES.contains(audioMode)) {
            throw ApiException.badRequest("audioMode 必须为 beat_sync 或 narrated。");
        }

        int targetFps = body.get("targetFps") instanceof Number n ? n.intValue() : 60;
        if (!PHASE12_ALLOWED_FPS.contains(targetFps)) {
            throw ApiException.badRequest("当前阶段仅支持 30fps（预览）或 60fps（发布成片），120fps 将在 Phase 3 开放。");
        }

        String aspectRatio = stringVal(body.get("aspectRatio")).isBlank() ? "9:16" : stringVal(body.get("aspectRatio")).trim();
        if (!"9:16".equals(aspectRatio)) {
            throw ApiException.badRequest("当前阶段锁定 9:16（1080×1920）竖屏，16:9 横屏将在 Phase 3 开放。");
        }

        String rawStyleId = stringVal(body.get("styleId")).trim();
        String styleId = (rawStyleId.isEmpty() || "none".equalsIgnoreCase(rawStyleId)) ? null : rawStyleId;
        if (styleId != null) {
            repository.findStyleAccessible(userId, styleId)
                    .orElseThrow(() -> ApiException.badRequest("所选视频风格不存在或无权使用。"));
        }

        String rawBgmId = stringVal(body.get("bgmId")).trim();
        String bgmId = (rawBgmId.isEmpty() || "none".equalsIgnoreCase(rawBgmId)) ? "" : rawBgmId;
        int bgmBpm = body.get("bgmBpm") instanceof Number n ? Math.max(60, Math.min(200, n.intValue())) : 120;
        int bgmOffset = body.get("bgmBeatOffsetMs") instanceof Number n ? Math.max(0, n.intValue()) : 0;
        if (!bgmId.isEmpty()) {
            var userBgm = repository.findUserBgm(userId, bgmId);
            if (userBgm.isPresent()) {
                bgmBpm = ((Number) userBgm.get().get("bpm")).intValue();
                bgmOffset = ((Number) userBgm.get().get("beatOffsetMs")).intValue();
            }
        }

        String projectId = "vproj_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        Map<String, Object> record = new LinkedHashMap<>();
        record.put("id", projectId);
        record.put("userId", userId);
        record.put("itemId", body.get("itemId") instanceof String s && !s.isBlank() ? s.trim() : null);
        record.put("title", stringVal(body.get("title")).isBlank() ? topic.substring(0, Math.min(48, topic.length())) : stringVal(body.get("title")).trim());
        record.put("topic", topic);
        record.put("referenceText", stringVal(body.get("referenceText")).trim());
        record.put("knowledgeMode", knowledgeMode);
        record.put("styleId", styleId);
        record.put("audioMode", audioMode);
        record.put("burnSubtitles", body.get("burnSubtitles") == null || Boolean.TRUE.equals(body.get("burnSubtitles")));
        record.put("targetFps", targetFps);
        record.put("aspectRatio", aspectRatio);
        record.put("ttsProvider", "edge-tts");
        record.put("voiceId", stringVal(body.get("voiceId")).isBlank() ? "zh-CN-XiaoxiaoNeural" : stringVal(body.get("voiceId")).trim());
        record.put("bgmId", bgmId);
        record.put("bgmBpm", bgmBpm);
        record.put("bgmBeatOffsetMs", bgmOffset);

        repository.insertProject(record);
        return Map.of("ok", true, "project", repository.findProject(userId, projectId).orElseThrow());
    }

    public Map<String, Object> deleteProject(long userId, String projectId) {
        int deleted = repository.deleteProject(userId, projectId);
        if (deleted == 0) throw ApiException.notFound("视频项目不存在。");
        return Map.of("ok", true, "deletedId", projectId);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> generateStoryboard(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));

        String km = body != null && body.get("knowledgeMode") != null
                ? stringVal(body.get("knowledgeMode")).trim().toUpperCase()
                : stringVal(project.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(km)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "生成分镜必须指定有效 knowledgeMode（NONE/KB）。", "KNOWLEDGE_MODE_REQUIRED");
        }
        if ("KB".equals(km) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "当前工作区知识库资料为 0，请先上传资料或改选独立创作。", "EMPTY_KNOWLEDGE_BASE");
        }

        Map<String, Object> style = resolveStyleForProject(userId, stringVal(project.get("styleId")).trim());
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("topic", project.get("topic"));
        payload.put("knowledgeMode", km);
        payload.put("audioMode", project.get("audioMode"));
        payload.put("referenceText", project.getOrDefault("referenceText", ""));
        payload.put("bgmId", project.get("bgmId"));
        payload.put("bgmBpm", project.get("bgmBpm"));
        payload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
        payload.put("voiceId", project.get("voiceId"));
        payload.put("sceneCount", body != null && body.get("sceneCount") instanceof Number n ? n.intValue() : 4);
        payload.put("synthesizeTts", body != null && Boolean.TRUE.equals(body.get("synthesizeTts")));
        payload.put("styleName", stringVal(style.get("name")));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));

        // Default to real BYOK LLM (never silently degrade to fake template when user is using the studio)
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        Map<String, Object> res = runWithOptionalLlmGuard(userId, "视频分镜策划", useLlm, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.generateStoryboard(payload, traceId);
        });

        List<Map<String, Object>> rawScenes = res.get("scenes") instanceof List<?> list
                ? (List<Map<String, Object>>) list
                : List.of();
        List<Map<String, Object>> prepared = new ArrayList<>();
        for (int i = 0; i < rawScenes.size(); i++) {
            Map<String, Object> s = new LinkedHashMap<>(rawScenes.get(i));
            s.put("id", "vsc_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12));
            s.put("sceneOrder", i + 1);
            prepared.add(s);
        }

        Map<String, Object> factBundle = new LinkedHashMap<>(
                res.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        String visualBible = stringVal(res.get("visualBible"));
        if (!visualBible.isBlank()) {
            factBundle.put("visualBible", visualBible);
        }
        repository.updateProjectFactsAndStatus(userId, projectId, factBundle, "STORYBOARD_READY");
        repository.replaceProjectScenes(userId, projectId, prepared);

        return Map.of(
                "ok", true,
                "factBundle", factBundle,
                "visualBible", visualBible,
                "scenes", repository.listScenes(userId, projectId)
        );
    }

    public Map<String, Object> updateScene(long userId, String sceneId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> existing = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单幕不存在。"));
        String badge = body.containsKey("badge") ? stringVal(body.get("badge")).trim() : stringVal(existing.get("badge"));
        String keyword = body.containsKey("keyword") ? stringVal(body.get("keyword")).trim() : stringVal(existing.get("keyword"));
        String narration = body.containsKey("narration") ? stringVal(body.get("narration")).trim() : stringVal(existing.get("narration"));
        String visualIntent = body.containsKey("visualIntent") ? stringVal(body.get("visualIntent")).trim() : stringVal(existing.get("visualIntent"));
        int oldBeats = existing.get("beatCount") instanceof Number n ? n.intValue() : 8;
        int beatCount = body.get("beatCount") instanceof Number n ? Math.max(4, Math.min(16, n.intValue())) : oldBeats;

        boolean narrationChanged = !narration.equals(stringVal(existing.get("narration")));
        boolean beatsChanged = beatCount != oldBeats;
        repository.updateSceneEditableFields(userId, sceneId, badge, keyword, narration, visualIntent, beatCount);

        // Refresh single-scene timing/TTS when narration (narrated mode) or beatCount (beat_sync mode) changes
        String projectId = stringVal(existing.get("projectId"));
        if ((narrationChanged || beatsChanged) && !projectId.isBlank()) {
            repository.findProject(userId, projectId).ifPresent(project -> {
                String audioMode = stringVal(project.get("audioMode"));
                boolean needRefresh = ("narrated".equals(audioMode) && narrationChanged)
                        || ("beat_sync".equals(audioMode) && beatsChanged);
                if (!needRefresh) return;
                try {
                    Map<String, Object> tPayload = new LinkedHashMap<>();
                    tPayload.put("userId", userId);
                    tPayload.put("projectId", projectId);
                    tPayload.put("sceneId", sceneId);
                    tPayload.put("audioMode", audioMode);
                    tPayload.put("narration", narration);
                    tPayload.put("beatCount", beatCount);
                    tPayload.put("bgmBpm", project.getOrDefault("bgmBpm", 120));
                    tPayload.put("bgmBeatOffsetMs", project.getOrDefault("bgmBeatOffsetMs", 0));
                    tPayload.put("voiceId", project.getOrDefault("voiceId", "zh-CN-XiaoxiaoNeural"));
                    tPayload.put("synthesizeTts", "narrated".equals(audioMode));
                    Map<String, Object> refreshed = pythonVideoClient.refreshSceneTiming(tPayload, currentTraceId());
                    if (refreshed != null && Boolean.TRUE.equals(refreshed.get("ok"))) {
                        int durMs = refreshed.get("audioDurationMs") instanceof Number n ? n.intValue() : 4000;
                        List<?> beats = refreshed.get("beats") instanceof List<?> l ? l : List.of();
                        List<?> words = refreshed.get("audioWords") instanceof List<?> l ? l : List.of();
                        repository.updateSceneTiming(
                                userId,
                                sceneId,
                                beatCount,
                                beats,
                                stringVal(refreshed.get("audioUrl")),
                                durMs,
                                words
                        );
                    }
                } catch (Exception ignored) {
                    // Keep editable copy saved even if offline TTS refresh fails
                }
            });
        }
        return Map.of("ok", true, "scene", signSceneUrls(repository.findScene(userId, sceneId).orElseThrow()));
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单幕不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));
        String styleId = stringVal(project.get("styleId")).trim();
        Map<String, Object> style = resolveStyleForProject(userId, styleId);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        int sceneOrder = ((Number) scene.get("sceneOrder")).intValue();
        String prevSummary = "";
        for (Map<String, Object> other : allScenes) {
            if (((Number) other.get("sceneOrder")).intValue() == sceneOrder - 1) {
                prevSummary = stringVal(other.get("keyword")) + "：" + stringVal(other.get("visualIntent"));
                break;
            }
        }
        String visualBible = project.get("factBundle") instanceof Map<?, ?> fb ? stringVal(fb.get("visualBible")) : "";

        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_CODE", 30);
        emitProgress(jobId, "RUNNING", 15, "正在调用大模型编写 Canvas 2D 动效代码并执行 Skia 质检…", Map.of("sceneId", sceneId));

        Map<String, Object> sceneBrief = new LinkedHashMap<>();
        sceneBrief.put("id", scene.get("id"));
        sceneBrief.put("sceneOrder", sceneOrder);
        sceneBrief.put("shotType", stringVal(scene.get("shotType")));
        sceneBrief.put("cameraMove", stringVal(scene.get("cameraMove")));
        sceneBrief.put("stepTag", stringVal(scene.get("stepTag")).isBlank() ? String.format("STEP %02d", sceneOrder) : stringVal(scene.get("stepTag")));
        sceneBrief.put("badge", stringVal(scene.get("badge")));
        sceneBrief.put("keyword", stringVal(scene.get("keyword")));
        sceneBrief.put("narration", stringVal(scene.get("narration")));
        sceneBrief.put("visualIntent", stringVal(scene.get("visualIntent")));
        sceneBrief.put("transitionHint", stringVal(scene.get("transitionHint")));
        sceneBrief.put("durationSec", scene.getOrDefault("durationSec", 4.0));
        sceneBrief.put("beats", scene.getOrDefault("beats", List.of()));
        sceneBrief.put("audioWords", scene.getOrDefault("audioWords", List.of()));

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("sceneId", sceneId);
        payload.put("sceneIndex", Math.max(0, sceneOrder - 1));
        payload.put("totalScenes", Math.max(1, allScenes.size()));
        payload.put("visualBible", visualBible);
        payload.put("prevSceneSummary", prevSummary);
        payload.put("scene", sceneBrief);
        payload.put("styleSlug", style.get("slug"));
        payload.put("styleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));
        payload.put("audioMode", project.get("audioMode"));
        payload.put("burnSubtitles", project.get("burnSubtitles"));
        payload.put("instruction", body != null ? stringVal(body.get("instruction")).trim() : "");

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        try {
            Map<String, Object> res = runWithOptionalLlmGuard(userId, "视频单幕代码生成", useLlm, (llmCfg, traceId) -> {
                if (llmCfg != null) payload.put("llmConfig", llmCfg);
                return pythonVideoClient.generateSceneCode(payload, traceId);
            });
            String status = stringVal(res.get("status")).isBlank() ? "CODE_READY" : stringVal(res.get("status"));
            repository.updateSceneCodeAndPreview(
                    userId,
                    sceneId,
                    stringVal(res.get("code")),
                    res.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                    res.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of(),
                    res.get("previewFrames") instanceof List<?> l ? l : List.of(),
                    stringVal(res.get("previewClipUrl")),
                    status
            );
            Map<String, Object> updatedScene = signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
            // Refresh full 30fps preview automatically if all scenes already have previews
            tryAutoStitchFullPreview(userId, projectId);
            repository.updateJobStatus(jobId, "DONE", 100, "", Map.of("scene", updatedScene));
            emitProgress(jobId, "DONE", 100, "单幕代码与 30fps 预览片已生成", Map.of("sceneId", sceneId, "status", status));
            return Map.of("ok", true, "jobId", jobId, "scene", updatedScene);
        } catch (ApiException ex) {
            repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of("sceneId", sceneId));
            throw ex;
        }
    }

    public Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再生成单幕画面。");
        }
        boolean force = body != null && Boolean.TRUE.equals(body.get("force"));
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));

        if (async) {
            String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
            String traceId = currentTraceId();
            repository.insertJob(jobId, userId, projectId, null, "GENERATE_ALL", 30);
            emitProgress(jobId, "QUEUED", 2, "已创建批量生成任务，正在排队启动…", Map.of("projectId", projectId));
            videoJobExecutor.submit(() -> {
                MDC.put("traceId", traceId);
                try {
                    runGenerateAllScenesInternal(userId, projectId, scenes, force, useLlm, jobId);
                } catch (Exception ex) {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "批量生成单幕画面失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                    emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                } finally {
                    MDC.clear();
                }
            });
            return Map.of("ok", true, "async", true, "jobId", jobId);
        }

        int generatedCount = runGenerateAllScenesInternal(userId, projectId, scenes, force, useLlm, null);
        return Map.of(
                "ok", true,
                "generatedCount", generatedCount,
                "scenes", repository.listScenes(userId, projectId).stream().map(this::signSceneUrls).toList()
        );
    }

    private int runGenerateAllScenesInternal(
            long userId,
            String projectId,
            List<Map<String, Object>> scenes,
            boolean force,
            boolean useLlm,
            String jobId
    ) {
        int total = scenes.size();
        int generatedCount = 0;
        for (int i = 0; i < total; i++) {
            Map<String, Object> sc = scenes.get(i);
            String scId = stringVal(sc.get("id"));
            int pct = 5 + (int) Math.round((i / (double) Math.max(1, total)) * 90.0);
            if (force || stringVal(sc.get("codeContent")).isBlank()) {
                if (jobId != null) {
                    repository.updateJobStatus(jobId, "RUNNING", pct, "", Map.of("currentScene", i + 1, "totalScenes", total));
                    emitProgress(jobId, "RUNNING", pct, "正在生成第 " + (i + 1) + "/" + total + " 幕代码与 30fps 预览…", Map.of("sceneId", scId, "currentScene", i + 1, "totalScenes", total));
                }
                regenerateSceneCode(userId, scId, Map.of("useLlm", useLlm));
                generatedCount++;
            } else if (jobId != null) {
                emitProgress(jobId, "RUNNING", pct, "第 " + (i + 1) + "/" + total + " 幕命中已有画面缓存", Map.of("sceneId", scId));
            }
        }
        if (jobId != null) {
            repository.updateJobStatus(jobId, "RUNNING", 96, "", Map.of("projectId", projectId));
            emitProgress(jobId, "RUNNING", 96, "正在 1 秒无损瞬拼 30fps 整片预览…", Map.of("projectId", projectId));
        }
        String previewVideoUrl = tryAutoStitchFullPreview(userId, projectId);
        if (jobId != null) {
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("generatedCount", generatedCount);
            result.put("totalScenes", total);
            result.put("previewVideoUrl", previewVideoUrl);
            repository.updateJobStatus(jobId, "DONE", 100, "", result);
            emitProgress(jobId, "DONE", 100, "全部 " + total + " 幕预览与整片预览已就绪", result);
        }
        return generatedCount;
    }

    /**
     * Fast (~1s) lossless `-c:v copy` concat of all scenes' 30fps preview clips + audio for full-film preview.
     */
    public Map<String, Object> buildFullPreview(long userId, String projectId) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜。");
        }
        for (Map<String, Object> s : scenes) {
            if (stringVal(s.get("previewClipUrl")).isBlank() && stringVal(s.get("renderedClipUrl")).isBlank()) {
                throw ApiException.badRequest("还有未生成预览画面的分镜，请先点击「一键生成全部画面」。");
            }
        }
        Map<String, Object> muxPayload = new LinkedHashMap<>();
        muxPayload.put("userId", userId);
        muxPayload.put("projectId", projectId);
        muxPayload.put("audioMode", project.get("audioMode"));
        String bgmId = stringVal(project.get("bgmId"));
        muxPayload.put("bgmId", bgmId);
        if (!bgmId.isEmpty()) {
            repository.findUserBgm(userId, bgmId).ifPresent(b -> muxPayload.put("bgmPath", b.get("filePath")));
        }
        muxPayload.put("bgmBpm", project.get("bgmBpm"));
        muxPayload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
        muxPayload.put("scenes", scenes);

        Map<String, Object> res;
        try {
            res = pythonVideoClient.previewMuxProject(muxPayload, currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
        String rawUrl = stringVal(res.get("previewVideoUrl"));
        repository.updateProjectPreviewVideo(userId, projectId, rawUrl);
        String signed = signMediaUrl(rawUrl);
        return Map.of(
                "ok", true,
                "previewVideoUrl", signed,
                "project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
        );
    }

    private String tryAutoStitchFullPreview(long userId, String projectId) {
        try {
            List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
            if (scenes.isEmpty()) return "";
            boolean allReady = scenes.stream().allMatch(
                    s -> !stringVal(s.get("previewClipUrl")).isBlank() || !stringVal(s.get("renderedClipUrl")).isBlank()
            );
            if (!allReady) return "";
            Map<String, Object> out = buildFullPreview(userId, projectId);
            return stringVal(out.get("previewVideoUrl"));
        } catch (Exception ignored) {
            return "";
        }
    }

    /**
     * 0-Token instant theme switch: updates project's style_id, clears cached final rendered clips,
     * and optionally re-renders the active scene's 30fps preview with zero LLM tokens.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        String rawStyleId = body != null ? stringVal(body.get("styleId")).trim() : "";
        String styleId = (rawStyleId.isEmpty() || "none".equalsIgnoreCase(rawStyleId)) ? null : rawStyleId;
        if (styleId != null) {
            repository.findStyleAccessible(userId, styleId)
                    .orElseThrow(() -> ApiException.badRequest("所选风格不存在或无权使用。"));
        }
        repository.updateProjectStyle(userId, projectId, styleId);

        String previewSceneId = body != null ? stringVal(body.get("previewSceneId")).trim() : "";
        Map<String, Object> newStyle = resolveStyleForProject(userId, styleId);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        Map<String, Object> targetScene = null;
        if (!previewSceneId.isBlank()) {
            targetScene = allScenes.stream().filter(s -> previewSceneId.equals(s.get("id"))).findFirst().orElse(null);
        }
        if (targetScene == null) {
            targetScene = allScenes.stream().filter(s -> !stringVal(s.get("codeContent")).isBlank()).findFirst().orElse(null);
        }
        if (targetScene != null && !stringVal(targetScene.get("codeContent")).isBlank()) {
            try {
                Map<String, Object> pPayload = new LinkedHashMap<>();
                pPayload.put("userId", userId);
                pPayload.put("projectId", projectId);
                pPayload.put("sceneId", targetScene.get("id"));
                pPayload.put("code", targetScene.get("codeContent"));
                pPayload.put("durationSec", targetScene.getOrDefault("durationSec", 4.0));
                pPayload.put("beats", targetScene.getOrDefault("beats", List.of()));
                pPayload.put("styleMeta", newStyle.getOrDefault("meta", Map.of()));
                pPayload.put("audioMode", project.get("audioMode"));
                pPayload.put("burnSubtitles", project.get("burnSubtitles"));
                pPayload.put("audioWords", targetScene.getOrDefault("audioWords", List.of()));
                Map<String, Object> prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
                if (prevRes != null && Boolean.TRUE.equals(prevRes.get("ok"))) {
                    repository.updateScenePreviewOnly(
                            userId,
                            stringVal(targetScene.get("id")),
                            prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                            stringVal(prevRes.get("previewClipUrl")),
                            prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                    );
                }
            } catch (Exception ignored) {
                // Keep style switch successful even if preview re-render is skipped
            }
        }
        return getProjectDetail(userId, projectId);
    }

    public Map<String, Object> renderProject(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再导出视频。");
        }

        int fps = body != null && body.get("fps") instanceof Number n
                ? n.intValue()
                : ((Number) project.get("targetFps")).intValue();
        if (!PHASE12_ALLOWED_FPS.contains(fps)) {
            throw ApiException.badRequest("当前阶段仅支持 30fps 或 60fps 导出。");
        }

        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        repository.insertJob(jobId, userId, projectId, null, "FINAL_MUX", fps);

        if (async) {
            String traceId = currentTraceId();
            emitProgress(jobId, "QUEUED", 2, "已创建 " + fps + "fps 导出任务，正在排队启动…", Map.of("projectId", projectId));
            videoJobExecutor.submit(() -> {
                MDC.put("traceId", traceId);
                try {
                    executeRenderProject(userId, projectId, project, scenes, fps, jobId);
                } catch (Exception ex) {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "成片渲染导出失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                    emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                } finally {
                    MDC.clear();
                }
            });
            return Map.of("ok", true, "async", true, "jobId", jobId);
        }

        return executeRenderProject(userId, projectId, project, scenes, fps, jobId);
    }

    private Map<String, Object> executeRenderProject(
            long userId,
            String projectId,
            Map<String, Object> project,
            List<Map<String, Object>> scenes,
            int fps,
            String jobId
    ) {
        Map<String, Object> style = resolveStyleForProject(userId, stringVal(project.get("styleId")).trim());
        emitProgress(jobId, "RUNNING", 5, "正在检查各幕缓存并启动原生 Skia 渲染…", Map.of("projectId", projectId));

        try {
            List<Map<String, Object>> muxScenes = new ArrayList<>();
            int total = scenes.size();
            for (int i = 0; i < total; i++) {
                Map<String, Object> scene = scenes.get(i);
                String sceneId = stringVal(scene.get("id"));
                // Generate code automatically if scene hasn't compiled yet
                if (stringVal(scene.get("codeContent")).isBlank()) {
                    int genPct = 8 + (int) Math.round((i / (double) total) * 35.0);
                    repository.updateJobStatus(jobId, "RUNNING", genPct, "", Map.of("sceneId", sceneId));
                    emitProgress(jobId, "RUNNING", genPct, "第 " + (i + 1) + "/" + total + " 幕尚无代码，正在调用大模型编写动效…", Map.of("sceneId", sceneId));
                    Map<String, Object> genOut = regenerateSceneCode(userId, sceneId, Map.of());
                    @SuppressWarnings("unchecked")
                    Map<String, Object> refreshed = (Map<String, Object>) genOut.get("scene");
                    scene = refreshed;
                }

                // Cache hit check: reuse rendered_clip_url if already rendered at target fps
                String clipUrl = stringVal(scene.get("renderedClipUrl"));
                int renderedFps = ((Number) scene.getOrDefault("renderedFps", 0)).intValue();
                if (clipUrl.isBlank() || renderedFps != fps) {
                    int pct = 20 + (int) Math.round(((i + 0.5) / total) * 62.0);
                    repository.updateJobStatus(jobId, "RUNNING", pct, "", Map.of("sceneId", sceneId));
                    emitProgress(jobId, "RUNNING", pct, "正在 Skia 渲染第 " + (i + 1) + "/" + total + " 幕 (" + fps + "fps)…", Map.of("sceneId", sceneId));
                    Map<String, Object> rPayload = new LinkedHashMap<>();
                    rPayload.put("userId", userId);
                    rPayload.put("projectId", projectId);
                    rPayload.put("sceneId", sceneId);
                    rPayload.put("code", scene.get("codeContent"));
                    rPayload.put("durationSec", scene.get("durationSec"));
                    rPayload.put("fps", fps);
                    rPayload.put("beats", scene.getOrDefault("beats", List.of()));
                    rPayload.put("styleMeta", style.getOrDefault("meta", Map.of()));
                    rPayload.put("audioMode", project.get("audioMode"));
                    rPayload.put("burnSubtitles", project.get("burnSubtitles"));
                    rPayload.put("audioWords", scene.getOrDefault("audioWords", List.of()));
                    Map<String, Object> renderRes = pythonVideoClient.renderScene(rPayload, currentTraceId());
                    clipUrl = stringVal(renderRes.get("renderedClipUrl"));
                    repository.updateSceneRenderedClip(userId, sceneId, clipUrl, fps);
                }

                Map<String, Object> muxScene = new LinkedHashMap<>(scene);
                muxScene.put("renderedClipUrl", clipUrl);
                muxScenes.add(muxScene);
            }

            repository.updateJobStatus(jobId, "RUNNING", 86, "", Map.of("projectId", projectId));
            emitProgress(jobId, "RUNNING", 86, "正在通过 FFmpeg -c:v copy 无损拼接与混音…", Map.of("projectId", projectId));
            Map<String, Object> muxPayload = new LinkedHashMap<>();
            muxPayload.put("userId", userId);
            muxPayload.put("projectId", projectId);
            muxPayload.put("audioMode", project.get("audioMode"));
            String bgmId = stringVal(project.get("bgmId"));
            muxPayload.put("bgmId", bgmId);
            if (!bgmId.isEmpty()) {
                repository.findUserBgm(userId, bgmId).ifPresent(b -> muxPayload.put("bgmPath", b.get("filePath")));
            }
            muxPayload.put("bgmBpm", project.get("bgmBpm"));
            muxPayload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
            muxPayload.put("scenes", muxScenes);

            Map<String, Object> muxRes = pythonVideoClient.muxProject(muxPayload, currentTraceId());
            String videoUrl = stringVal(muxRes.get("outputVideoUrl"));
            String srtUrl = stringVal(muxRes.get("outputSrtUrl"));
            repository.updateProjectOutput(userId, projectId, videoUrl, srtUrl, "RENDERED");

            String signedVideoUrl = signMediaUrl(videoUrl);
            String signedSrtUrl = signMediaUrl(srtUrl);
            Map<String, Object> finalResult = Map.of(
                    "outputVideoUrl", signedVideoUrl,
                    "outputSrtUrl", signedSrtUrl,
                    "fps", fps,
                    "losslessVideoCopy", true
            );
            repository.updateJobStatus(jobId, "DONE", 100, "", finalResult);
            emitProgress(jobId, "DONE", 100, "1080p 成片已导出完成", finalResult);

            return Map.of(
                    "ok", true,
                    "jobId", jobId,
                    "outputVideoUrl", signedVideoUrl,
                    "outputSrtUrl", signedSrtUrl,
                    "project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
            );
        } catch (PythonWorkflowException ex) {
            repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        } catch (ApiException ex) {
            repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            throw ex;
        }
    }

    public Map<String, Object> getJobSnapshot(long userId, String jobId) {
        return repository.findJob(userId, jobId)
                .orElseThrow(() -> ApiException.notFound("渲染任务不存在。"));
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> handleInternalCallback(String providedToken, String jobId, Map<String, Object> body) {
        if (!verifyInternalToken(providedToken)) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Unauthorized internal callback");
        }
        String status = stringVal(body.get("status")).isBlank() ? "RUNNING" : stringVal(body.get("status"));
        int progress = body.get("progress") instanceof Number n ? n.intValue() : 0;
        String error = stringVal(body.get("errorMessage"));
        Map<String, Object> result = body.get("result") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        repository.updateJobStatus(jobId, status, progress, error, result);
        emitProgress(jobId, status, progress, stringVal(body.get("message")), result);
        return Map.of("ok", true);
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
        return base + "?exp=" + exp + "&sig=" + sig;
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

    private Path resolveMediaRoot() {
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
    private Map<String, Object> signStyleUrls(Map<String, Object> style) {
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

    private Map<String, Object> signProjectUrls(Map<String, Object> project) {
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

    private Map<String, Object> signSceneUrls(Map<String, Object> scene) {
        Map<String, Object> copy = new LinkedHashMap<>(scene);
        if (copy.get("previewClipUrl") instanceof String s && !s.isBlank()) {
            copy.put("previewClipUrl", signMediaUrl(s));
        }
        if (copy.get("renderedClipUrl") instanceof String s && !s.isBlank()) {
            copy.put("renderedClipUrl", signMediaUrl(s));
        }
        if (copy.get("previewFrames") instanceof List<?> frames) {
            List<String> signed = frames.stream()
                    .map(f -> signMediaUrl(stringVal(f)))
                    .toList();
            copy.put("previewFrames", signed);
        }
        return copy;
    }

    private void emitProgress(String jobId, String status, int progress, String message, Map<String, Object> data) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("jobId", jobId);
        payload.put("status", status);
        payload.put("progress", progress);
        payload.put("message", message != null ? message : "");
        payload.put("data", data != null ? data : Map.of());
        progressHub.publish(jobId, payload);
    }

    private Map<String, Object> resolveStyleForProject(long userId, String styleId) {
        Map<String, Object> neutralLight = Map.of(
                "name", "寓言暖纸科普风",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "",
                "meta", Map.of("bgStops", List.of("#FBF8F1", "#F4EDE0", "#EFE6D5"), "textPrimary", "#1C1917", "accent", "#DC2626")
        );
        if (styleId == null || styleId.isBlank()) {
            return neutralLight;
        }
        return repository.findStyleAccessible(userId, styleId).orElse(neutralLight);
    }

    private Map<String, Object> toLlmPayload(ConnectionService.ResolvedLlmConfig active) {
        Map<String, Object> cfg = new LinkedHashMap<>();
        cfg.put("providerId", active.providerId());
        cfg.put("providerName", active.providerName());
        cfg.put("baseUrl", active.baseUrl());
        cfg.put("model", active.model());
        cfg.put("apiKey", active.apiKey() != null ? active.apiKey() : "");
        cfg.put("allowLocalHttp", properties.guard().allowLocalHttp());
        cfg.put("checkBalance", "DeepSeek".equals(active.providerId()));
        return cfg;
    }

    @FunctionalInterface
    private interface VideoLlmRunner {
        Map<String, Object> run(Map<String, Object> llmConfig, String traceId);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> runWithOptionalLlmGuard(
            long userId,
            String taskLabel,
            boolean useLlm,
            VideoLlmRunner runner
    ) {
        String traceId = currentTraceId();
        if (!useLlm || connectionService == null) {
            try {
                return runner.run(null, traceId);
            } catch (PythonWorkflowException ex) {
                throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
            }
        }

        // Strict BYOK credential resolution: throws clear 400 if user hasn't connected a verified key
        ConnectionService.ResolvedLlmConfig active = connectionService.resolveActiveLlmConfig(userId);
        Map<String, Object> llmCfg = toLlmPayload(active);

        AiConcurrencyLockService.LockHandle lockHandle = lockService != null ? lockService.tryAcquire(userId, taskLabel) : null;
        AiDailyBudgetService.BudgetReservation reservation = null;
        String dayKey = budgetService != null ? budgetService.currentDbDayKey() : "";
        try {
            if (budgetService != null && connectionRepository != null) {
                ConnectionRepository.GuardSettingsRow guardSettings = connectionRepository.getOrCreateGuardSettings(userId);
                BigDecimal dbTodaySpent = connectionRepository.getTodaySpentCny(userId, dayKey);
                reservation = budgetService.preDeduct(userId, guardSettings.dailyLimitCny(), dbTodaySpent);
            }
            Map<String, Object> response = runner.run(llmCfg, traceId);
            BigDecimal actualCny = persistVideoUsageRecords(
                    userId,
                    reservation != null ? reservation.dbDayKey() : dayKey,
                    active,
                    taskLabel,
                    traceId,
                    response.get("usageRecords") instanceof List<?> l ? (List<Map<String, Object>>) l : List.of()
            );
            if (reservation != null) {
                budgetService.settle(reservation, actualCny);
                reservation = null;
            }
            return response;
        } catch (PythonWorkflowException ex) {
            BigDecimal actualCny = persistVideoUsageRecords(
                    userId,
                    reservation != null ? reservation.dbDayKey() : dayKey,
                    active,
                    taskLabel,
                    traceId,
                    ex.getUsageRecords()
            );
            if (reservation != null) {
                budgetService.settle(reservation, actualCny);
                reservation = null;
            }
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        } catch (RuntimeException ex) {
            if (reservation != null) {
                budgetService.settle(reservation, BigDecimal.ZERO);
            }
            throw ex;
        } finally {
            if (lockService != null && lockHandle != null) {
                lockService.release(lockHandle);
            }
        }
    }

    private BigDecimal persistVideoUsageRecords(
            long userId,
            String dayKey,
            ConnectionService.ResolvedLlmConfig active,
            String defaultLabel,
            String traceId,
            List<Map<String, Object>> records
    ) {
        if (connectionRepository == null || records == null || records.isEmpty()) {
            return BigDecimal.ZERO;
        }
        BigDecimal total = BigDecimal.ZERO;
        for (Map<String, Object> rec : records) {
            if (rec == null) continue;
            String id = rec.get("requestId") instanceof String s && !s.isBlank() ? s : UUID.randomUUID().toString();
            String provider = rec.get("provider") instanceof String s && !s.isBlank() ? s : active.providerId();
            String model = rec.get("model") instanceof String s && !s.isBlank() ? s : active.model();
            String status = "success".equals(rec.get("status")) ? "success" : "failed";
            int pTok = rec.get("promptTokens") instanceof Number n ? Math.max(0, n.intValue()) : 0;
            int cTok = rec.get("completionTokens") instanceof Number n ? Math.max(0, n.intValue()) : 0;
            int tTok = rec.get("totalTokens") instanceof Number n ? Math.max(0, n.intValue()) : (pTok + cTok);
            BigDecimal cny = BigDecimal.ZERO;
            if (rec.get("estimatedCny") instanceof Number n) {
                cny = BigDecimal.valueOf(n.doubleValue()).max(BigDecimal.ZERO).setScale(6, RoundingMode.HALF_UP);
            }
            String err = rec.get("errorMessage") instanceof String s ? s : null;
            String label = rec.get("taskLabel") instanceof String s && !s.isBlank() ? s : defaultLabel;
            Integer latency = rec.get("latencyMs") instanceof Number n ? n.intValue() : null;
            connectionRepository.insertUsageLog(
                    userId, id, dayKey, provider, model, status, pTok, cTok, tTok, cny, err, label, traceId, null, latency
            );
            if ("success".equals(status) && cny.signum() > 0) {
                total = total.add(cny);
            }
        }
        return total;
    }

    private boolean verifyInternalToken(String provided) {
        String expected = properties.internalToken();
        if (provided == null || expected == null || provided.isBlank()) return false;
        return MessageDigest.isEqual(
                provided.getBytes(StandardCharsets.UTF_8),
                expected.getBytes(StandardCharsets.UTF_8)
        );
    }

    private static String stringVal(Object v) {
        return v == null ? "" : String.valueOf(v);
    }

    private static String currentTraceId() {
        String id = MDC.get("traceId");
        return (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
    }
}
