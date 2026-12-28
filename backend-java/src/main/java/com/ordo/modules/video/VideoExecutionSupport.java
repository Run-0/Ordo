package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.math.BigDecimal;
import java.math.RoundingMode;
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
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Shared execution infrastructure for the video studio services:
 * LLM/VLM guardrails (Redisson concurrency lock, Redis Lua daily budget, 0 retries),
 * background job tracking/cancellation, SSE progress publishing, and HMAC-signed multi-tenant media access.
 */
@Component
public class VideoExecutionSupport {

    private static final Logger log = LoggerFactory.getLogger(VideoExecutionSupport.class);

    static final Set<String> VALID_KNOWLEDGE_MODES = Set.of("NONE", "KB");
    static final Set<String> VALID_AUDIO_MODES = Set.of("beat_sync", "cinema_sfx", "silent");
    static final Set<String> VALID_ASPECT_RATIOS = Set.of("16:9");
    static final Set<String> VALID_WORLD_PRESETS = Set.of("nocturne", "fable");
    static final Set<String> VALID_CONTENT_TRACKS = Set.of("auto", "business_data", "tech_architecture", "thinking_cards");
    static final Set<String> VALID_VISUAL_MODES = Set.of(
            "auto",
            "simulation_stage",
            "architecture_flow",
            "geometry_proof",
            "editorial_infographic",
            "split_comparison",
            "timeline_journey",
            "whiteboard_sketch",
            "kinetic_typo",
            "code_terminal",
            "ui_mockup"
    );
    static final Set<String> VALID_SCENE_STATUSES = Set.of(
            "DRAFT", "TIMING_READY", "CODE_READY", "QC_WARN", "QC_FAILED", "RENDERED"
    );
    static final Set<Integer> PHASE12_ALLOWED_FPS = Set.of(30, 60);
    static final Set<Integer> VALID_TARGET_DURATIONS = Set.of(0, 30, 60, 120, 180);
    static final int MAX_SCENE_COUNT = 10;

    private final VideoRepository repository;
    private final VideoProgressHub progressHub;
    private final OrdoProperties properties;
    private final ConcurrentHashMap<String, RunningVideoJob> activeJobs = new ConcurrentHashMap<>();
    private final ExecutorService videoJobExecutor = Executors.newFixedThreadPool(4, r -> {
        Thread t = new Thread(r, "ordo-video-job");
        t.setDaemon(true);
        return t;
    });

    private ConnectionService connectionService;
    private ConnectionRepository connectionRepository;
    private AiConcurrencyLockService lockService;
    private AiDailyBudgetService budgetService;

    public VideoExecutionSupport(
            VideoRepository repository,
            VideoProgressHub progressHub,
            OrdoProperties properties
    ) {
        this.repository = repository;
        this.progressHub = progressHub;
        this.properties = properties;
    }

    @PreDestroy
    public void shutdownExecutor() {
        videoJobExecutor.shutdownNow();
    }

    @Autowired(required = false)
    public void setConnectionService(ConnectionService connectionService) {
        this.connectionService = connectionService;
    }

    @Autowired(required = false)
    public void setConnectionRepository(ConnectionRepository connectionRepository) {
        this.connectionRepository = connectionRepository;
    }

    @Autowired(required = false)
    public void setLockService(AiConcurrencyLockService lockService) {
        this.lockService = lockService;
    }

    @Autowired(required = false)
    public void setBudgetService(AiDailyBudgetService budgetService) {
        this.budgetService = budgetService;
    }

    ConnectionService getConnectionService() {
        return connectionService;
    }

    AiConcurrencyLockService getLockService() {
        return lockService;
    }

    RunningVideoJob getActiveJob(String jobId) {
        if (jobId == null || jobId.isBlank()) {
            return null;
        }
        return activeJobs.get(jobId);
    }

    public Map<String, Object> getJobSnapshot(long userId, String jobId) {
        return repository.findJob(userId, jobId)
                .orElseThrow(() -> ApiException.notFound("渲染任务不存在。"));
    }

