package com.ordo.modules.item.entity;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableName;
import com.baomidou.mybatisplus.annotation.Version;
import com.ordo.common.PostgresJsonbTypeHandler;

import java.time.OffsetDateTime;

@TableName(value = "items", autoResultMap = true)
public class ItemEntity {

    @TableField("user_id")
    private Long userId;

    @TableField("id")
    private String id;

    @TableField("title")
    private String title;

    @TableField("angle")
    private String angle;

    @TableField("reason")
    private String reason;

    @TableField("estimated_minutes")
    private Integer estimatedMinutes;

    @TableField("status")
    private String status;

    @TableField("body")
    private String body;

    @Version
    @TableField("revision")
    private Integer revision;

    @TableField(value = "review_json", typeHandler = PostgresJsonbTypeHandler.class, updateStrategy = FieldStrategy.ALWAYS)
    private String reviewJson;

    @TableField(value = "ai_json", typeHandler = PostgresJsonbTypeHandler.class, updateStrategy = FieldStrategy.ALWAYS)
    private String aiJson;

    @TableField(value = "versions_json", typeHandler = PostgresJsonbTypeHandler.class, updateStrategy = FieldStrategy.ALWAYS)
    private String versionsJson;

    @TableField(value = "published_url", updateStrategy = FieldStrategy.ALWAYS)
    private String publishedUrl;

    @TableField(value = "published_at", updateStrategy = FieldStrategy.ALWAYS)
    private OffsetDateTime publishedAt;

    @TableField(value = "published_title", updateStrategy = FieldStrategy.ALWAYS)
    private String publishedTitle;

    @TableField(value = "metrics_json", typeHandler = PostgresJsonbTypeHandler.class, updateStrategy = FieldStrategy.ALWAYS)
    private String metricsJson;

    @TableField("external_record")
    private Boolean externalRecord;

    @TableField(value = "note_format", updateStrategy = FieldStrategy.ALWAYS)
    private String noteFormat;

    @TableField("archived")
    private Boolean archived;

    @TableField("created_at")
    private OffsetDateTime createdAt;

    @TableField("updated_at")
    private OffsetDateTime updatedAt;

    public Long getUserId() {
        return userId;
    }

    public void setUserId(Long userId) {
        this.userId = userId;
    }

    public String getId() {
        return id;
    }

    public void setId(String id) {
        this.id = id;
    }

    public String getTitle() {
        return title;
    }

    public void setTitle(String title) {
        this.title = title;
    }

    public String getAngle() {
        return angle;
    }

    public void setAngle(String angle) {
        this.angle = angle;
    }

    public String getReason() {
        return reason;
    }

    public void setReason(String reason) {
        this.reason = reason;
    }

    public Integer getEstimatedMinutes() {
        return estimatedMinutes;
    }

    public void setEstimatedMinutes(Integer estimatedMinutes) {
        this.estimatedMinutes = estimatedMinutes;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public String getBody() {
        return body;
    }

    public void setBody(String body) {
        this.body = body;
    }

    public Integer getRevision() {
        return revision;
    }

    public void setRevision(Integer revision) {
        this.revision = revision;
    }

    public String getReviewJson() {
        return reviewJson;
    }

    public void setReviewJson(String reviewJson) {
        this.reviewJson = reviewJson;
    }

    public String getAiJson() {
        return aiJson;
    }

    public void setAiJson(String aiJson) {
        this.aiJson = aiJson;
    }

    public String getVersionsJson() {
        return versionsJson;
    }

    public void setVersionsJson(String versionsJson) {
        this.versionsJson = versionsJson;
    }

    public String getPublishedUrl() {
        return publishedUrl;
    }

    public void setPublishedUrl(String publishedUrl) {
        this.publishedUrl = publishedUrl;
    }

    public OffsetDateTime getPublishedAt() {
        return publishedAt;
    }

    public void setPublishedAt(OffsetDateTime publishedAt) {
        this.publishedAt = publishedAt;
    }

    public String getPublishedTitle() {
        return publishedTitle;
    }

    public void setPublishedTitle(String publishedTitle) {
        this.publishedTitle = publishedTitle;
    }

    public String getMetricsJson() {
        return metricsJson;
    }

    public void setMetricsJson(String metricsJson) {
        this.metricsJson = metricsJson;
    }

    public Boolean getExternalRecord() {
        return externalRecord;
    }

    public void setExternalRecord(Boolean externalRecord) {
        this.externalRecord = externalRecord;
    }

    public String getNoteFormat() {
        return noteFormat;
    }

    public void setNoteFormat(String noteFormat) {
        this.noteFormat = noteFormat;
    }

    public Boolean getArchived() {
        return archived;
    }

    public void setArchived(Boolean archived) {
        this.archived = archived;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(OffsetDateTime createdAt) {
        this.createdAt = createdAt;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public void setUpdatedAt(OffsetDateTime updatedAt) {
        this.updatedAt = updatedAt;
    }
}
