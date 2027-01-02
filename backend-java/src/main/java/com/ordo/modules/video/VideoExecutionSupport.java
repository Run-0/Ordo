package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.ai.service.AiUsageSupport;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Shared execution facade for video studio services:
 * domain constants, LLM/VLM guardrails (Redisson lock, Redis Lua daily budget, unified usage persistence),
 * style/parameter resolution, and delegation to {@link VideoJobRuntime} and {@link VideoMediaSigner}.
 */
@Component
public class VideoExecutionSupport {

    static final Set<String> VALID_KNOWLEDGE_MODES = Set.of("NONE", "KB");
    static final Set<String> VALID_AUDIO_MODES = Set.of("beat_sync", "cinema_sfx", "narrated", "silent");
    static final Set<String> VALID_ASPECT_RATIOS = Set.of("16:9", "9:16");
    static final Set<String> VALID_WORLD_PRESETS = Set.of("nocturne", "fable");
    static final Set<String> VALID_CONTENT_TRACKS = Set.of("auto", "business_data", "tech_architecture", "thinking_cards");
    static final Set<String> VALID_VISUAL_MODES = Set.of(
            "auto", "simulation_stage", "architecture_flow", "geometry_proof", "anatomy_exploded",
            "editorial_infographic", "strategy_matrix", "precision_blueprint", "radial_data_sculpt", "timeline_journey",
            "archival_dossier", "spatial_map_trace", "editorial_spread", "cinematic_chapter", "kinetic_typo",
            "quote_spotlight", "poetic_atmosphere", "optical_light_field", "code_terminal", "ui_mockup"
    );
    static final Set<String> VALID_SCENE_STATUSES = Set.of(
            "DRAFT", "TIMING_READY", "CODE_READY", "QC_WARN", "QC_FAILED", "RENDERED"
    );
    static final Set<Integer> PHASE12_ALLOWED_FPS = Set.of(30, 60);
    static final Set<Integer> VALID_TARGET_DURATIONS = Set.of(0, 30, 60, 120, 180);
    static final int MAX_SCENE_COUNT = 10;

    private final VideoRepository repository;
    private final OrdoProperties properties;
    private final VideoJobRuntime jobRuntime;
    private final VideoMediaSigner mediaSigner;

    private ConnectionService connectionService;
    private ConnectionRepository connectionRepository;
    private AiConcurrencyLockService lockService;
    private AiDailyBudgetService budgetService;

    @Autowired
    public VideoExecutionSupport(
            VideoRepository repository,
            OrdoProperties properties,
            VideoJobRuntime jobRuntime,
            VideoMediaSigner mediaSigner
    ) {
        this.repository = repository;
        this.properties = properties;
        this.jobRuntime = jobRuntime;
        this.mediaSigner = mediaSigner;
    }

    /**
     * Standalone constructor for unit tests wiring mocks directly without a Spring context.
     */
    public VideoExecutionSupport(
            VideoRepository repository,
            VideoProgressHub progressHub,
            OrdoProperties properties
    ) {
        this(repository, properties, new VideoJobRuntime(repository, progressHub, properties), new VideoMediaSigner(properties));
    }

    public void shutdownExecutor() {
        jobRuntime.shutdownExecutor();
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

    // ---- Job Runtime Delegation ----

    VideoJobRuntime.RunningVideoJob getActiveJob(String jobId) {
        return jobRuntime.getActiveJob(jobId);
    }

    public Map<String, Object> getJobSnapshot(long userId, String jobId) {
        return jobRuntime.getJobSnapshot(userId, jobId);
    }

    public Map<String, Object> findActiveJob(long userId) {
        return jobRuntime.findActiveJob(userId);
    }

    static String videoJobTaskLabel(String jobType) {
        return VideoJobRuntime.videoJobTaskLabel(jobType);
    }

    public Map<String, Object> handleInternalCallback(String providedToken, String jobId, Map<String, Object> body) {
        return jobRuntime.handleInternalCallback(providedToken, jobId, body);
    }

    public Map<String, Object> cancelJob(long userId, String jobId) {
        return jobRuntime.cancelJob(userId, jobId, lockService);
    }

    boolean cancelRunningVideoJobOnly(long userId, String jobId) {
        return jobRuntime.cancelRunningVideoJobOnly(userId, jobId);
    }

    void submitTrackedJob(String jobId, long userId, Runnable task) {
        jobRuntime.submitTrackedJob(jobId, userId, task);
    }

    boolean isJobCancelled(String jobId) {
        return jobRuntime.isJobCancelled(jobId);
    }

    void checkJobNotCancelled(String jobId) {
        jobRuntime.checkJobNotCancelled(jobId);
    }

    boolean isCancelledException(Throwable ex) {
        return jobRuntime.isCancelledException(ex);
    }

    void markJobCancelled(String jobId, Map<String, Object> data) {
        jobRuntime.markJobCancelled(jobId, data);
    }

    void emitProgress(String jobId, String status, int progress, String message, Map<String, Object> data) {
        jobRuntime.emitProgress(jobId, status, progress, message, data);
    }

    // ---- Media Signing Delegation ----

    public Path resolveAuthorizedMediaFile(long userId, String relativeKey) {
        return mediaSigner.resolveAuthorizedMediaFile(userId, relativeKey);
    }

    public Path resolveMediaFileWithAuthOrSignature(Long authenticatedUserId, String relativeKey, Long exp, String sig) {
        return mediaSigner.resolveMediaFileWithAuthOrSignature(authenticatedUserId, relativeKey, exp, sig);
    }

    public String signMediaUrl(String rawUrl) {
        return mediaSigner.signMediaUrl(rawUrl);
    }

    Path resolveMediaRoot() {
        return mediaSigner.resolveMediaRoot();
    }

    Map<String, Object> signStyleUrls(Map<String, Object> style) {
        return mediaSigner.signStyleUrls(style);
    }

    Map<String, Object> signProjectUrls(Map<String, Object> project) {
        return mediaSigner.signProjectUrls(project);
    }

    Map<String, Object> signSceneUrls(Map<String, Object> scene) {
        return mediaSigner.signSceneUrls(scene);
    }

    // ---- Style & LLM/VLM Guardrails ----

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
        return AiUsageSupport.buildLlmConfigMap(cred, vlmModel, properties.guard().allowLocalHttp());
    }

