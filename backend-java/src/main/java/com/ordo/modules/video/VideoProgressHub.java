package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

@Component
public class VideoProgressHub {

    public static final String REDIS_CHANNEL_PREFIX = "ordo:video:job:";
    private static final long SSE_TIMEOUT_MS = 1_800_000L;

    private final Map<String, CopyOnWriteArrayList<SseEmitter>> emittersByJob = new ConcurrentHashMap<>();
    private final ObjectMapper objectMapper;
    private final StringRedisTemplate redisTemplate;
    private final ScheduledExecutorService heartbeatExecutor;

    public VideoProgressHub(ObjectMapper objectMapper, StringRedisTemplate redisTemplate) {
        this.objectMapper = objectMapper;
        this.redisTemplate = redisTemplate;
        this.heartbeatExecutor = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "video-sse-heartbeat");
            t.setDaemon(true);
            return t;
        });
        this.heartbeatExecutor.scheduleAtFixedRate(this::sendHeartbeats, 25, 25, TimeUnit.SECONDS);
    }

    @PreDestroy
    public void shutdown() {
        heartbeatExecutor.shutdownNow();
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

        if (initialSnapshot != null) {
            try {
                emitter.send(SseEmitter.event().name("progress").data(initialSnapshot));
                String status = String.valueOf(initialSnapshot.getOrDefault("status", ""));
                if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
                    emitter.complete();
                }
            } catch (IOException ex) {
                remove(jobId, emitter);
            }
        }
        return emitter;
    }

    public void publish(String jobId, Map<String, Object> payload) {
        try {
            if (redisTemplate != null) {
                redisTemplate.convertAndSend(REDIS_CHANNEL_PREFIX + jobId, objectMapper.writeValueAsString(payload));
            }
        } catch (Exception ignored) {
            // Local SSE delivery remains active even if Redis pub/sub is unavailable in unit tests
        }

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
        CopyOnWriteArrayList<SseEmitter> list = emittersByJob.get(jobId);
        if (list != null) {
            list.remove(emitter);
            if (list.isEmpty()) {
                emittersByJob.remove(jobId);
            }
        }
    }
}