    public Map<String, Object> findActiveJob(long userId) {
        List<Map.Entry<String, RunningVideoJob>> candidates = new ArrayList<>();
        for (Map.Entry<String, RunningVideoJob> entry : activeJobs.entrySet()) {
            RunningVideoJob running = entry.getValue();
            if (running != null && running.userId == userId && !running.cancelled.get()) {
                candidates.add(entry);
            }
        }
        candidates.sort((a, b) -> Long.compare(b.getValue().createdAtMs, a.getValue().createdAtMs));

        Map<String, Object> activeJob = null;
        for (Map.Entry<String, RunningVideoJob> entry : candidates) {
            Optional<Map<String, Object>> snapOpt = repository.findJob(userId, entry.getKey());
            if (snapOpt.isEmpty()) continue;
            Map<String, Object> snap = new LinkedHashMap<>(snapOpt.get());
            String status = stringVal(snap.get("status"));
            if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
                continue;
            }
            snap.put("taskLabel", videoJobTaskLabel(stringVal(snap.get("jobType"))));
            activeJob = snap;
            break;
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("activeJob", activeJob);
        return out;
    }

    static String videoJobTaskLabel(String jobType) {
        return switch (jobType == null ? "" : jobType.trim().toUpperCase()) {
            case "SCENE_CODE" -> "视频单段代码生成";
            case "GENERATE_ALL" -> "视频全片并发生成";
            case "PROP_LIBRARY" -> "视频本片专属道具生成";
            case "PROP_SYNC_SCENES" -> "视频道具同步重绘";
            case "SCENE_VLM_REFINE" -> "视频VLM看图精修";
            case "FINAL_MUX" -> "视频成片导出";
            default -> "视频制作任务";
        };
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
            int idx = 0;
            for (Object item : history) {
                if (item instanceof Map<?, ?> m) {
                    Map<String, Object> entry = new LinkedHashMap<>();
                    entry.put("historyIndex", idx);
                    entry.put("codeVersion", m.get("codeVersion"));
                    entry.put("instruction", stringVal(m.get("instruction")));
                    entry.put("status", stringVal(m.get("status")));
                    entry.put("savedAt", stringVal(m.get("savedAt")));
                    String rawClip = stringVal(m.get("previewClipUrl")).trim();
                    String rawSheet = stringVal(m.get("contactSheetUrl")).trim();
                    String rawBlind = stringVal(m.get("blindContactSheetUrl")).trim();
                    entry.put("hasPreview", !rawClip.isBlank());
                    entry.put("previewClipUrl", rawClip.isBlank() ? "" : signMediaUrl(rawClip));
                    entry.put("contactSheetUrl", rawSheet.isBlank() ? "" : signMediaUrl(rawSheet));
                    entry.put("blindContactSheetUrl", rawBlind.isBlank() ? "" : signMediaUrl(rawBlind));
                    if (m.get("previewFrames") instanceof List<?> histFrames && !histFrames.isEmpty()) {
                        entry.put("previewFrames", histFrames.stream().map(f -> signMediaUrl(stringVal(f))).toList());
                    }
                    if (m.get("qcReport") instanceof Map<?, ?> histQc) {
                        String histPw = stringVal(histQc.get("previewWarning")).trim();
                        if (!histPw.isBlank()) {
                            entry.put("previewWarning", histPw);
                        }
                    }
                    metaOnly.add(entry);
                    idx++;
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

    public Map<String, Object> cancelJob(long userId, String jobId) {
        // Verify job ownership first (strict multi-tenant isolation)
        repository.findJob(userId, jobId)
                .orElseThrow(() -> ApiException.notFound("渲染任务不存在或无权操作。"));
        boolean cancelled = cancelRunningVideoJobOnly(userId, jobId);
        if (lockService != null) {
            boolean lockCancelled = lockService.cancelActiveForUser(userId);
            cancelled = cancelled || lockCancelled;
        }
        return Map.of("ok", true, "jobId", jobId, "cancelled", cancelled);
    }

    boolean cancelRunningVideoJobOnly(long userId, String jobId) {
        if (jobId == null || jobId.isBlank()) {
            return false;
        }
        boolean cancelled = false;
        RunningVideoJob running = activeJobs.get(jobId);
        if (running != null && running.userId == userId) {
            boolean firstCancel = running.cancelled.compareAndSet(false, true);
            if (running.future != null) {
                running.future.cancel(true);
            }
            for (Future<?> cf : running.childFutures) {
                cf.cancel(true);
            }
            cancelled = firstCancel || running.cancelled.get();
        }
        Optional<Map<String, Object>> snapOpt = repository.findJob(userId, jobId);
        if (snapOpt.isPresent()) {
            Map<String, Object> snap = snapOpt.get();
            String currentStatus = stringVal(snap.get("status"));
            if (!"DONE".equals(currentStatus) && !"FAILED".equals(currentStatus) && !"CANCELLED".equals(currentStatus)) {
                markJobCancelled(jobId, Map.of("projectId", stringVal(snap.get("projectId")), "sceneId", stringVal(snap.get("sceneId"))));
                cancelled = true;
            }
        }
        return cancelled;
    }

    void submitTrackedJob(String jobId, long userId, Runnable task) {
        RunningVideoJob tracker = new RunningVideoJob(userId);
        activeJobs.put(jobId, tracker);
        Future<?> future = videoJobExecutor.submit(() -> {
            try {
                task.run();
            } finally {
                activeJobs.remove(jobId, tracker);
            }
        });
        tracker.future = future;
        if (tracker.cancelled.get()) {
            future.cancel(true);
        }
    }

    boolean isJobCancelled(String jobId) {
        if (jobId == null || jobId.isBlank()) return false;
        RunningVideoJob running = activeJobs.get(jobId);
        return running != null && running.cancelled.get();
    }

    void checkJobNotCancelled(String jobId) {
        if (isJobCancelled(jobId) || Thread.currentThread().isInterrupted()) {
            Thread.interrupted();
            throw new ApiException(HttpStatus.REQUEST_TIMEOUT, "已停止生成，原有画面已保留。", "USER_CANCELLED");
        }
    }

    boolean isCancelledException(Throwable ex) {
        Throwable cur = ex;
        while (cur != null) {
            if (cur instanceof ApiException ae && "USER_CANCELLED".equals(ae.getCode())) return true;
            if (cur instanceof PythonWorkflowException pwe && "USER_CANCELLED".equals(pwe.getCode())) return true;
            if (cur instanceof InterruptedException || cur instanceof java.util.concurrent.CancellationException) return true;
            cur = cur.getCause();
        }
        return false;
    }

    void markJobCancelled(String jobId, Map<String, Object> data) {
        if (jobId == null || jobId.isBlank()) return;
        Thread.interrupted();
        Map<String, Object> payload = new LinkedHashMap<>(data != null ? data : Map.of());
        payload.put("cancelled", true);
        try {
            repository.updateJobStatus(jobId, "CANCELLED", 100, "已由用户停止生成，原有画面已保留。", payload);
        } catch (Exception ex) {
            log.warn("Failed to mark job {} cancelled: {}", jobId, ex.getMessage());
        }
        emitProgress(jobId, "CANCELLED", 100, "已停止生成，原有画面已保留。", payload);
    }

    void emitProgress(String jobId, String status, int progress, String message, Map<String, Object> data) {
        if (isJobCancelled(jobId) && !"CANCELLED".equals(status)) return;
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("jobId", jobId);
        payload.put("status", status);
        payload.put("progress", progress);
        payload.put("message", message != null ? message : "");
        payload.put("data", data != null ? data : Map.of());
        progressHub.publish(jobId, payload);
    }

    Map<String, Object> resolveStyleForProject(long userId, String styleId, String worldPreset) {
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

    void bindRecommendedStyleIfAuto(long userId, String projectId, Map<String, Object> project, String recommendedSlug) {
        if (recommendedSlug == null || recommendedSlug.isBlank()) return;
        String currentStyleId = stringVal(project.get("styleId")).trim();
        if (!currentStyleId.isEmpty()) return;
        List<Map<String, Object>> styles = repository.listStyles(userId);
        if (styles == null) return;
        for (Map<String, Object> st : styles) {
            if (recommendedSlug.equalsIgnoreCase(stringVal(st.get("slug")).trim())) {
                String matchedId = stringVal(st.get("id")).trim();
                if (!matchedId.isEmpty()) {
                    String inferredPreset = inferWorldPresetFromStyle(st, stringVal(project.get("worldPreset")));
                    repository.updateProjectStyle(userId, projectId, matchedId, inferredPreset);
                }
                return;
            }
        }
    }

    Map<String, Object> resolveOptionalVlmPayload(long userId, Map<String, Object> body) {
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
        cfg.put("apiProtocol", cred.apiProtocol() != null ? cred.apiProtocol() : "openai_chat");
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
        cfg.put("apiProtocol", active.apiProtocol() != null ? active.apiProtocol() : "openai_chat");
        return cfg;
    }

    @FunctionalInterface
    interface VideoLlmRunner {
        Map<String, Object> run(Map<String, Object> llmConfig, String traceId);
    }

    static Map<String, String> buildVideoLockMeta(String jobId, String projectId, String sceneId) {
        Map<String, String> meta = new LinkedHashMap<>();
        if (jobId != null && !jobId.isBlank()) {
            meta.put("jobId", jobId.trim());
        }
        if (projectId != null && !projectId.isBlank()) {
            meta.put("projectId", projectId.trim());
        }
        if (sceneId != null && !sceneId.isBlank()) {
            meta.put("sceneId", sceneId.trim());
        }
        return meta;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> runWithOptionalLlmGuard(
            long userId,
            String taskLabel,
            boolean useLlm,
            VideoLlmRunner runner
    ) {
        return runWithOptionalLlmGuard(userId, taskLabel, useLlm, false, Map.of(), null, runner);
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> runWithOptionalLlmGuard(
            long userId,
            String taskLabel,
            boolean useLlm,
            boolean lockHeldByBatch,
            Map<String, String> lockMeta,
            String cancelJobId,
            VideoLlmRunner runner
    ) {
        return runWithOptionalLlmGuard(userId, taskLabel, useLlm, false, lockHeldByBatch, lockMeta, cancelJobId, runner);
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> runWithOptionalLlmGuard(
            long userId,
            String taskLabel,
            boolean useLlm,
            boolean hasPaidVlm,
            boolean lockHeldByBatch,
            Map<String, String> lockMeta,
            String cancelJobId,
            VideoLlmRunner runner
    ) {
        String traceId = currentTraceId();
        boolean needsPaidGuard = useLlm || hasPaidVlm;
        if (!needsPaidGuard || connectionService == null) {
            try {
                return runner.run(null, traceId);
            } catch (PythonWorkflowException ex) {
                throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
            }
        }

        // Strict BYOK credential resolution: throws clear 400 if user hasn't connected a verified key
        ConnectionService.ResolvedLlmConfig active = useLlm ? connectionService.resolveActiveLlmConfig(userId) : null;
        Map<String, Object> llmCfg = active != null ? toLlmPayload(active) : null;

        AiConcurrencyLockService.LockHandle lockHandle = (!lockHeldByBatch && lockService != null)
                ? lockService.tryAcquire(userId, taskLabel, "video", 600L, lockMeta)
                : null;
        if (lockHandle != null && cancelJobId != null && !cancelJobId.isBlank()) {
            lockService.registerCancelHook(lockHandle, () -> cancelRunningVideoJobOnly(userId, cancelJobId));
        }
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
            String defaultProvider = active != null ? active.providerId() : "vlm";
            String defaultModel = active != null ? active.model() : "vlm";
            String provider = rec.get("provider") instanceof String s && !s.isBlank() ? s : defaultProvider;
            String model = rec.get("model") instanceof String s && !s.isBlank() ? s : defaultModel;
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

    static String resolveVisualMode(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("visualMode") != null) {
            String candidate = stringVal(body.get("visualMode")).trim().toLowerCase();
            if (VALID_VISUAL_MODES.contains(candidate)) {
                return candidate;
            }
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            String stored = stringVal(fb.get("visualMode")).trim().toLowerCase();
            if (VALID_VISUAL_MODES.contains(stored)) {
                return stored;
            }
        }
        return "auto";
    }

    static int resolveTargetDurationSec(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("targetDurationSec") != null) {
            Integer parsed = parseIntOrNull(body.get("targetDurationSec"));
            if (parsed != null && VALID_TARGET_DURATIONS.contains(parsed)) {
                return parsed;
            }
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb && fb.get("targetDurationSec") != null) {
            Integer stored = parseIntOrNull(fb.get("targetDurationSec"));
            if (stored != null && VALID_TARGET_DURATIONS.contains(stored)) {
                return stored;
            }
        }
        return 0;
    }

    private static Integer parseIntOrNull(Object raw) {
        if (raw instanceof Boolean) return null;
        if (raw instanceof Number n) return n.intValue();
        try {
            return Integer.parseInt(String.valueOf(raw).trim());
        } catch (Exception ex) {
            return null;
        }
    }

    static String resolveContentTrack(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("contentTrack") != null) {
            String candidate = stringVal(body.get("contentTrack")).trim().toLowerCase();
            if (VALID_CONTENT_TRACKS.contains(candidate)) {
                return candidate;
            }
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            String stored = stringVal(fb.get("contentTrack")).trim().toLowerCase();
            if (VALID_CONTENT_TRACKS.contains(stored)) {
                return stored;
            }
        }
        return "auto";
    }

    static String inferWorldPresetFromStyle(Map<String, Object> style, String fallback) {
        if (style != null && style.get("meta") instanceof Map<?, ?> meta) {
            String tone = stringVal(meta.get("tone")).trim().toLowerCase();
            if ("light".equals(tone)) return "fable";
            if ("dark".equals(tone)) return "nocturne";
            if (meta.get("bgStops") instanceof List<?> stops && !stops.isEmpty()) {
                String hex = stringVal(stops.get(0)).trim().replace("#", "");
                if (hex.length() == 6) {
                    try {
                        double lum = (0.2126 * Integer.parseInt(hex.substring(0, 2), 16)
                                + 0.7152 * Integer.parseInt(hex.substring(2, 4), 16)
                                + 0.0722 * Integer.parseInt(hex.substring(4, 6), 16)) / 255.0;
                        return lum > 0.55 ? "fable" : "nocturne";
                    } catch (NumberFormatException ignored) {
                        // ignore malformed hex
                    }
                }
            }
        }
        return VALID_WORLD_PRESETS.contains(fallback) ? fallback : "nocturne";
    }

    static String extractAppliedInstruction(Map<String, Object> scene) {
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> qc) {
            String s = stringVal(qc.get("appliedInstruction")).trim();
            if (!s.isBlank()) return s;
        }
        return "";
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> extractMapList(Object raw) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (raw instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> m) {
                    out.add(new LinkedHashMap<>((Map<String, Object>) m));
                }
            }
        }
        return out;
    }

    static void appendAvoidMetaphors(
            List<String> target,
            List<Map<String, Object>> metaphors,
            String visualBible,
            Set<String> lockedKeys
    ) {
        for (Map<String, Object> m : metaphors) {
            String em = stringVal(m.get("everydayMetaphor")).trim();
            if (em.isBlank() || lockedKeys.contains(em.toLowerCase())) continue;
            String anchor = truncateText(stringVal(m.get("visualAnchor")), 36);
            String label = anchor.isBlank() ? em : (em + "（" + anchor + "）");
            if (!target.contains(label)) target.add(label);
        }
        String vb = truncateText(visualBible, 72);
        if (!vb.isBlank()) {
            String note = "旧视觉主线: " + vb;
            if (!target.contains(note)) target.add(note);
        }
    }

    static String truncateText(String s, int maxLen) {
        String clean = stringVal(s).trim();
        if (clean.length() <= maxLen) return clean;
        return clean.substring(0, maxLen) + "…";
    }

    static String stringVal(Object v) {
        return v == null ? "" : String.valueOf(v);
    }

    static String currentTraceId() {
        String id = MDC.get("traceId");
        return (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
    }

    static final class RunningVideoJob {
        final long userId;
        final long createdAtMs = System.currentTimeMillis();
        final AtomicBoolean cancelled = new AtomicBoolean(false);
        final List<Future<?>> childFutures = new CopyOnWriteArrayList<>();
        volatile Future<?> future;

        RunningVideoJob(long userId) {
            this.userId = userId;
        }
    }
}
