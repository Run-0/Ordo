package com.ordo.modules.tts;

import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.guard.RedisRateLimiter;
import com.ordo.security.AuthPrincipal;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/tts")
public class TtsController {

    private final TtsService ttsService;

    @Autowired
    public TtsController(TtsService ttsService) {
        this.ttsService = ttsService;
    }

    TtsController(PythonWorkflowClient pythonWorkflowClient, RedisRateLimiter rateLimiter) {
        this(new TtsService(pythonWorkflowClient, rateLimiter));
    }

    @GetMapping("/voices")
    public Map<String, Object> voices() {
        return ttsService.listVoices();
    }

    @PostMapping("/synthesize")
    public Map<String, Object> synthesize(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return ttsService.synthesize(principal.userId(), body);
    }
}
