package com.ordo.modules.video;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@Repository
public class VideoRepository {

    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private static final TypeReference<List<Object>> LIST_TYPE = new TypeReference<>() {};

    private final JdbcTemplate jdbcTemplate;
    private final ObjectMapper objectMapper;

    public VideoRepository(JdbcTemplate jdbcTemplate, ObjectMapper objectMapper) {
        this.jdbcTemplate = jdbcTemplate;
        this.objectMapper = objectMapper;
    }

    public int countKnowledgeSources(long userId) {
        Integer n = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM sources WHERE user_id = ? AND kind IN ('user', 'knowledge') AND COALESCE(source_type, '') <> 'published'",
                Integer.class,
                userId
        );
        return n != null ? n : 0;
    }

    public List<Map<String, Object>> listStyles(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, slug, name, description, visibility, source_type,
                       raw_input, compiled_style_markdown,
                       adapt_notes_json::text AS adapt_notes_text,
                       meta_json::text AS meta_text,
                       created_at, updated_at
                FROM video_styles
                WHERE user_id IS NULL OR user_id = ?
                ORDER BY CASE WHEN user_id IS NULL THEN 0 ELSE 1 END, updated_at DESC
                """,
                (rs, rowNum) -> mapStyleRow(rs),
                userId
        );
    }

    public Optional<Map<String, Object>> findStyleAccessible(long userId, String styleId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, user_id, slug, name, description, visibility, source_type,
                       raw_input, compiled_style_markdown,
                       adapt_notes_json::text AS adapt_notes_text,
                       meta_json::text AS meta_text,
                       created_at, updated_at
                FROM video_styles
                WHERE id = ? AND (user_id IS NULL OR user_id = ?)
                """,
                (rs, rowNum) -> mapStyleRow(rs),
                styleId,
                userId
        );
        return rows.stream().findFirst();
    }

    public void insertStyle(
            String id,
            long userId,
            String slug,
            String name,
            String description,
            String sourceType,
            String rawInput,
            String compiledMarkdown,
            List<?> adaptNotes,
            Map<String, Object> meta
    ) {
        jdbcTemplate.update(
                """
                INSERT INTO video_styles (
                    id, user_id, slug, name, description, visibility, source_type,
                    raw_input, compiled_style_markdown, adapt_notes_json, meta_json
                ) VALUES (?, ?, ?, ?, ?, 'private', ?, ?, ?, ?::jsonb, ?::jsonb)
                """,
                id,
                userId,
                slug,
                name,
                description,
                sourceType,
                rawInput,
                compiledMarkdown,
                toJson(adaptNotes != null ? adaptNotes : List.of()),
                toJson(meta != null ? meta : Map.of())
        );
    }

    public int updateUserStyle(
            long userId,
            String styleId,
            String name,
            String compiledMarkdown,
            Map<String, Object> meta
    ) {
        return jdbcTemplate.update(
                """
                UPDATE video_styles
                SET name = ?, compiled_style_markdown = ?, meta_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                name,
                compiledMarkdown,
                toJson(meta != null ? meta : Map.of()),
                styleId,
                userId
        );
    }

    public int updateStylePreviewMeta(long userId, String styleId, Map<String, Object> meta) {
        return jdbcTemplate.update(
                """
                UPDATE video_styles
                SET meta_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                toJson(meta != null ? meta : Map.of()),
                styleId,
                userId
        );
    }

    public int deleteUserStyle(long userId, String styleId) {
        return jdbcTemplate.update(
                "DELETE FROM video_styles WHERE id = ? AND user_id = ?",
                styleId,
                userId
        );
    }

    public List<Map<String, Object>> listUserBgms(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, name, file_path, media_url, bpm, beat_offset_ms, duration_ms, created_at
                FROM video_bgms
                WHERE user_id = ?
                ORDER BY created_at DESC
                """,
                (rs, rowNum) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getString("id"));
                    m.put("userId", rs.getLong("user_id"));
                    m.put("name", rs.getString("name"));
                    m.put("filePath", rs.getString("file_path"));
                    m.put("mediaUrl", rs.getString("media_url"));
                    m.put("bpm", rs.getInt("bpm"));
                    m.put("beatOffsetMs", rs.getInt("beat_offset_ms"));
                    m.put("durationMs", rs.getInt("duration_ms"));
                    m.put("sourceType", "uploaded");
                    m.put("createdAt", toIso(rs.getTimestamp("created_at")));
                    return m;
                },
                userId
        );
    }

    public Optional<Map<String, Object>> findUserBgm(long userId, String bgmId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, user_id, name, file_path, media_url, bpm, beat_offset_ms, duration_ms, created_at
                FROM video_bgms
                WHERE id = ? AND user_id = ?
                """,
                (rs, rowNum) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getString("id"));
                    m.put("userId", rs.getLong("user_id"));
                    m.put("name", rs.getString("name"));
                    m.put("filePath", rs.getString("file_path"));
                    m.put("mediaUrl", rs.getString("media_url"));
                    m.put("bpm", rs.getInt("bpm"));
                    m.put("beatOffsetMs", rs.getInt("beat_offset_ms"));
                    m.put("durationMs", rs.getInt("duration_ms"));
                    m.put("sourceType", "uploaded");
                    m.put("createdAt", toIso(rs.getTimestamp("created_at")));
                    return m;
                },
                bgmId,
                userId
        );
        return rows.stream().findFirst();
    }

    public void insertUserBgm(
            String id,
            long userId,
            String name,
            String filePath,
            String mediaUrl,
            int bpm,
            int beatOffsetMs,
            int durationMs
    ) {
        jdbcTemplate.update(
                """
                INSERT INTO video_bgms (id, user_id, name, file_path, media_url, bpm, beat_offset_ms, duration_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                id,
                userId,
                name,
                filePath,
                mediaUrl,
                bpm,
                beatOffsetMs,
                durationMs
        );
    }

    public int deleteUserBgm(long userId, String bgmId) {
        return jdbcTemplate.update(
                "DELETE FROM video_bgms WHERE id = ? AND user_id = ?",
                bgmId,
                userId
        );
    }

    public List<Map<String, Object>> listProjects(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, item_id, title, topic, reference_text, knowledge_mode,
                       style_id, audio_mode, burn_subtitles, target_fps, aspect_ratio,
                       world_preset, concept_metaphors_json::text AS concept_metaphors_text, sample_approved,
                       tts_provider, voice_id, bgm_id, bgm_bpm, bgm_beat_offset_ms,
                       status, fact_bundle_json::text AS fact_bundle_text,
                       preview_video_url, output_video_url, output_srt_url, created_at, updated_at
                FROM video_projects
                WHERE user_id = ?
                ORDER BY updated_at DESC
                LIMIT 50
                """,
                (rs, rowNum) -> mapProjectRow(rs),
                userId
        );
    }

    public Optional<Map<String, Object>> findProject(long userId, String projectId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, user_id, item_id, title, topic, reference_text, knowledge_mode,
                       style_id, audio_mode, burn_subtitles, target_fps, aspect_ratio,
                       world_preset, concept_metaphors_json::text AS concept_metaphors_text, sample_approved,
                       tts_provider, voice_id, bgm_id, bgm_bpm, bgm_beat_offset_ms,
                       status, fact_bundle_json::text AS fact_bundle_text,
                       preview_video_url, output_video_url, output_srt_url, created_at, updated_at
                FROM video_projects
                WHERE id = ? AND user_id = ?
                """,
                (rs, rowNum) -> mapProjectRow(rs),
                projectId,
                userId
        );
        return rows.stream().findFirst();
    }

    public void insertProject(Map<String, Object> p) {
        Object fbObj = p.get("factBundle");
        String factBundleJson = fbObj instanceof Map<?, ?> m ? toJson(m) : "{}";
        jdbcTemplate.update(
                """
                INSERT INTO video_projects (
                    id, user_id, item_id, title, topic, reference_text, knowledge_mode,
                    style_id, audio_mode, burn_subtitles, target_fps, aspect_ratio,
                    world_preset, tts_provider, voice_id, bgm_id, bgm_bpm, bgm_beat_offset_ms,
                    fact_bundle_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::jsonb, 'DRAFT')
                """,
                p.get("id"),
                p.get("userId"),
                p.get("itemId"),
                p.get("title"),
                p.get("topic"),
                p.get("referenceText"),
                p.get("knowledgeMode"),
                p.get("styleId"),
                p.get("audioMode"),
                p.get("burnSubtitles"),
                p.get("targetFps"),
                p.get("aspectRatio"),
                p.getOrDefault("worldPreset", "nocturne"),
                p.get("ttsProvider"),
                p.get("voiceId"),
                p.get("bgmId"),
                p.get("bgmBpm"),
                p.get("bgmBeatOffsetMs"),
                factBundleJson
        );
    }

    public void updateProjectConcepts(
            long userId,
            String projectId,
            String worldPreset,
            List<?> conceptMetaphors,
            Map<String, Object> factBundle,
            String status
    ) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET world_preset = ?, concept_metaphors_json = ?::jsonb, fact_bundle_json = ?::jsonb,
                    sample_approved = FALSE, status = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                worldPreset != null && !worldPreset.isBlank() ? worldPreset : "nocturne",
                toJson(conceptMetaphors != null ? conceptMetaphors : List.of()),
                toJson(factBundle != null ? factBundle : Map.of()),
                status,
                projectId,
                userId
        );
    }

    public void updateProjectSampleApproved(long userId, String projectId, boolean approved) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET sample_approved = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                approved,
                projectId,
                userId
        );
    }

    public void updateProjectFactsAndStatus(long userId, String projectId, Map<String, Object> factBundle, String status) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET fact_bundle_json = ?::jsonb, status = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                toJson(factBundle != null ? factBundle : Map.of()),
                status,
                projectId,
                userId
        );
    }

    public void updateProjectOutput(long userId, String projectId, String outputVideoUrl, String outputSrtUrl, String status) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET output_video_url = ?, output_srt_url = ?, status = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                outputVideoUrl,
                outputSrtUrl,
                status,
                projectId,
                userId
        );
    }

    public void updateProjectPreviewVideo(long userId, String projectId, String previewVideoUrl) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET preview_video_url = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                previewVideoUrl != null ? previewVideoUrl : "",
                projectId,
                userId
        );
    }

    public void updateProjectStyle(long userId, String projectId, String styleId) {
        updateProjectStyle(userId, projectId, styleId, null);
    }

    public void updateProjectStyle(long userId, String projectId, String styleId, String worldPreset) {
        jdbcTemplate.update(
                """
                UPDATE video_projects
                SET style_id = ?, world_preset = COALESCE(NULLIF(?, ''), world_preset), preview_video_url = '', output_video_url = '',
                    status = CASE WHEN status = 'RENDERED' THEN 'STORYBOARD_READY' ELSE status END, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                styleId, worldPreset == null ? "" : worldPreset.trim(), projectId, userId
        );
        jdbcTemplate.update(
                "UPDATE video_scenes SET rendered_clip_url = '', rendered_fps = 0, updated_at = NOW() WHERE project_id = ? AND user_id = ?",
                projectId, userId
        );
    }

    public void updateProjectSettings(
            long userId, String projectId, String audioMode, String bgmId,
            int bgmBpm, int bgmBeatOffsetMs, int targetFps, boolean audioChanged
    ) {
        if (audioChanged) {
            jdbcTemplate.update(
                    """
                    UPDATE video_projects
                    SET audio_mode = ?, bgm_id = ?, bgm_bpm = ?, bgm_beat_offset_ms = ?, target_fps = ?,
                        preview_video_url = '', output_video_url = '',
                        status = CASE WHEN status = 'RENDERED' THEN 'STORYBOARD_READY' ELSE status END, updated_at = NOW()
                    WHERE id = ? AND user_id = ?
                    """,
                    audioMode, bgmId, bgmBpm, bgmBeatOffsetMs, targetFps, projectId, userId
            );
        } else {
            jdbcTemplate.update(
                    "UPDATE video_projects SET target_fps = ?, updated_at = NOW() WHERE id = ? AND user_id = ?",
                    targetFps, projectId, userId
            );
        }
    }

    public void updateProjectVoice(long userId, String projectId, String voiceId) {
        jdbcTemplate.update(
                "UPDATE video_projects SET voice_id = ?, preview_video_url = '', output_video_url = '', updated_at = NOW() WHERE id = ? AND user_id = ?",
                voiceId, projectId, userId
        );
    }

    public void updateSceneSubtitles(long userId, String sceneId, List<?> subtitles) {
        jdbcTemplate.update(
                "UPDATE video_scenes SET subtitles_json = ?::jsonb, updated_at = NOW() WHERE id = ? AND user_id = ?",
                toJson(subtitles != null ? subtitles : List.of()), sceneId, userId
        );
    }

    public int deleteProject(long userId, String projectId) {
        return jdbcTemplate.update("DELETE FROM video_projects WHERE id = ? AND user_id = ?", projectId, userId);
    }

    public void replaceProjectScenes(long userId, String projectId, List<Map<String, Object>> scenes) {
        jdbcTemplate.update("DELETE FROM video_scenes WHERE project_id = ? AND user_id = ?", projectId, userId);
        for (Map<String, Object> s : scenes) {
            jdbcTemplate.update(
                    """
                    INSERT INTO video_scenes (
                        id, project_id, user_id, scene_order, source_type, shot_type, camera_move, draw_mode, step_tag, badge, keyword,
                        narration, visual_intent, transition_hint, citation, fact_verification_tag,
                        evidence_ids_json, subtitles_json, sample_times_json, beat_count, beats_json, audio_url, audio_duration_ms,
                        audio_words_json, status
                    ) VALUES (?, ?, ?, ?, 'code', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::jsonb, ?::jsonb, ?::jsonb, ?, ?::jsonb, ?, ?, ?::jsonb, 'TIMING_READY')
                    """,
                    s.get("id"),
                    projectId,
                    userId,
                    s.get("sceneOrder"),
                    s.getOrDefault("shotType", ""),
                    s.getOrDefault("cameraMove", ""),
                    s.getOrDefault("drawMode", "concrete_action"),
                    s.getOrDefault("stepTag", ""),
                    s.getOrDefault("badge", ""),
                    s.getOrDefault("keyword", ""),
                    s.getOrDefault("narration", ""),
                    s.getOrDefault("visualIntent", ""),
                    s.getOrDefault("transitionHint", ""),
                    s.getOrDefault("citation", ""),
                    s.getOrDefault("factVerificationTag", ""),
                    toJson(s.getOrDefault("evidenceIds", List.of())),
                    toJson(s.getOrDefault("subtitles", List.of())),
                    toJson(s.getOrDefault("sampleTimes", List.of())),
                    s.getOrDefault("beatCount", 8),
                    toJson(s.getOrDefault("beats", List.of())),
                    s.getOrDefault("audioUrl", ""),
                    s.getOrDefault("audioDurationMs", 14000),
                    toJson(s.getOrDefault("audioWords", List.of()))
            );
        }
    }

    public List<Map<String, Object>> listScenes(long userId, String projectId) {
        return jdbcTemplate.query(
                """
                SELECT id, project_id, user_id, scene_order, source_type, shot_type, camera_move, draw_mode, step_tag, badge, keyword,
                       narration, visual_intent, transition_hint, citation, fact_verification_tag,
                       evidence_ids_json::text AS evidence_ids_text,
                       subtitles_json::text AS subtitles_text,
                       sample_times_json::text AS sample_times_text,
                       beat_count, beats_json::text AS beats_text,
                       audio_url, audio_duration_ms, audio_words_json::text AS audio_words_text,
                       code_content, code_version, code_history_json::text AS code_history_text,
                       sfx_events_json::text AS sfx_events_text,
                       qc_report_json::text AS qc_report_text,
                       preview_frames_json::text AS preview_frames_text,
                       contact_sheet_url, blind_contact_sheet_url,
                       preview_clip_url, rendered_clip_url, rendered_fps, status,
                       created_at, updated_at
                FROM video_scenes
                WHERE project_id = ? AND user_id = ?
                ORDER BY scene_order ASC
                """,
                (rs, rowNum) -> mapSceneRow(rs),
                projectId,
                userId
        );
    }

    public Optional<Map<String, Object>> findScene(long userId, String sceneId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, project_id, user_id, scene_order, source_type, shot_type, camera_move, draw_mode, step_tag, badge, keyword,
                       narration, visual_intent, transition_hint, citation, fact_verification_tag,
                       evidence_ids_json::text AS evidence_ids_text,
                       subtitles_json::text AS subtitles_text,
                       sample_times_json::text AS sample_times_text,
                       beat_count, beats_json::text AS beats_text,
                       audio_url, audio_duration_ms, audio_words_json::text AS audio_words_text,
                       code_content, code_version, code_history_json::text AS code_history_text,
                       sfx_events_json::text AS sfx_events_text,
                       qc_report_json::text AS qc_report_text,
                       preview_frames_json::text AS preview_frames_text,
                       contact_sheet_url, blind_contact_sheet_url,
                       preview_clip_url, rendered_clip_url, rendered_fps, status,
                       created_at, updated_at
                FROM video_scenes
                WHERE id = ? AND user_id = ?
                """,
                (rs, rowNum) -> mapSceneRow(rs),
                sceneId,
                userId
        );
        return rows.stream().findFirst();
    }

    public int updateSceneEditableFields(
            long userId,
            String sceneId,
            String badge,
            String keyword,
            String narration,
            String visualIntent,
            String drawMode,
            int beatCount,
            List<?> subtitles,
            List<?> sampleTimes
    ) {
        return jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET badge = ?, keyword = ?, narration = ?, visual_intent = ?, draw_mode = ?, beat_count = ?,
                    subtitles_json = ?::jsonb, sample_times_json = ?::jsonb,
                    rendered_clip_url = '', rendered_fps = 0, status = 'DRAFT', updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                badge,
                keyword,
                narration,
                visualIntent,
                drawMode,
                beatCount,
                toJson(subtitles != null ? subtitles : List.of()),
                toJson(sampleTimes != null ? sampleTimes : List.of()),
                sceneId,
                userId
        );
    }

    public void updateSceneCodeAndPreview(
            long userId,
            String sceneId,
            String codeContent,
            List<?> sfxEvents,
            Map<String, Object> qcReport,
            List<?> previewFrames,
            String contactSheetUrl,
            String blindContactSheetUrl,
            String previewClipUrl,
            String status,
            List<?> codeHistory
    ) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET code_content = ?, code_version = code_version + 1,
                    code_history_json = ?::jsonb,
                    sfx_events_json = ?::jsonb, qc_report_json = ?::jsonb,
                    preview_frames_json = ?::jsonb, contact_sheet_url = ?, blind_contact_sheet_url = ?,
                    preview_clip_url = ?, rendered_clip_url = '', rendered_fps = 0,
                    status = ?, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                codeContent,
                toJson(codeHistory != null ? codeHistory : List.of()),
                toJson(sfxEvents != null ? sfxEvents : List.of()),
                toJson(qcReport != null ? qcReport : Map.of()),
                toJson(previewFrames != null ? previewFrames : List.of()),
                contactSheetUrl != null ? contactSheetUrl : "",
                blindContactSheetUrl != null ? blindContactSheetUrl : "",
                previewClipUrl != null ? previewClipUrl : "",
                status,
                sceneId,
                userId
        );
    }

    public void updateSceneCodeHistory(long userId, String sceneId, List<?> codeHistory) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET code_history_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                toJson(codeHistory != null ? codeHistory : List.of()),
                sceneId,
                userId
        );
    }

    public void updateSceneQcStatus(long userId, String sceneId, String status, Map<String, Object> qcReport) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET status = ?, qc_report_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                status,
                toJson(qcReport != null ? qcReport : Map.of()),
                sceneId,
                userId
        );
    }

    public void updateSceneTiming(
            long userId, String sceneId, int beatCount, List<?> beats,
            String audioUrl, int audioDurationMs, List<?> audioWords, List<?> sampleTimes
    ) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET beat_count = ?, beats_json = ?::jsonb, audio_url = ?, audio_duration_ms = ?,
                    audio_words_json = ?::jsonb, sample_times_json = ?::jsonb,
                    rendered_clip_url = '', rendered_fps = 0, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                beatCount, toJson(beats != null ? beats : List.of()), audioUrl != null ? audioUrl : "",
                audioDurationMs, toJson(audioWords != null ? audioWords : List.of()),
                toJson(sampleTimes != null ? sampleTimes : List.of()), sceneId, userId
        );
    }

    public void updateScenePreviewOnly(
            long userId,
            String sceneId,
            List<?> previewFrames,
            String contactSheetUrl,
            String blindContactSheetUrl,
            String previewClipUrl,
            Map<String, Object> qcReport
    ) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET preview_frames_json = ?::jsonb, contact_sheet_url = ?, blind_contact_sheet_url = ?,
                    preview_clip_url = ?, qc_report_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                toJson(previewFrames != null ? previewFrames : List.of()),
                contactSheetUrl != null ? contactSheetUrl : "",
                blindContactSheetUrl != null ? blindContactSheetUrl : "",
                previewClipUrl != null ? previewClipUrl : "",
                toJson(qcReport != null ? qcReport : Map.of()),
                sceneId,
                userId
        );
    }

    public void updateSceneRenderedClip(long userId, String sceneId, String renderedClipUrl, int renderedFps) {
        jdbcTemplate.update(
                """
                UPDATE video_scenes
                SET rendered_clip_url = ?, rendered_fps = ?, status = 'RENDERED', updated_at = NOW()
                WHERE id = ? AND user_id = ?
                """,
                renderedClipUrl,
                renderedFps,
                sceneId,
                userId
        );
    }

    public void insertJob(String id, long userId, String projectId, String sceneId, String jobType, int fps) {
        jdbcTemplate.update(
                """
                INSERT INTO video_render_jobs (id, user_id, project_id, scene_id, job_type, fps, status, progress)
                VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', 0)
                """,
                id,
                userId,
                projectId,
                sceneId,
                jobType,
                fps
        );
    }

    public void updateJobStatus(String jobId, String status, int progress, String errorMessage, Map<String, Object> result) {
        jdbcTemplate.update(
                """
                UPDATE video_render_jobs
                SET status = ?, progress = ?, error_message = ?, result_json = ?::jsonb, updated_at = NOW()
                WHERE id = ? AND status NOT IN ('CANCELLED', 'DONE', 'FAILED')
                """,
                status,
                Math.max(0, Math.min(100, progress)),
                errorMessage != null ? errorMessage : "",
                toJson(result != null ? result : Map.of()),
                jobId
        );
    }

    public Optional<Map<String, Object>> findJob(long userId, String jobId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, user_id, project_id, scene_id, job_type, fps, status, progress,
                       error_message, result_json::text AS result_text, created_at, updated_at
                FROM video_render_jobs
                WHERE id = ? AND user_id = ?
                """,
                (rs, rowNum) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getString("id"));
                    m.put("userId", rs.getLong("user_id"));
                    m.put("projectId", rs.getString("project_id"));
                    m.put("sceneId", rs.getString("scene_id"));
                    m.put("jobType", rs.getString("job_type"));
                    m.put("fps", rs.getInt("fps"));
                    m.put("status", rs.getString("status"));
                    m.put("progress", rs.getInt("progress"));
                    m.put("errorMessage", rs.getString("error_message"));
                    m.put("result", parseMap(rs.getString("result_text")));
                    m.put("createdAt", toIso(rs.getTimestamp("created_at")));
                    m.put("updatedAt", toIso(rs.getTimestamp("updated_at")));
                    return m;
                },
                jobId,
                userId
        );
        return rows.stream().findFirst();
    }

    private Map<String, Object> mapStyleRow(java.sql.ResultSet rs) throws java.sql.SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        Object uid = rs.getObject("user_id");
        m.put("userId", uid == null ? null : ((Number) uid).longValue());
        m.put("slug", rs.getString("slug"));
        m.put("name", rs.getString("name"));
        m.put("description", rs.getString("description"));
        m.put("visibility", rs.getString("visibility"));
        m.put("sourceType", rs.getString("source_type"));
        m.put("rawInput", rs.getString("raw_input"));
        m.put("compiledStyleMarkdown", rs.getString("compiled_style_markdown"));
        m.put("adaptNotes", parseList(rs.getString("adapt_notes_text")));
        m.put("meta", parseMap(rs.getString("meta_text")));
        m.put("createdAt", toIso(rs.getTimestamp("created_at")));
        m.put("updatedAt", toIso(rs.getTimestamp("updated_at")));
        return m;
    }

    private Map<String, Object> mapProjectRow(java.sql.ResultSet rs) throws java.sql.SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        m.put("userId", rs.getLong("user_id"));
        m.put("itemId", rs.getString("item_id"));
        m.put("title", rs.getString("title"));
        m.put("topic", rs.getString("topic"));
        m.put("referenceText", rs.getString("reference_text"));
        m.put("knowledgeMode", rs.getString("knowledge_mode"));
        m.put("styleId", rs.getString("style_id"));
        m.put("audioMode", rs.getString("audio_mode"));
        m.put("burnSubtitles", rs.getBoolean("burn_subtitles"));
        m.put("targetFps", rs.getInt("target_fps"));
        m.put("aspectRatio", rs.getString("aspect_ratio"));
        m.put("worldPreset", rs.getString("world_preset"));
        m.put("conceptMetaphors", parseList(rs.getString("concept_metaphors_text")));
        m.put("sampleApproved", rs.getBoolean("sample_approved"));
        m.put("ttsProvider", rs.getString("tts_provider"));
        m.put("voiceId", rs.getString("voice_id"));
        m.put("bgmId", rs.getString("bgm_id"));
        m.put("bgmBpm", rs.getInt("bgm_bpm"));
        m.put("bgmBeatOffsetMs", rs.getInt("bgm_beat_offset_ms"));
        m.put("status", rs.getString("status"));
        m.put("factBundle", parseMap(rs.getString("fact_bundle_text")));
        m.put("previewVideoUrl", rs.getString("preview_video_url"));
        m.put("outputVideoUrl", rs.getString("output_video_url"));
        m.put("outputSrtUrl", rs.getString("output_srt_url"));
        m.put("createdAt", toIso(rs.getTimestamp("created_at")));
        m.put("updatedAt", toIso(rs.getTimestamp("updated_at")));
        return m;
    }

    private Map<String, Object> mapSceneRow(java.sql.ResultSet rs) throws java.sql.SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        m.put("projectId", rs.getString("project_id"));
        m.put("userId", rs.getLong("user_id"));
        m.put("sceneOrder", rs.getInt("scene_order"));
        m.put("sourceType", rs.getString("source_type"));
        m.put("shotType", rs.getString("shot_type"));
        m.put("cameraMove", rs.getString("camera_move"));
        m.put("drawMode", rs.getString("draw_mode"));
        m.put("stepTag", rs.getString("step_tag"));
        m.put("badge", rs.getString("badge"));
        m.put("keyword", rs.getString("keyword"));
        m.put("narration", rs.getString("narration"));
        m.put("visualIntent", rs.getString("visual_intent"));
        m.put("transitionHint", rs.getString("transition_hint"));
        m.put("citation", rs.getString("citation"));
        m.put("factVerificationTag", rs.getString("fact_verification_tag"));
        m.put("evidenceIds", parseList(rs.getString("evidence_ids_text")));
        m.put("subtitles", parseList(rs.getString("subtitles_text")));
        m.put("sampleTimes", parseList(rs.getString("sample_times_text")));
        m.put("beatCount", rs.getInt("beat_count"));
        m.put("beats", parseList(rs.getString("beats_text")));
        m.put("audioUrl", rs.getString("audio_url"));
        m.put("audioDurationMs", rs.getInt("audio_duration_ms"));
        m.put("durationSec", rs.getInt("audio_duration_ms") / 1000.0);
        m.put("audioWords", parseList(rs.getString("audio_words_text")));
        m.put("codeContent", rs.getString("code_content"));
        m.put("codeVersion", rs.getInt("code_version"));
        m.put("codeHistory", parseList(rs.getString("code_history_text")));
        m.put("sfxEvents", parseList(rs.getString("sfx_events_text")));
        m.put("qcReport", parseMap(rs.getString("qc_report_text")));
        m.put("previewFrames", parseList(rs.getString("preview_frames_text")));
        m.put("contactSheetUrl", rs.getString("contact_sheet_url"));
        m.put("blindContactSheetUrl", rs.getString("blind_contact_sheet_url"));
        m.put("previewClipUrl", rs.getString("preview_clip_url"));
        m.put("renderedClipUrl", rs.getString("rendered_clip_url"));
        m.put("renderedFps", rs.getInt("rendered_fps"));
        m.put("status", rs.getString("status"));
        m.put("createdAt", toIso(rs.getTimestamp("created_at")));
        m.put("updatedAt", toIso(rs.getTimestamp("updated_at")));
        return m;
    }

    private String toJson(Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (Exception ex) {
            return "{}";
        }
    }

    private Map<String, Object> parseMap(String text) {
        if (text == null || text.isBlank()) return Map.of();
        try {
            return objectMapper.readValue(text, MAP_TYPE);
        } catch (Exception ex) {
            return Map.of();
        }
    }

    private List<Object> parseList(String text) {
        if (text == null || text.isBlank()) return List.of();
        try {
            return objectMapper.readValue(text, LIST_TYPE);
        } catch (Exception ex) {
            return List.of();
        }
    }

    private static String toIso(Timestamp ts) {
        return ts == null ? Instant.now().toString() : ts.toInstant().toString();
    }
}
