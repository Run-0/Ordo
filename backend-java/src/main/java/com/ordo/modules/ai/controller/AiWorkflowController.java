package com.ordo.modules.ai.controller;

import com.ordo.modules.ai.service.AiWorkflowService;
import com.ordo.security.AuthPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api")
public class AiWorkflowController {

    private final AiWorkflowService aiWorkflowService;

    public AiWorkflowController(AiWorkflowService aiWorkflowService) {
        this.aiWorkflowService = aiWorkflowService;
    }

    @PostMapping("/plan/ai-suggest")
    public Map<String, Object> suggestPlan(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return aiWorkflowService.suggestPlan(principal.userId(), body == null ? Map.of() : body);
    }

    @PostMapping("/plan/evaluate-idea")
    public Map<String, Object> evaluateIdea(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return aiWorkflowService.evaluateIdea(principal.userId(), body);
    }

    @PostMapping("/report/ai-diagnose")
    public Map<String, Object> diagnosePerformance(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return aiWorkflowService.diagnosePerformance(principal.userId(), body == null ? Map.of() : body);
    }
}
