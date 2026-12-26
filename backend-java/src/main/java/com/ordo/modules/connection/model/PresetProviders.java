package com.ordo.modules.connection.model;

import com.ordo.common.ApiException;
import org.springframework.http.HttpStatus;

import java.net.URI;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

public final class PresetProviders {

    public static final String DEFAULT_API = "https://api.deepseek.com";
    public static final String DEFAULT_MODEL = "deepseek-chat";
    public static final String BUILTIN_EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5";
    public static final int BUILTIN_EMBEDDING_DIM = 512;
    public static final double MIN_ACCOUNT_BALANCE_CNY = 0.01;

    public static final String THINKING_DEFAULT = "default";
    public static final String THINKING_OFF = "off";
    public static final String THINKING_ON = "on";
    public static final Set<String> VALID_THINKING_MODES = Set.of(
            THINKING_DEFAULT,
            THINKING_OFF,
            THINKING_ON
    );

    public static final String DIALECT_NONE = "none";
    public static final String DIALECT_DASHSCOPE = "dashscope";
    public static final String DIALECT_DEEPSEEK_OBJECT = "deepseek_object";
    public static final String DIALECT_OPENAI_EFFORT = "openai_effort";
    public static final Set<String> VALID_THINKING_DIALECTS = Set.of(
            DIALECT_NONE,
            DIALECT_DASHSCOPE,
            DIALECT_DEEPSEEK_OBJECT,
            DIALECT_OPENAI_EFFORT
    );

    public static final String PROTOCOL_OPENAI_CHAT = "openai_chat";
    public static final String PROTOCOL_OPENAI_RESPONSES = "openai_responses";
    public static final Set<String> VALID_API_PROTOCOLS = Set.of(
            PROTOCOL_OPENAI_CHAT,
            PROTOCOL_OPENAI_RESPONSES
    );