    @FunctionalInterface
    interface VideoLlmRunner {
        Map<String, Object> run(Map<String, Object> llmConfig, String traceId);
    }

    static Map<String, String> buildVideoLockMeta(String jobId, String projectId, String sceneId) {
        Map<String, String> meta = new LinkedHashMap<>();
        if (jobId != null && !jobId.isBlank()) meta.put("jobId", jobId.trim());
        if (projectId != null && !projectId.isBlank()) meta.put("projectId", projectId.trim());
        if (sceneId != null && !sceneId.isBlank()) meta.put("sceneId", sceneId.trim());
        return meta;
    }

    Map<String, Object> runWithOptionalLlmGuard(long userId, String taskLabel, boolean useLlm, VideoLlmRunner runner) {
        return runWithOptionalLlmGuard(userId, taskLabel, useLlm, false, Map.of(), null, runner);
    }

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
        Map<String, Object> llmCfg = active != null
                ? AiUsageSupport.buildLlmConfigMap(active, properties.guard().allowLocalHttp())
                : null;

        AiConcurrencyLockService.LockHandle lockHandle = (!lockHeldByBatch && lockService != null)
                ? lockService.tryAcquire(userId, taskLabel, "video", 930L, lockMeta)
                : null;
        if (lockHandle != null && cancelJobId != null && !cancelJobId.isBlank()) {
            lockService.registerCancelHook(lockHandle, () -> jobRuntime.cancelRunningVideoJobOnly(userId, cancelJobId));
        }
        AiDailyBudgetService.BudgetReservation reservation = null;
        String dayKey = budgetService != null ? budgetService.currentDbDayKey() : "";
        try {
            if (budgetService != null && connectionRepository != null) {
                ConnectionRepository.GuardSettingsRow guardSettings = connectionRepository.getOrCreateGuardSettings(userId);
                BigDecimal dbTodaySpent = connectionRepository.getTodaySpentCny(userId, dayKey);
                reservation = budgetService.preDeductForDay(userId, guardSettings.dailyLimitCny(), dayKey, dbTodaySpent);
            }
            Map<String, Object> response = runner.run(llmCfg, traceId);
            BigDecimal actualCny = AiUsageSupport.persistAndSumUsage(
                    connectionRepository,
                    userId,
                    reservation != null ? reservation.dbDayKey() : dayKey,
                    active,
                    "vlm",
                    "vlm",
                    taskLabel,
                    traceId,
                    AiUsageSupport.extractUsageRecords(response)
            );
            if (reservation != null) {
                budgetService.settle(reservation, actualCny);
                reservation = null;
            }
            return response;
        } catch (PythonWorkflowException ex) {
            BigDecimal actualCny = AiUsageSupport.persistAndSumUsage(
                    connectionRepository,
                    userId,
                    reservation != null ? reservation.dbDayKey() : dayKey,
                    active,
                    "vlm",
                    "vlm",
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

    // ---- Shared Parameter & Text Helpers ----

    static String resolveVisualMode(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("visualMode") != null) {
            String candidate = stringVal(body.get("visualMode")).trim().toLowerCase();
            if (VALID_VISUAL_MODES.contains(candidate)) return candidate;
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            String stored = stringVal(fb.get("visualMode")).trim().toLowerCase();
            if (VALID_VISUAL_MODES.contains(stored)) return stored;
        }
        return "auto";
    }

    static int resolveTargetDurationSec(Map<String, Object> body, Map<String, Object> project) {
        if (body != null && body.get("targetDurationSec") != null) {
            Integer parsed = parseIntOrNull(body.get("targetDurationSec"));
            if (parsed != null && VALID_TARGET_DURATIONS.contains(parsed)) return parsed;
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb && fb.get("targetDurationSec") != null) {
            Integer stored = parseIntOrNull(fb.get("targetDurationSec"));
            if (stored != null && VALID_TARGET_DURATIONS.contains(stored)) return stored;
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
            if (VALID_CONTENT_TRACKS.contains(candidate)) return candidate;
        }
        if (project != null && project.get("factBundle") instanceof Map<?, ?> fb) {
            String stored = stringVal(fb.get("contentTrack")).trim().toLowerCase();
            if (VALID_CONTENT_TRACKS.contains(stored)) return stored;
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
        return AiUsageSupport.currentTraceId();
    }
}
