package com.ordo.modules.item.controller;

import com.ordo.common.ApiException;
import com.ordo.modules.ai.service.AiStreamingService;
import com.ordo.modules.ai.service.AiWorkflowService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.security.AuthPrincipal;
import org.springframework.http.HttpHeaders;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api")
public class ItemController {

    private final ItemService itemService;
    private final AiWorkflowService aiWorkflowService;
    private final AiStreamingService aiStreamingService;

    public ItemController(
            ItemService itemService,
            AiWorkflowService aiWorkflowService,
            AiStreamingService aiStreamingService
    ) {
        this.itemService = itemService;
        this.aiWorkflowService = aiWorkflowService;
        this.aiStreamingService = aiStreamingService;
    }

    @PostMapping("/plan")
    public Map<String, Object> plan(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.plan(principal.userId(), body);
    }

    @PatchMapping("/items/{id}")
    public Map<String, Object> editItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.editItem(principal.userId(), itemId, body);
    }

    @DeleteMapping("/items/{id}")
    public Map<String, Object> deleteItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId
    ) {
        return itemService.deleteItem(principal.userId(), itemId);
    }

    @PatchMapping("/items/{id}/sources")
    public Map<String, Object> updateItemSources(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.updateItemSources(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/restore-version")
    public Map<String, Object> restoreVersion(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.restoreVersion(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/review")
    public Map<String, Object> reviewItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        Map<String, Object> input = body == null ? Map.of() : body;
        for (String key : input.keySet()) {
            if (!"aiVerify".equals(key)) {
                throw ApiException.badRequest("检查请求参数无效。");
            }
        }
        if (input.containsKey("aiVerify") && input.get("aiVerify") != null && !(input.get("aiVerify") instanceof Boolean)) {
            throw ApiException.badRequest("aiVerify 参数必须是布尔值。");
        }
        if (Boolean.TRUE.equals(input.get("aiVerify"))) {
            return aiWorkflowService.reviewItemWithAi(principal.userId(), itemId);
        }
        return itemService.reviewItem(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/approve")
    public Map<String, Object> approveItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId
    ) {
        return itemService.approveItem(principal.userId(), itemId);
    }

    @PostMapping("/items/{id}/publish")
    public Map<String, Object> publishItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.publishItem(principal.userId(), itemId, body);
    }

    @PatchMapping("/items/{id}/published-title")
    public Map<String, Object> updatePublishedTitle(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.updatePublishedTitle(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/metrics")
    public Map<String, Object> saveMetrics(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return itemService.saveMetrics(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/archive")
    public Map<String, Object> archiveItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId
    ) {
        return itemService.archiveItem(principal.userId(), itemId);
    }

    @PostMapping("/items/{id}/unarchive")
    public Map<String, Object> unarchiveItem(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId
    ) {
        return itemService.unarchiveItem(principal.userId(), itemId);
    }

    @PostMapping("/items/{id}/video-storyboard")
    public Map<String, Object> videoStoryboard(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body != null && "ai".equals(body.get("mode"))) {
            return aiWorkflowService.generateAiVideoStoryboard(principal.userId(), itemId, body);
        }
        return itemService.videoStoryboard(principal.userId(), itemId, body);
    }

    @PostMapping("/items/{id}/ai-draft")
    public Object aiDraft(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body,
            @RequestHeader(value = HttpHeaders.ACCEPT, required = false) String accept,
            @RequestParam(value = "stream", required = false) String stream
    ) {
        boolean wantsSse = wantsSse(accept, stream);
        return aiStreamingService.handleAiDraft(principal.userId(), itemId, body, wantsSse);
    }

    @PostMapping("/items/{id}/ai-refine")
    public Object aiRefine(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String itemId,
            @RequestBody(required = false) Map<String, Object> body,
            @RequestHeader(value = HttpHeaders.ACCEPT, required = false) String accept,
            @RequestParam(value = "stream", required = false) String stream
    ) {
        boolean wantsSse = wantsSse(accept, stream);
        return aiStreamingService.handleAiRefine(principal.userId(), itemId, body, wantsSse);
    }

    private static boolean wantsSse(String accept, String stream) {
        if ("1".equals(stream) || "true".equalsIgnoreCase(stream)) {
            return true;
        }
        return accept != null && accept.toLowerCase().contains("text/event-stream");
    }
}