    private static final Pattern NON_CHAT_MODEL_RE = Pattern.compile(
            "(?:^|[-_.:/])(asr|tts|voiceclone|voicedesign|embedding|rerank|whisper|dall-e|moderation|realtime|audio|speech|video|image)(?:$|[-_.:/])",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern EMBEDDING_MODEL_RE = Pattern.compile(
            "(?:^|[-_.:/])(embedding|embed|bge|m3e|e5|gte|bce|text-embedding|nomic-embed|mxbai-embed)(?:$|[-_.:/])",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern RERANK_MODEL_RE = Pattern.compile(
            "(?:^|[-_.:/])(rerank|reranker)(?:$|[-_.:/])",
            Pattern.CASE_INSENSITIVE
    );

    public static final Map<String, List<String>> RECOMMENDED_EMBEDDING_MODELS = Map.of(
            "Qwen", List.of("text-embedding-v4", "text-embedding-v3"),
            "SiliconFlow", List.of("BAAI/bge-m3", "BAAI/bge-large-zh-v1.5", "Pro/BAAI/bge-m3"),
            "OpenAI", List.of("text-embedding-3-small", "text-embedding-3-large"),
            "Zhipu", List.of("embedding-3", "embedding-2"),
            "Gemini", List.of("gemini-embedding-001", "text-embedding-004"),
            "Ollama", List.of("bge-m3", "nomic-embed-text", "mxbai-embed-large")
    );

    public record Preset(
            String id,
            String name,
            String defaultModel,
            List<String> seedModels,
            String baseUrl,
            String probePath,
            String keyLink,
            boolean noKeyNeeded,
            boolean hiddenInPresets
    ) {
    }

    public static final Map<String, Preset> ALL;

    static {
        Map<String, Preset> m = new LinkedHashMap<>();
        m.put("DeepSeek", new Preset("DeepSeek", "DeepSeek", "deepseek-chat",
                List.of(),
                "https://api.deepseek.com", "/models", "https://platform.deepseek.com/api_keys", false, false));
        m.put("Qwen", new Preset("Qwen", "通义千问 Qwen", "qwen-plus",
                List.of(),
                "https://dashscope.aliyuncs.com/compatible-mode/v1", "/models", "https://bailian.console.aliyun.com/", false, false));
        m.put("Kimi", new Preset("Kimi", "Kimi / 月之暗面", "kimi-latest",
                List.of(),
                "https://api.moonshot.cn/v1", "/models", "https://platform.moonshot.cn/console/api-keys", false, false));
        m.put("Zhipu", new Preset("Zhipu", "智谱 GLM", "glm-4-plus",
                List.of(),
                "https://open.bigmodel.cn/api/paas/v4", "/models", "https://open.bigmodel.cn/", false, false));
        m.put("MiMo", new Preset("MiMo", "小米 MiMo", "mimo-v2.6-flash",
                List.of(),
                "https://api.xiaomimimo.com/v1", "/models", "https://platform.xiaomimimo.com", false, false));
        m.put("SiliconFlow", new Preset("SiliconFlow", "硅基流动 SiliconFlow", "Qwen/Qwen2.5-72B-Instruct",
                List.of(),
                "https://api.siliconflow.cn/v1", "/models", "https://cloud.siliconflow.cn/", false, false));
        m.put("OpenAI", new Preset("OpenAI", "OpenAI", "gpt-4o-mini",
                List.of(),
                "https://api.openai.com/v1", "/models", "https://platform.openai.com/api-keys", false, false));
        m.put("Gemini", new Preset("Gemini", "Google Gemini", "gemini-2.5-flash",
                List.of(),
                "https://generativelanguage.googleapis.com/v1beta/openai", "/models", "https://aistudio.google.com/app/apikey", false, false));
        m.put("Ollama", new Preset("Ollama", "本地 Ollama", "qwen2.5:14b",
                List.of(),
                "http://127.0.0.1:11434/v1", "/models", "", true, false));
        m.put("Custom", new Preset("Custom", "自定义 OpenAI 兼容接口", "default",
                List.of(), "", "/models", "", false, true));
        ALL = Map.copyOf(m);
    }

    private PresetProviders() {
    }

    public static List<String> normalizeModelsList(List<?> rawList) {
        if (rawList == null) return List.of();
        Set<String> seen = new LinkedHashSet<>();
        for (Object item : rawList) {
            if (!(item instanceof String s)) continue;
            String trimmed = s.trim();
            if (trimmed.isEmpty() || trimmed.length() > 120 || trimmed.indexOf('\0') >= 0
                    || trimmed.indexOf('\r') >= 0 || trimmed.indexOf('\n') >= 0) {
                continue;
            }
            seen.add(trimmed);
            if (seen.size() >= 200) break;
        }
        return new ArrayList<>(seen);
    }

    public static List<String> validateModelArrayInput(Object rawObj, String label) {
        if (!(rawObj instanceof List<?> rawList) || rawList.size() > 200) {
            throw new ApiException(HttpStatus.BAD_REQUEST, label + "须为不超过 200 项的数组。");
        }
        Set<String> seen = new LinkedHashSet<>();
        for (Object item : rawList) {
            if (!(item instanceof String s)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, label + "中每一项都必须是有效模型名称。");
            }
            String trimmed = s.trim();
            if (trimmed.isEmpty() || trimmed.length() > 120 || trimmed.indexOf('\0') >= 0
                    || trimmed.indexOf('\r') >= 0 || trimmed.indexOf('\n') >= 0) {
                throw new ApiException(HttpStatus.BAD_REQUEST, label + "中的模型名称长度须为 1 到 120 个字符。");
            }
            seen.add(trimmed);
        }
        return new ArrayList<>(seen);
    }

    public static List<String> filterDefaultChatModels(List<String> catalog) {
        List<String> list = normalizeModelsList(catalog);
        List<String> chatOnly = list.stream()
                .filter(id -> !NON_CHAT_MODEL_RE.matcher(id).find())
                .toList();
        return (!chatOnly.isEmpty() && chatOnly.size() < list.size()) ? new ArrayList<>(chatOnly) : null;
    }

    public static boolean isLikelyEmbeddingModel(String modelId) {
        if (modelId == null || modelId.isBlank()) {
            return false;
        }
        String trimmed = modelId.trim();
        if (RERANK_MODEL_RE.matcher(trimmed).find()) {
            return false;
        }
        return EMBEDDING_MODEL_RE.matcher(trimmed).find();
    }

    public static List<String> filterEmbeddingCandidateModels(String providerId, List<String> catalog) {
        Set<String> out = new LinkedHashSet<>();
        for (String id : normalizeModelsList(catalog)) {
            if (isLikelyEmbeddingModel(id)) {
                out.add(id);
            }
        }
        List<String> recommended = providerId == null ? List.of()
                : RECOMMENDED_EMBEDDING_MODELS.getOrDefault(providerId, List.of());
        out.addAll(recommended);
        return new ArrayList<>(out);
    }

    public static String defaultThinkingModeForPreset(String _providerId) {
        return THINKING_DEFAULT;
    }

    public static String defaultThinkingDialectForPreset(String providerId) {
        if ("Qwen".equals(providerId)) {
            return DIALECT_DASHSCOPE;
        }
        if ("DeepSeek".equals(providerId) || "MiMo".equals(providerId)
                || "Zhipu".equals(providerId) || "Doubao".equals(providerId)) {
            return DIALECT_DEEPSEEK_OBJECT;
        }
        if ("OpenAI".equals(providerId)) {
            return DIALECT_OPENAI_EFFORT;
        }
        return DIALECT_NONE;
    }

    public static String inferThinkingDialect(String providerId, String baseUrl) {
        String byPreset = defaultThinkingDialectForPreset(providerId);
        if (!DIALECT_NONE.equals(byPreset)) {
            return byPreset;
        }
        String raw = baseUrl == null ? "" : baseUrl.trim();
        if (raw.isEmpty()) {
            return DIALECT_NONE;
        }
        String host;
        try {
            URI uri = URI.create(raw);
            host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
        } catch (IllegalArgumentException ex) {
            return DIALECT_NONE;
        }
        if (host.isEmpty()) {
            return DIALECT_NONE;
        }
        if (matchesHost(host, "dashscope.aliyuncs.com")
                || matchesHost(host, "dashscope-intl.aliyuncs.com")
                || matchesHost(host, "maas.aliyuncs.com")) {
            return DIALECT_DASHSCOPE;
        }
        if (matchesHost(host, "api.deepseek.com")
                || host.endsWith(".deepseek.com")
                || matchesHost(host, "volces.com")
                || matchesHost(host, "bigmodel.cn")
                || matchesHost(host, "xiaomimimo.com")) {
            return DIALECT_DEEPSEEK_OBJECT;
        }
        if (matchesHost(host, "api.openai.com")) {
            return DIALECT_OPENAI_EFFORT;
        }
        return DIALECT_NONE;
    }

    private static boolean matchesHost(String host, String domain) {
        return host.equals(domain) || host.endsWith("." + domain);
    }

    public static String normalizeThinkingMode(String raw, String fallback) {
        String safeFallback = (fallback != null && VALID_THINKING_MODES.contains(fallback)) ? fallback : THINKING_DEFAULT;
        if (raw == null || raw.isBlank()) {
            return safeFallback;
        }
        String trimmed = raw.trim();
        return VALID_THINKING_MODES.contains(trimmed) ? trimmed : safeFallback;
    }

    public static String normalizeThinkingDialect(String raw, String fallback) {
        String safeFallback = (fallback != null && VALID_THINKING_DIALECTS.contains(fallback)) ? fallback : DIALECT_NONE;
        if (raw == null || raw.isBlank()) {
            return safeFallback;
        }
        String trimmed = raw.trim();
        return VALID_THINKING_DIALECTS.contains(trimmed) ? trimmed : safeFallback;
    }

    public static String defaultApiProtocolForPreset(String _providerId) {
        return PROTOCOL_OPENAI_CHAT;
    }

    public static String normalizeApiProtocol(String raw, String fallback) {
        String safeFallback = (fallback != null && VALID_API_PROTOCOLS.contains(fallback))
                ? fallback
                : PROTOCOL_OPENAI_CHAT;
        if (raw == null || raw.isBlank()) {
            return safeFallback;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_API_PROTOCOLS.contains(trimmed) ? trimmed : safeFallback;
    }

    public static void validateKeyFormat(String providerId, String apiKey) {
        boolean strictSk = "DeepSeek".equals(providerId) || "OpenAI".equals(providerId);
        String regex = strictSk ? "^sk-[a-zA-Z0-9_-]{20,240}$" : "^[^\\s\\x00]{6,240}$";
        if (apiKey == null || !apiKey.matches(regex)) {
            String msg = "DeepSeek".equals(providerId) ? "请输入完整的 DeepSeek API 密钥。" : "请输入完整的 API 密钥。";
            throw new ApiException(HttpStatus.BAD_REQUEST, msg);
        }
    }
}
