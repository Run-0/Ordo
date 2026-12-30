package com.ordo.modules.video;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.Message;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.listener.PatternTopic;
import org.springframework.data.redis.listener.RedisMessageListenerContainer;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

@Component
public class VideoProgressHub {

    public static final String REDIS_CHANNEL_PREFIX = "ordo:video:job:";
    private static final String ORIGIN_NODE_FIELD = "_originNode";
    private static final long SSE_TIMEOUT_MS = 1_800_000L;
    private static final Logger log = LoggerFactory.getLogger(VideoProgressHub.class);

    private final Map<String, CopyOnWriteArrayList<SseEmitter>> emittersByJob = new ConcurrentHashMap<>();
    private final Map<String, Map<String, Object>> latestByJob = new ConcurrentHashMap<>();
    private final ObjectMapper objectMapper;
    private final StringRedisTemplate redisTemplate;
    private final String nodeId = UUID.randomUUID().toString();
    private final RedisMessageListenerContainer listenerContainer;
    private final ScheduledExecutorService heartbeatExecutor;

    public VideoProgressHub(ObjectMapper objectMapper, StringRedisTemplate redisTemplate) {
        this.objectMapper = objectMapper;
        this.redisTemplate = redisTemplate;
        this.listenerContainer = startRedisSubscriber(redisTemplate);
        this.heartbeatExecutor = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "video-sse-heartbeat");
            t.setDaemon(true);
            return t;
        });
        this.heartbeatExecutor.scheduleAtFixedRate(this::sendHeartbeats, 25, 25, TimeUnit.SECONDS);
    }

    private RedisMessageListenerContainer startRedisSubscriber(StringRedisTemplate template) {
        if (template == null) return null;
        RedisConnectionFactory factory = template.getConnectionFactory();
        if (factory == null) return null;
        try {
            RedisMessageListenerContainer container = new RedisMessageListenerContainer();
            container.setConnectionFactory(factory);
            container.addMessageListener(this::onRedisMessage, new PatternTopic(REDIS_CHANNEL_PREFIX + "*"));
            container.afterPropertiesSet();
            container.start();
            return container;
        } catch (Exception ex) {
            log.warn("VideoProgressHub Redis pub/sub subscriber unavailable, falling back to local SSE only: {}", ex.getMessage());
            return null;
        }
    }

    void onRedisMessage(Message message, byte[] pattern) {
        if (message == null) return;
        try {
            String channel = new String(message.getChannel(), StandardCharsets.UTF_8);
            if (!channel.startsWith(REDIS_CHANNEL_PREFIX)) return;
            String jobId = channel.substring(REDIS_CHANNEL_PREFIX.length());
            if (jobId.isBlank()) return;
            String body = new String(message.getBody(), StandardCharsets.UTF_8);
            Map<String, Object> parsed = objectMapper.readValue(body, new TypeReference<>() {});
            if (parsed == null) return;
            if (nodeId.equals(parsed.get(ORIGIN_NODE_FIELD))) return;
            Map<String, Object> cleaned = new LinkedHashMap<>(parsed);
            cleaned.remove(ORIGIN_NODE_FIELD);
            rememberLatest(jobId, cleaned);
            deliverLocal(jobId, cleaned);
        } catch (Exception ex) {
            log.debug("Ignoring malformed video progress pub/sub message: {}", ex.getMessage());
        }
    }

    @PreDestroy
    public void shutdown() {
        heartbeatExecutor.shutdownNow();
        if (listenerContainer != null) {
            try {
                listenerContainer.stop();
                listenerContainer.destroy();
            } catch (Exception ignored) {
                // Ignore shutdown errors
            }
        }
    }

    private void sendHeartbeats() {
        if (emittersByJob.isEmpty()) return;
        for (Map.Entry<String, CopyOnWriteArrayList<SseEmitter>> entry : emittersByJob.entrySet()) {
            String jobId = entry.getKey();
            for (SseEmitter emitter : entry.getValue()) {
                try {
                    emitter.send(SseEmitter.event().comment("keepalive"));
                } catch (Exception ex) {
                    remove(jobId, emitter);
                }
            }
        }
    }

    public SseEmitter register(String jobId, Map<String, Object> initialSnapshot) {
        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);
        emittersByJob.computeIfAbsent(jobId, k -> new CopyOnWriteArrayList<>()).add(emitter);

        Runnable cleanup = () -> remove(jobId, emitter);
        emitter.onCompletion(cleanup);
        emitter.onTimeout(cleanup);
        emitter.onError(ex -> cleanup.run());

        Map<String, Object> snapshotToSend = resolveInitialSnapshot(jobId, initialSnapshot);
        if (snapshotToSend != null) {
            try {
                emitter.send(SseEmitter.event().name("progress").data(snapshotToSend));
                String status = String.valueOf(snapshotToSend.getOrDefault("status", ""));
                if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
                    emitter.complete();
                }
            } catch (IOException ex) {
                remove(jobId, emitter);
            }
        }
        return emitter;
    }

    private Map<String, Object> resolveInitialSnapshot(String jobId, Map<String, Object> initialSnapshot) {
        Map<String, Object> cached = latestByJob.get(jobId);
        if (initialSnapshot == null) return cached;
        if (cached == null) return initialSnapshot;
        String initStatus = String.valueOf(initialSnapshot.getOrDefault("status", ""));
        if ("DONE".equals(initStatus) || "FAILED".equals(initStatus) || "CANCELLED".equals(initStatus)) {
            latestByJob.remove(jobId);
            return initialSnapshot;
        }
        int initPct = initialSnapshot.get("progress") instanceof Number n ? n.intValue() : 0;
        int cachedPct = cached.get("progress") instanceof Number n ? n.intValue() : 0;
        String initMsg = String.valueOf(initialSnapshot.getOrDefault("message", "")).trim();
        if (cachedPct > initPct || (cachedPct == initPct && initMsg.isEmpty())) {
            return cached;
        }
        return initialSnapshot;
    }

    private void rememberLatest(String jobId, Map<String, Object> payload) {
        if (jobId == null || jobId.isBlank() || payload == null) return;
        String status = String.valueOf(payload.getOrDefault("status", ""));
        if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
            latestByJob.remove(jobId);
            return;
        }
        if (latestByJob.size() > 256) {
            latestByJob.clear();
        }
        latestByJob.put(jobId, new LinkedHashMap<>(payload));
    }

    public void publish(String jobId, Map<String, Object> payload) {
        rememberLatest(jobId, payload);
        deliverLocal(jobId, payload);
        try {
            if (redisTemplate != null) {
                Map<String, Object> envelope = new LinkedHashMap<>(payload);
                envelope.put(ORIGIN_NODE_FIELD, nodeId);
                redisTemplate.convertAndSend(REDIS_CHANNEL_PREFIX + jobId, objectMapper.writeValueAsString(envelope));
            }
        } catch (Exception ignored) {
            // Local SSE delivery remains active even if Redis pub/sub is unavailable in unit tests
        }
    }

    private void deliverLocal(String jobId, Map<String, Object> payload) {
        List<SseEmitter> list = emittersByJob.get(jobId);
        if (list == null || list.isEmpty()) return;

        String status = String.valueOf(payload.getOrDefault("status", ""));
        for (SseEmitter emitter : list) {
            try {
                emitter.send(SseEmitter.event().name("progress").data(payload));
                if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
                    emitter.complete();
                }
            } catch (Exception ex) {
                remove(jobId, emitter);
            }
        }
    }

    private void remove(String jobId, SseEmitter emitter) {
        emittersByJob.computeIfPresent(jobId, (k, list) -> {
            list.remove(emitter);
            return list.isEmpty() ? null : list;
        });
    }
}
