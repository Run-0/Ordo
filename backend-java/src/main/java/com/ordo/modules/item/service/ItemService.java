package com.ordo.modules.item.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.modules.item.mapper.ItemMapper;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;

@Service
public class ItemService {

    private final WorkspaceRepository workspaceRepository;
    private final ItemLocalReviewChecker reviewChecker;
    private final ItemPlanningAndDraftDelegate planningAndDraftDelegate;
    private final ItemReviewAndPublishDelegate reviewAndPublishDelegate;

    public ItemService(
            ItemMapper itemMapper,
            WorkspaceRepository workspaceRepository,
            ObjectMapper objectMapper
    ) {
        this.workspaceRepository = workspaceRepository;
        ItemServiceSupport support = new ItemServiceSupport(itemMapper, objectMapper);
        this.reviewChecker = new ItemLocalReviewChecker();
        this.planningAndDraftDelegate = new ItemPlanningAndDraftDelegate(
                itemMapper, workspaceRepository, objectMapper, support
        );
        this.reviewAndPublishDelegate = new ItemReviewAndPublishDelegate(
                workspaceRepository, support, this.reviewChecker
        );
    }

    public Map<String, Object> calculateTimeBudget(long userId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        return WorkspaceValidation.calculateTimeBudget(
                workspaceRepository.loadProfile(userId),
                workspaceRepository.listItems(userId)
        );
    }

    @Transactional
    public Map<String, Object> plan(long userId, Map<String, Object> body) {
        return planningAndDraftDelegate.plan(userId, body);
    }

    @Transactional
    public Map<String, Object> editItem(long userId, String itemId, Map<String, Object> body) {
        return planningAndDraftDelegate.editItem(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> applyAiDraftResult(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            Map<String, Object> draftResult,
            String providerLabel,
            String model
    ) {
        return planningAndDraftDelegate.applyAiDraftResult(
                userId,
                itemId,
                originalRevision,
                originalSourcesJson,
                originalProfileJson,
                draftResult,
                providerLabel,
                model
        );
    }

    @Transactional
    public Map<String, Object> applyAiRefineResult(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            String instruction,
            Map<String, Object> refineResult,
            String providerLabel,
            String model
    ) {
        return planningAndDraftDelegate.applyAiRefineResult(
                userId,
                itemId,
                originalRevision,
                originalSourcesJson,
                originalProfileJson,
                instruction,
                refineResult,
                providerLabel,
                model
        );
    }

    @Transactional
    public Map<String, Object> deleteItem(long userId, String itemId) {
        return planningAndDraftDelegate.deleteItem(userId, itemId);
    }

    @Transactional
    public Map<String, Object> updateItemSources(long userId, String itemId, Map<String, Object> body) {
        return planningAndDraftDelegate.updateItemSources(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> restoreVersion(long userId, String itemId, Map<String, Object> body) {
        return planningAndDraftDelegate.restoreVersion(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> reviewItem(long userId, String itemId, Map<String, Object> body) {
        return reviewAndPublishDelegate.reviewItem(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> approveItem(long userId, String itemId) {
        return reviewAndPublishDelegate.approveItem(userId, itemId);
    }

    @Transactional
    public Map<String, Object> publishItem(long userId, String itemId, Map<String, Object> body) {
        return reviewAndPublishDelegate.publishItem(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> updatePublishedTitle(long userId, String itemId, Map<String, Object> body) {
        return reviewAndPublishDelegate.updatePublishedTitle(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> saveMetrics(long userId, String itemId, Map<String, Object> body) {
        return reviewAndPublishDelegate.saveMetrics(userId, itemId, body);
    }

    @Transactional
    public Map<String, Object> archiveItem(long userId, String itemId) {
        return reviewAndPublishDelegate.archiveItem(userId, itemId);
    }

    @Transactional
    public Map<String, Object> unarchiveItem(long userId, String itemId) {
        return reviewAndPublishDelegate.unarchiveItem(userId, itemId);
    }

    public List<Map<String, Object>> runLocalReviewChecks(
            String rawTitle,
            String rawBody,
            List<String> boundSourceIds,
            List<Map<String, Object>> allSources,
            Map<String, Object> profile,
            Map<String, Object> aiMeta
    ) {
        return reviewChecker.runLocalReviewChecks(
                rawTitle, rawBody, boundSourceIds, allSources, profile, aiMeta
        );
    }

    /**
     * Content-only fingerprint of user sources for anti-dirty-write checks.
     * Ignores transient background indexing status (indexStatus/indexedAt) so
     * async or read-time RAG indexing transitions never trigger false 409 conflicts.
     */
    public static String sourcesFingerprint(Object sourcesObj, ObjectMapper mapper) {
        return ItemServiceSupport.sourcesFingerprint(sourcesObj, mapper);
    }
}
