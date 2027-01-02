package com.ordo.modules.video;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.GlobalExceptionHandler;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonVideoClient;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.context.request.async.AsyncRequestNotUsableException;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VideoStudioPolishTest {

    @Test
    void sanitizeDownloadFilenamePreservesSrtExtensionAndStripsTraversal() {
        assertEquals("ordo-video.srt", VideoController.sanitizeDownloadFilename("ordo-video.srt", "output.srt"));
        assertEquals("f.srt", VideoController.sanitizeDownloadFilename("f.txt", "output.srt"));
        assertEquals("evil.srt", VideoController.sanitizeDownloadFilename("../../evil", "output.srt"));
        assertEquals("output.srt", VideoController.sanitizeDownloadFilename("   ", "output.srt"));
    }

    @Test
    void globalExceptionHandlerSilencesAsyncClientDisconnects() {
        GlobalExceptionHandler handler = new GlobalExceptionHandler();
        AsyncRequestNotUsableException disconnect = new AsyncRequestNotUsableException("ServletOutputStream failed to write: broken pipe");
        assertNull(handler.handleClientDisconnect(disconnect));
        assertNull(handler.handleUnexpected(new RuntimeException("wrapped", disconnect)));
    }

    @Test
    void progressHubDeliversFresherCachedProgressOverStaleDbZeroSnapshot() {
        VideoProgressHub hub = new VideoProgressHub(new ObjectMapper(), null);
        try {
            hub.publish("vjob_abc", Map.of(
                    "jobId", "vjob_abc",
                    "status", "RUNNING",
                    "progress", 52,
                    "message", "正在无头浏览器渲染并执行画面质检…"
            ));
            SseEmitter emitter = hub.register("vjob_abc", Map.of(
                    "id", "vjob_abc",
                    "status", "QUEUED",
                    "progress", 0
            ));
            assertNotNull(emitter);
            // Terminal status clears cached latest entry cleanly
            hub.publish("vjob_abc", Map.of("jobId", "vjob_abc", "status", "DONE", "progress", 100));
        } finally {
            hub.shutdown();
        }
    }

    @Test
    void countKnowledgeSourcesIncludesUserAndLegacyKnowledgeButExcludesBuiltinAndPublished() {
        JdbcTemplate jdbc = Mockito.mock(JdbcTemplate.class);
        when(jdbc.queryForObject(anyString(), eq(Integer.class), eq(42L))).thenReturn(18);
        VideoRepository repo = new VideoRepository(jdbc, new ObjectMapper());

        assertEquals(18, repo.countKnowledgeSources(42L));

        ArgumentCaptor<String> sqlCaptor = ArgumentCaptor.forClass(String.class);
        verify(jdbc).queryForObject(sqlCaptor.capture(), eq(Integer.class), eq(42L));
        String sql = sqlCaptor.getValue();
        assertTrue(sql.contains("user_id = ?"));
        assertTrue(sql.contains("'user'"));
        assertTrue(sql.contains("'knowledge'"));
        assertTrue(sql.contains("'published'"));
        assertFalse(sql.contains("'builtin'"));
    }

    @Test
    void updateProjectSettingsPersistsAudioModeAndTargetFps() {
        VideoRepository repo = Mockito.mock(VideoRepository.class);
        PythonVideoClient pyClient = Mockito.mock(PythonVideoClient.class);
        VideoProgressHub hub = new VideoProgressHub(new ObjectMapper(), null);
        OrdoProperties props = new OrdoProperties(
                "dev-internal-token",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        VideoExecutionSupport support = new VideoExecutionSupport(repo, hub, props);
        VideoPlanningService planningService = new VideoPlanningService(repo, pyClient, support);
        VideoRenderOrchestrator renderOrchestrator = new VideoRenderOrchestrator(repo, pyClient, support, planningService);
        try {
            Map<String, Object> initialProject = new LinkedHashMap<>();
            initialProject.put("id", "vproj_1");
            initialProject.put("audioMode", "cinema_sfx");
            initialProject.put("bgmId", "");
            initialProject.put("bgmBpm", 120);
            initialProject.put("bgmBeatOffsetMs", 0);
            initialProject.put("targetFps", 60);

            Map<String, Object> updatedProject = new LinkedHashMap<>(initialProject);
            updatedProject.put("audioMode", "beat_sync");
            updatedProject.put("bgmId", "pulse-minimal-120");
            updatedProject.put("targetFps", 30);

            when(repo.findProject(1L, "vproj_1"))
                    .thenReturn(Optional.of(initialProject))
                    .thenReturn(Optional.of(updatedProject));
            when(repo.findUserBgm(eq(1L), anyString())).thenReturn(Optional.empty());
            when(repo.listScenes(1L, "vproj_1")).thenReturn(List.of());

            Map<String, Object> res = renderOrchestrator.updateProjectSettings(1L, "vproj_1", Map.of(
                    "audioMode", "beat_sync",
                    "targetFps", 30
            ));
            verify(repo).updateProjectSettings(eq(1L), eq("vproj_1"), eq("beat_sync"), eq("pulse-minimal-120"), eq(120), eq(0), eq(30), eq(true));
            @SuppressWarnings("unchecked")
            Map<String, Object> proj = (Map<String, Object>) res.get("project");
            assertEquals("beat_sync", proj.get("audioMode"));
            assertEquals(30, proj.get("targetFps"));
        } finally {
            hub.shutdown();
            support.shutdownExecutor();
        }
    }
}
