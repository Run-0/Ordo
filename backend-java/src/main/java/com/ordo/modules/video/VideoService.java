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
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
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

    private static final Logger log = LoggerFactory.getLogger(VideoService.class);
    private static final Set<String> VALID_KNOWLEDGE_MODES = Set.of("NONE", "KB");
    private static final Set<String> VALID_AUDIO_MODES = Set.of("cinema_sfx", "beat_sync", "narrated");
    private static final Set<String> VALID_ASPECT_RATIOS = Set.of("16:9", "9:16");
    private static final Set<String> VALID_WORLD_PRESETS = Set.of("nocturne", "fable");
    private static final Set<String> VALID_SCENE_STATUSES = Set.of("DRAFT", "TIMING_READY", "CODE_READY", "QC_WARN", "QC_FAILED", "RENDERED");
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

        String audioMode = stringVal(body.get("audioMode")).isBlank() ? "cinema_sfx" : stringVal(body.get("audioMode")).trim();
        if (!VALID_AUDIO_MODES.contains(audioMode)) {
            throw ApiException.badRequest("audioMode 必须为 cinema_sfx、beat_sync 或 narrated。");
        }

        int targetFps = body.get("targetFps") instanceof Number n ? n.intValue() : 60;
        if (!PHASE12_ALLOWED_FPS.contains(targetFps)) {
            throw ApiException.badRequest("当前阶段仅支持 30fps（预览）或 60fps（发布成片），120fps 将在后续开放。");
        }

        String aspectRatio = stringVal(body.get("aspectRatio")).isBlank() ? "16:9" : stringVal(body.get("aspectRatio")).trim();
        if (!VALID_ASPECT_RATIOS.contains(aspectRatio)) {
            throw ApiException.badRequest("aspectRatio 仅支持 16:9（默认电影横屏）或 9:16（兼容竖屏）。");
        }

        String worldPreset = stringVal(body.get("worldPreset")).isBlank() ? "nocturne" : stringVal(body.get("worldPreset")).trim().toLowerCase();
        if (!VALID_WORLD_PRESETS.contains(worldPreset)) {
            worldPreset = "nocturne";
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
        record.put("worldPreset", worldPreset);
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
    public Map<String, Object> generateConcepts(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));

        String km = body != null && body.get("knowledgeMode") != null
                ? stringVal(body.get("knowledgeMode")).trim().toUpperCase()
                : stringVal(project.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(km)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "生成具象概念必须指定有效 knowledgeMode（NONE/KB）。", "KNOWLEDGE_MODE_REQUIRED");
        }
        if ("KB".equals(km) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "当前工作区知识库资料为 0，请先上传资料或改选独立创作。", "EMPTY_KNOWLEDGE_BASE");
        }

        String worldPreset = stringVal(project.get("worldPreset"));
        Map<String, Object> style = resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("topic", project.get("topic"));
        payload.put("knowledgeMode", km);
        payload.put("referenceText", project.getOrDefault("referenceText", ""));
        payload.put("styleName", stringVal(project.get("styleId")).isBlank() ? "" : stringVal(style.get("name")));
        String requestedPreset = body != null && body.get("worldPreset") != null ? stringVal(body.get("worldPreset")).trim() : "";
        payload.put("worldPreset", requestedPreset.isBlank() ? worldPreset : requestedPreset);

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        Map<String, Object> res = runWithOptionalLlmGuard(userId, "视频具象概念策划", useLlm, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.generateConcepts(payload, traceId);
        });

        String resolvedPreset = stringVal(res.get("worldPreset")).isBlank() ? "nocturne" : stringVal(res.get("worldPreset"));
        List<Object> metaphors = res.get("conceptMetaphors") instanceof List<?> l ? new ArrayList<>(l) : List.of();
        Map<String, Object> factBundle = new LinkedHashMap<>(
                res.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        if (!stringVal(res.get("visualBible")).isBlank()) factBundle.put("visualBible", stringVal(res.get("visualBible")));
        if (!stringVal(res.get("oneLineThesis")).isBlank()) factBundle.put("oneLineThesis", stringVal(res.get("oneLineThesis")));
        if (!stringVal(res.get("ahaMoment")).isBlank()) factBundle.put("ahaMoment", stringVal(res.get("ahaMoment")));

        repository.updateProjectConcepts(userId, projectId, resolvedPreset, metaphors, factBundle, "CONCEPTS_READY");
        return Map.of(
                "ok", true,
                "worldPreset", resolvedPreset,
                "oneLineThesis", stringVal(res.get("oneLineThesis")),
                "ahaMoment", stringVal(res.get("ahaMoment")),
                "visualBible", stringVal(res.get("visualBible")),
                "conceptMetaphors", metaphors,
                "project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
        );
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> updateConcepts(long userId, String projectId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        String worldPreset = stringVal(body.get("worldPreset")).trim().toLowerCase();
        if (!VALID_WORLD_PRESETS.contains(worldPreset)) {
            worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        }
        List<?> metaphors = body.get("conceptMetaphors") instanceof List<?> l
                ? l
                : (project.get("conceptMetaphors") instanceof List<?> old ? old : List.of());
        Map<String, Object> factBundle = new LinkedHashMap<>(
                project.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        if (body.containsKey("visualBible")) {
            factBundle.put("visualBible", stringVal(body.get("visualBible")).trim());
        }
        if (body.containsKey("oneLineThesis")) {
            factBundle.put("oneLineThesis", stringVal(body.get("oneLineThesis")).trim());
        }
        if (body.containsKey("ahaMoment")) {
            factBundle.put("ahaMoment", stringVal(body.get("ahaMoment")).trim());
        }
        repository.updateProjectConcepts(userId, projectId, worldPreset, metaphors, factBundle, "CONCEPTS_READY");
        return Map.of("ok", true, "project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
    }

    public Map<String, Object> approveSample(long userId, String projectId) {
        repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜与第 1 段样片，再确认放行。");
        }
        Map<String, Object> first = scenes.get(0);
        if (stringVal(first.get("previewClipUrl")).isBlank()) {
            throw ApiException.badRequest("第 1 段 30 秒样片尚未生成，请先点击「生成首段样片」。");
        }
        repository.updateProjectSampleApproved(userId, projectId, true);
        return Map.of(
                "ok", true,
                "sampleApproved", true,
                "project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
        );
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

        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = body != null && body.get("worldPreset") != null && !stringVal(body.get("worldPreset")).isBlank()
                ? stringVal(body.get("worldPreset")).trim().toLowerCase()
                : stringVal(project.get("worldPreset"));
        List<?> existingMetaphors = body != null && body.get("conceptMetaphors") instanceof List<?> l
                ? l
                : (project.get("conceptMetaphors") instanceof List<?> old ? old : List.of());
        String existingBible = project.get("factBundle") instanceof Map<?, ?> fb ? stringVal(fb.get("visualBible")) : "";

        Map<String, Object> style = resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("topic", project.get("topic"));
        payload.put("knowledgeMode", km);
        payload.put("audioMode", project.get("audioMode"));
        payload.put("aspectRatio", aspectRatio);
        payload.put("worldPreset", worldPreset);
        payload.put("conceptMetaphors", existingMetaphors);
        payload.put("skipConcepts", body != null && Boolean.TRUE.equals(body.get("skipConcepts")));
        payload.put("visualBible", existingBible);
        payload.put("referenceText", project.getOrDefault("referenceText", ""));
        payload.put("bgmId", project.get("bgmId"));
        payload.put("bgmBpm", project.get("bgmBpm"));
        payload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
        payload.put("voiceId", project.get("voiceId"));
        int defaultCount = "16:9".equals(aspectRatio) ? 3 : 4;
        payload.put("sceneCount", body != null && body.get("sceneCount") instanceof Number n ? n.intValue() : defaultCount);
        payload.put("synthesizeTts", body != null && Boolean.TRUE.equals(body.get("synthesizeTts")));
        payload.put("styleName", stringVal(project.get("styleId")).isBlank() ? "" : stringVal(style.get("name")));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));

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
        if (!stringVal(res.get("oneLineThesis")).isBlank()) {
            factBundle.put("oneLineThesis", stringVal(res.get("oneLineThesis")));
        }
        if (!stringVal(res.get("ahaMoment")).isBlank()) {
            factBundle.put("ahaMoment", stringVal(res.get("ahaMoment")));
        }
        String finalPreset = stringVal(res.get("worldPreset")).isBlank() ? (worldPreset.isBlank() ? "nocturne" : worldPreset) : stringVal(res.get("worldPreset"));
        List<?> finalMetaphors = res.get("conceptMetaphors") instanceof List<?> l && !l.isEmpty() ? l : existingMetaphors;

        repository.updateProjectConcepts(userId, projectId, finalPreset, finalMetaphors, factBundle, "STORYBOARD_READY");
        repository.replaceProjectScenes(userId, projectId, prepared);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("worldPreset", finalPreset);
        out.put("conceptMetaphors", finalMetaphors);
        out.put("factBundle", factBundle);
        out.put("visualBible", visualBible);
        out.put("validationWarnings", res.get("validationWarnings") instanceof List<?> w ? w : List.of());
        out.put("project", signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
        out.put("scenes", repository.listScenes(userId, projectId).stream().map(this::signSceneUrls).toList());
        return out;
    }

    public Map<String, Object> updateScene(long userId, String sceneId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> existing = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String badge = body.containsKey("badge") ? stringVal(body.get("badge")).trim() : stringVal(existing.get("badge"));
        String keyword = body.containsKey("keyword") ? stringVal(body.get("keyword")).trim() : stringVal(existing.get("keyword"));
        String narration = body.containsKey("narration") ? stringVal(body.get("narration")).trim() : stringVal(existing.get("narration"));
        String visualIntent = body.containsKey("visualIntent") ? stringVal(body.get("visualIntent")).trim() : stringVal(existing.get("visualIntent"));
        int oldBeats = existing.get("beatCount") instanceof Number n ? n.intValue() : 8;
        int beatCount = body.get("beatCount") instanceof Number n ? Math.max(4, Math.min(64, n.intValue())) : oldBeats;
        List<?> oldSubtitles = existing.get("subtitles") instanceof List<?> l ? l : List.of();
        List<?> subtitles = body.containsKey("subtitles") && body.get("subtitles") instanceof List<?> l ? l : oldSubtitles;
        List<?> sampleTimes = body.containsKey("sampleTimes") && body.get("sampleTimes") instanceof List<?> l
                ? l
                : (existing.get("sampleTimes") instanceof List<?> old ? old : List.of());

        boolean subtitlesChanged = body.containsKey("subtitles");
        boolean narrationChanged = !narration.equals(stringVal(existing.get("narration")));
        boolean beatsChanged = beatCount != oldBeats;
        repository.updateSceneEditableFields(userId, sceneId, badge, keyword, narration, visualIntent, beatCount, subtitles, sampleTimes);

        final String[] timingWarning = {""};
        String projectId = stringVal(existing.get("projectId"));
        if ((narrationChanged || beatsChanged || subtitlesChanged) && !projectId.isBlank()) {
            repository.findProject(userId, projectId).ifPresent(project -> {
                String audioMode = stringVal(project.get("audioMode"));
                boolean needRefresh = ("narrated".equals(audioMode) && narrationChanged)
                        || ("beat_sync".equals(audioMode) && beatsChanged)
                        || ("cinema_sfx".equals(audioMode) && subtitlesChanged);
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
                    tPayload.put("subtitles", subtitles);
                    Map<String, Object> refreshed = pythonVideoClient.refreshSceneTiming(tPayload, currentTraceId());
                    if (refreshed != null && Boolean.TRUE.equals(refreshed.get("ok"))) {
                        int durMs = refreshed.get("audioDurationMs") instanceof Number n ? n.intValue() : 14000;
                        List<?> beats = refreshed.get("beats") instanceof List<?> l ? l : List.of();
                        List<?> words = refreshed.get("audioWords") instanceof List<?> l ? l : List.of();
                        List<?> newSamples = refreshed.get("sampleTimes") instanceof List<?> l && !l.isEmpty() ? l : sampleTimes;
                        repository.updateSceneTiming(
                                userId,
                                sceneId,
                                beatCount,
                                beats,
                                stringVal(refreshed.get("audioUrl")),
                                durMs,
                                words,
                                newSamples
                        );
                    }
                } catch (Exception ex) {
                    log.warn("refreshSceneTiming failed for scene={} project={}: {}", sceneId, projectId, ex.getMessage());
                    timingWarning[0] = "时轴/关键帧重算暂失败，已保留文案修改（建议稍后重试或重新生成单段预览）。";
                }
            });
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("scene", signSceneUrls(repository.findScene(userId, sceneId).orElseThrow()));
        if (!timingWarning[0].isBlank()) {
            out.put("timingWarning", timingWarning[0]);
        }
        return out;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        if (!async) {
            return generateSceneCodeInternal(userId, sceneId, body, null);
        }

        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        // Validate optional VLM config before creating a job row so invalid input leaves zero orphan jobs
        resolveOptionalVlmPayload(userId, body);

        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        String traceId = currentTraceId();
        Map<String, Object> bodyCopy = body != null ? new LinkedHashMap<>(body) : new LinkedHashMap<>();
        boolean isPartial = !Boolean.FALSE.equals(bodyCopy.get("preserveExistingCode"))
                && !stringVal(bodyCopy.get("instruction")).isBlank()
                && !stringVal(scene.get("codeContent")).isBlank();

        repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_CODE", 30);
        emitProgress(
                jobId,
                "QUEUED",
                5,
                isPartial ? "已创建局部微调任务，正在调用模型修补代码…" : "已创建单段画面生成任务，正在调用模型与渲染预览…",
                Map.of("projectId", projectId, "sceneId", sceneId)
        );
        videoJobExecutor.submit(() -> {
            MDC.put("traceId", traceId);
            try {
                emitProgress(
                        jobId,
                        "RUNNING",
                        15,
                        isPartial ? "正在局部精修代码、执行质检与 30fps 预览编码…" : "正在生成单段动画代码、6 帧拼图与 30fps 预览…",
                        Map.of("projectId", projectId, "sceneId", sceneId)
                );
                Map<String, Object> result = generateSceneCodeInternal(userId, sceneId, bodyCopy, jobId);
                Map<String, Object> updatedScene = result.get("scene") instanceof Map<?, ?> m
                        ? (Map<String, Object>) m
                        : signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
                tryAutoStitchFullPreview(userId, projectId);
                repository.updateJobStatus(jobId, "DONE", 100, "", Map.of("scene", updatedScene));
                emitProgress(
                        jobId,
                        "DONE",
                        100,
                        "单段代码、6 帧拼图与 30fps 预览片已生成",
                        Map.of("projectId", projectId, "sceneId", sceneId, "status", stringVal(updatedScene.get("status")))
                );
            } catch (Exception ex) {
                String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "单段代码生成失败。";
                repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId, "sceneId", sceneId));
            } finally {
                MDC.clear();
            }
        });
        return Map.of("ok", true, "async", true, "jobId", jobId, "sceneId", sceneId);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> rollbackSceneCode(long userId, String sceneId) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        List<Map<String, Object>> history = new ArrayList<>();
        Object rawHist = scene.get("codeHistory");
        if (rawHist instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> m) {
                    history.add((Map<String, Object>) m);
                }
            }
        }
        if (history.isEmpty()) {
            throw ApiException.badRequest("当前段落没有可回退的历史版本。");
        }
        Map<String, Object> snap = history.remove(0);
        String restoredStatus = stringVal(snap.get("status")).trim().toUpperCase();
        String status = VALID_SCENE_STATUSES.contains(restoredStatus) ? restoredStatus : "CODE_READY";
        repository.updateSceneCodeAndPreview(
                userId,
                sceneId,
                stringVal(snap.get("codeContent")),
                snap.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                snap.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of(),
                snap.get("previewFrames") instanceof List<?> l ? l : List.of(),
                stringVal(snap.get("contactSheetUrl")),
                stringVal(snap.get("blindContactSheetUrl")),
                stringVal(snap.get("previewClipUrl")),
                status,
                history
        );
        Map<String, Object> updatedScene = signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        tryAutoStitchFullPreview(userId, projectId);
        return Map.of("ok", true, "scene", updatedScene);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> generateSceneCodeInternal(long userId, String sceneId, Map<String, Object> body, String parentJobId) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));
        // Validate optional VLM config BEFORE creating any job row so invalid input leaves zero orphan jobs
        Map<String, Object> vlmCfg = resolveOptionalVlmPayload(userId, body);

        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        String styleId = stringVal(project.get("styleId")).trim();
        Map<String, Object> style = resolveStyleForProject(userId, styleId, worldPreset);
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

        boolean ownJob = (parentJobId == null || parentJobId.isBlank());
        String jobId = ownJob ? "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12) : parentJobId;
        if (ownJob) {
            repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_CODE", 30);
            emitProgress(jobId, "RUNNING", 15, "正在调用大模型手绘 Canvas 2D 动效代码并执行 Skia 质检…", Map.of("sceneId", sceneId));
        }

        Map<String, Object> sceneBrief = new LinkedHashMap<>();
        sceneBrief.put("id", scene.get("id"));
        sceneBrief.put("sceneOrder", sceneOrder);
        sceneBrief.put("shotType", stringVal(scene.get("shotType")));
        sceneBrief.put("cameraMove", stringVal(scene.get("cameraMove")));
        sceneBrief.put("drawMode", stringVal(scene.get("drawMode")));
        sceneBrief.put("stepTag", stringVal(scene.get("stepTag")).isBlank() ? String.format("PART %02d", sceneOrder) : stringVal(scene.get("stepTag")));
        sceneBrief.put("badge", stringVal(scene.get("badge")));
        sceneBrief.put("keyword", stringVal(scene.get("keyword")));
        sceneBrief.put("narration", stringVal(scene.get("narration")));
        sceneBrief.put("visualIntent", stringVal(scene.get("visualIntent")));
        sceneBrief.put("transitionHint", stringVal(scene.get("transitionHint")));
        sceneBrief.put("durationSec", scene.getOrDefault("durationSec", 14.0));
        sceneBrief.put("beats", scene.getOrDefault("beats", List.of()));
        sceneBrief.put("subtitles", scene.getOrDefault("subtitles", List.of()));
        sceneBrief.put("sampleTimes", scene.getOrDefault("sampleTimes", List.of()));
        sceneBrief.put("audioWords", scene.getOrDefault("audioWords", List.of()));

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("sceneId", sceneId);
        payload.put("sceneIndex", Math.max(0, sceneOrder - 1));
        payload.put("totalScenes", Math.max(1, allScenes.size()));
        payload.put("aspectRatio", aspectRatio);
        payload.put("worldPreset", worldPreset);
        payload.put("conceptMetaphors", project.getOrDefault("conceptMetaphors", List.of()));
        payload.put("visualBible", visualBible);
        payload.put("prevSceneSummary", prevSummary);
        payload.put("scene", sceneBrief);
        payload.put("styleSlug", style.get("slug"));
        payload.put("styleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));
        payload.put("audioMode", project.get("audioMode"));
        payload.put("burnSubtitles", project.get("burnSubtitles"));
        String instruction = body != null ? stringVal(body.get("instruction")).trim() : "";
        boolean preserveExisting = body == null || !Boolean.FALSE.equals(body.get("preserveExistingCode"));
        String existingCode = stringVal(scene.get("codeContent")).trim();

        payload.put("instruction", instruction);
        if (preserveExisting && !instruction.isBlank() && !existingCode.isBlank()) {
            payload.put("existingCode", existingCode);
        }
        if (vlmCfg != null) {
            payload.put("vlmConfig", vlmCfg);
        }

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        try {
            Map<String, Object> res = runWithOptionalLlmGuard(userId, "视频单段代码生成", useLlm, (llmCfg, traceId) -> {
                if (llmCfg != null) payload.put("llmConfig", llmCfg);
                return pythonVideoClient.generateSceneCode(payload, traceId);
            });
            String rawStatus = stringVal(res.get("status")).trim().toUpperCase();
            String status = rawStatus.isBlank()
                    ? "CODE_READY"
                    : (VALID_SCENE_STATUSES.contains(rawStatus) ? rawStatus : "QC_WARN");
            if (!rawStatus.isBlank() && !VALID_SCENE_STATUSES.contains(rawStatus)) {
                log.warn("Unexpected scene status '{}' from Python for scene={}, degrading to QC_WARN", rawStatus, sceneId);
            }
            List<Map<String, Object>> nextHistory = new ArrayList<>();
            if (!existingCode.isBlank()) {
                Map<String, Object> snap = new LinkedHashMap<>();
                snap.put("codeVersion", scene.get("codeVersion"));
                snap.put("codeContent", existingCode);
                snap.put("sfxEvents", scene.getOrDefault("sfxEvents", List.of()));
                snap.put("qcReport", scene.getOrDefault("qcReport", Map.of()));
                snap.put("previewFrames", scene.getOrDefault("previewFrames", List.of()));
                snap.put("contactSheetUrl", stringVal(scene.get("contactSheetUrl")));
                snap.put("blindContactSheetUrl", stringVal(scene.get("blindContactSheetUrl")));
                snap.put("previewClipUrl", stringVal(scene.get("previewClipUrl")));
                snap.put("status", stringVal(scene.get("status")));
                snap.put("instruction", instruction);
                snap.put("savedAt", Instant.now().toString());
                nextHistory.add(snap);
            }
            Object rawHist = scene.get("codeHistory");
            if (rawHist instanceof List<?> oldList) {
                for (Object item : oldList) {
                    if (nextHistory.size() >= 5) break;
                    if (item instanceof Map<?, ?> m) {
                        nextHistory.add((Map<String, Object>) m);
                    }
                }
            }
            repository.updateSceneCodeAndPreview(
                    userId,
                    sceneId,
                    stringVal(res.get("code")),
                    res.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                    res.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of(),
                    res.get("previewFrames") instanceof List<?> l ? l : List.of(),
                    stringVal(res.get("contactSheetUrl")),
                    stringVal(res.get("blindContactSheetUrl")),
                    stringVal(res.get("previewClipUrl")),
                    status,
                    nextHistory
            );
            Map<String, Object> updatedScene = signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
            if (ownJob) {
                tryAutoStitchFullPreview(userId, projectId);
                repository.updateJobStatus(jobId, "DONE", 100, "", Map.of("scene", updatedScene));
                emitProgress(jobId, "DONE", 100, "单段代码、6 帧拼图与 30fps 预览片已生成", Map.of("sceneId", sceneId, "status", status));
            }
            return Map.of("ok", true, "jobId", jobId, "scene", updatedScene);
        } catch (ApiException ex) {
            if (ownJob) {
                repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
                emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of("sceneId", sceneId));
            }
            throw ex;
        }
    }

    public Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再生成画面。");
        }
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        boolean sampleApproved = Boolean.TRUE.equals(project.get("sampleApproved"));
        boolean sampleOnly = body != null && Boolean.TRUE.equals(body.get("sampleOnly"));
        if (!sampleOnly && "16:9".equals(aspectRatio) && !sampleApproved && scenes.size() > 1) {
            throw new ApiException(
                    HttpStatus.CONFLICT,
                    "请先生成并验收第 1 段 30 秒样片，点击「画风满意，生成全片」后再解锁后续段落。",
                    "SAMPLE_APPROVAL_REQUIRED"
            );
        }
        List<Map<String, Object>> targetScenes = sampleOnly ? List.of(scenes.get(0)) : scenes;

        boolean force = body != null && Boolean.TRUE.equals(body.get("force"));
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        String vlmProviderId = body != null ? stringVal(body.get("vlmProviderId")).trim() : "";
        String vlmModel = body != null ? stringVal(body.get("vlmModel")).trim() : "";

        if (async) {
            String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
            String traceId = currentTraceId();
            repository.insertJob(jobId, userId, projectId, sampleOnly ? stringVal(targetScenes.get(0).get("id")) : null, "GENERATE_ALL", 30);
            emitProgress(jobId, "QUEUED", 2, sampleOnly ? "已创建首段 30 秒样片生成任务…" : "已创建全片生成任务，正在排队启动…", Map.of("projectId", projectId));
            videoJobExecutor.submit(() -> {
                MDC.put("traceId", traceId);
                try {
                    runGenerateAllScenesInternal(userId, projectId, targetScenes, force, useLlm, vlmProviderId, vlmModel, sampleOnly, jobId);
                } catch (Exception ex) {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "生成画面失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                    emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                } finally {
                    MDC.clear();
                }
            });
            return Map.of("ok", true, "async", true, "jobId", jobId, "sampleOnly", sampleOnly);
        }

        int generatedCount = runGenerateAllScenesInternal(userId, projectId, targetScenes, force, useLlm, vlmProviderId, vlmModel, sampleOnly, null);
        return Map.of(
                "ok", true,
                "sampleOnly", sampleOnly,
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
            String vlmProviderId,
            String vlmModel,
            boolean sampleOnly,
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
                    String label = sampleOnly
                            ? "正在生成第 1 段 30 秒样片代码、6 帧拼图与预览…"
                            : "正在生成第 " + (i + 1) + "/" + total + " 段代码与 30fps 预览…";
                    emitProgress(jobId, "RUNNING", pct, label, Map.of("sceneId", scId, "currentScene", i + 1, "totalScenes", total));
                }
                Map<String, Object> subBody = new LinkedHashMap<>();
                subBody.put("useLlm", useLlm);
                if (!vlmProviderId.isBlank() && !vlmModel.isBlank()) {
                    subBody.put("vlmProviderId", vlmProviderId);
                    subBody.put("vlmModel", vlmModel);
                }
                generateSceneCodeInternal(userId, scId, subBody, jobId);
                generatedCount++;
                if (jobId != null) {
                    int donePct = 5 + (int) Math.round(((i + 1) / (double) Math.max(1, total)) * 90.0);
                    String doneLabel = "第 " + (i + 1) + "/" + total + " 段代码与 30fps 预览已就绪";
                    repository.updateJobStatus(jobId, "RUNNING", donePct, "", Map.of("completedScene", i + 1, "totalScenes", total));
                    emitProgress(jobId, "RUNNING", donePct, doneLabel, Map.of("sceneId", scId, "completedScene", i + 1, "totalScenes", total));
                }
            } else if (jobId != null) {
                emitProgress(jobId, "RUNNING", pct, "第 " + (i + 1) + "/" + total + " 段命中已有画面缓存", Map.of("sceneId", scId));
            }
        }
        String previewVideoUrl = "";
        if (!sampleOnly) {
            if (jobId != null) {
                repository.updateJobStatus(jobId, "RUNNING", 96, "", Map.of("projectId", projectId));
                emitProgress(jobId, "RUNNING", 96, "正在 1 秒无损瞬拼 30fps 整片预览…", Map.of("projectId", projectId));
            }
            previewVideoUrl = tryAutoStitchFullPreview(userId, projectId);
        }
        if (jobId != null) {
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("generatedCount", generatedCount);
            result.put("totalScenes", total);
            result.put("sampleOnly", sampleOnly);
            result.put("previewVideoUrl", previewVideoUrl);
            repository.updateJobStatus(jobId, "DONE", 100, "", result);
            String doneMsg = sampleOnly
                    ? "第 1 段 30 秒样片与 6 帧拼图已就绪，请验收后放行全片"
                    : "全部 " + total + " 段预览与整片预览已就绪";
            emitProgress(jobId, "DONE", 100, doneMsg, result);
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
        muxPayload.put("worldPreset", project.getOrDefault("worldPreset", "nocturne"));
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
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        Map<String, Object> newStyle = resolveStyleForProject(userId, styleId, worldPreset);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        Map<String, Object> targetScene = null;
        if (!previewSceneId.isBlank()) {
            targetScene = allScenes.stream().filter(s -> previewSceneId.equals(s.get("id"))).findFirst().orElse(null);
        }
        if (targetScene == null) {
            targetScene = allScenes.stream().filter(s -> !stringVal(s.get("codeContent")).isBlank()).findFirst().orElse(null);
        }
        String previewWarning = "";
        if (targetScene != null && !stringVal(targetScene.get("codeContent")).isBlank()) {
            try {
                Map<String, Object> pPayload = new LinkedHashMap<>();
                pPayload.put("userId", userId);
                pPayload.put("projectId", projectId);
                pPayload.put("sceneId", targetScene.get("id"));
                pPayload.put("code", targetScene.get("codeContent"));
                pPayload.put("aspectRatio", aspectRatio);
                pPayload.put("durationSec", targetScene.getOrDefault("durationSec", 14.0));
                pPayload.put("beats", targetScene.getOrDefault("beats", List.of()));
                pPayload.put("sampleTimes", targetScene.getOrDefault("sampleTimes", List.of()));
                pPayload.put("subtitles", targetScene.getOrDefault("subtitles", List.of()));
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
                            stringVal(prevRes.get("contactSheetUrl")),
                            stringVal(prevRes.get("blindContactSheetUrl")),
                            stringVal(prevRes.get("previewClipUrl")),
                            prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                    );
                }
            } catch (Exception ex) {
                log.warn("switchProjectStyle preview re-render failed for project={} scene={}: {}", projectId, targetScene.get("id"), ex.getMessage());
                previewWarning = "新风格已保存，但实时重渲预览失败（可手动点击单段重新预览）。";
            }
        }
        Map<String, Object> detail = new LinkedHashMap<>(getProjectDetail(userId, projectId));
        if (!previewWarning.isBlank()) {
            detail.put("previewWarning", previewWarning);
        }
        return detail;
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
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> style = resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        emitProgress(jobId, "RUNNING", 5, "正在检查各段缓存并启动原生 Skia 渲染…", Map.of("projectId", projectId));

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
                    rPayload.put("aspectRatio", aspectRatio);
                    rPayload.put("durationSec", scene.get("durationSec"));
                    rPayload.put("fps", fps);
                    rPayload.put("beats", scene.getOrDefault("beats", List.of()));
                    rPayload.put("subtitles", scene.getOrDefault("subtitles", List.of()));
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
            muxPayload.put("worldPreset", worldPreset);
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
        if (copy.get("contactSheetUrl") instanceof String s && !s.isBlank()) {
            copy.put("contactSheetUrl", signMediaUrl(s));
        }
        if (copy.get("blindContactSheetUrl") instanceof String s && !s.isBlank()) {
            copy.put("blindContactSheetUrl", signMediaUrl(s));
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
        if (copy.get("codeHistory") instanceof List<?> history) {
            List<Map<String, Object>> metaOnly = new ArrayList<>();
            for (Object item : history) {
                if (item instanceof Map<?, ?> m) {
                    Map<String, Object> entry = new LinkedHashMap<>();
                    entry.put("codeVersion", m.get("codeVersion"));
                    entry.put("instruction", stringVal(m.get("instruction")));
                    entry.put("status", stringVal(m.get("status")));
                    entry.put("savedAt", stringVal(m.get("savedAt")));
                    metaOnly.add(entry);
                }
            }
            copy.put("codeHistory", metaOnly);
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

    private Map<String, Object> resolveStyleForProject(long userId, String styleId, String worldPreset) {
        Map<String, Object> defaultNocturne = Map.of(
                "name", "夜曲暗调电影风",
                "slug", "ordo-swiss-cinema",
                "compiledStyleMarkdown", "",
                "meta", Map.of("bgStops", List.of("#080E1A", "#111C30", "#060A13"), "textPrimary", "#F8FAFC", "textSecondary", "#94A3B8", "accent", "#F59E0B")
        );
        Map<String, Object> defaultFable = Map.of(
                "name", "寓言暖纸科普风",
                "slug", "ordo-paper-explainer",
                "compiledStyleMarkdown", "",
                "meta", Map.of("bgStops", List.of("#FBF8F1", "#F4EDE0", "#EFE6D5"), "textPrimary", "#1C1917", "textSecondary", "#57534E", "accent", "#DC2626")
        );
        Map<String, Object> fallback = "fable".equalsIgnoreCase(worldPreset) ? defaultFable : defaultNocturne;
        if (styleId == null || styleId.isBlank()) {
            return fallback;
        }
        return repository.findStyleAccessible(userId, styleId).orElse(fallback);
    }

    private Map<String, Object> resolveOptionalVlmPayload(long userId, Map<String, Object> body) {
        if (body == null || connectionService == null) return null;
        String vlmProviderId = stringVal(body.get("vlmProviderId")).trim();
        String vlmModel = stringVal(body.get("vlmModel")).trim();
        if (vlmProviderId.isEmpty() || vlmModel.isEmpty()) return null;
        ConnectionService.ResolvedProviderCredential cred = connectionService.resolveProviderCredential(userId, vlmProviderId);
        if (cred == null) {
            throw ApiException.badRequest("所选审片视觉模型所属供应商尚未配置或未通过密钥验证。");
        }
        Map<String, Object> cfg = new LinkedHashMap<>();
        cfg.put("providerId", cred.providerId());
        cfg.put("providerName", cred.providerName());
        cfg.put("baseUrl", cred.baseUrl());
        cfg.put("model", vlmModel);
        cfg.put("apiKey", cred.apiKey() != null ? cred.apiKey() : "");
        cfg.put("allowLocalHttp", properties.guard().allowLocalHttp());
        cfg.put("checkBalance", "DeepSeek".equals(cred.providerId()));
        cfg.put("thinkingMode", cred.thinkingMode() != null ? cred.thinkingMode() : "default");
        cfg.put("thinkingDialect", cred.thinkingDialect() != null ? cred.thinkingDialect() : "none");
        return cfg;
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
        cfg.put("thinkingMode", active.thinkingMode() != null ? active.thinkingMode() : "default");
        cfg.put("thinkingDialect", active.thinkingDialect() != null ? active.thinkingDialect() : "none");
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

        AiConcurrencyLockService.LockHandle lockHandle = lockService != null ? lockService.tryAcquire(userId, taskLabel, 360L) : null;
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
