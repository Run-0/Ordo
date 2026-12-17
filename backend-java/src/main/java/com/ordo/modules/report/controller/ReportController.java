package com.ordo.modules.report.controller;

import com.ordo.modules.report.service.ReportService;
import com.ordo.security.AuthPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/report")
public class ReportController {

    private final ReportService reportService;

    public ReportController(ReportService reportService) {
        this.reportService = reportService;
    }

    @GetMapping
    public Map<String, Object> getReport(@AuthenticationPrincipal AuthPrincipal principal) {
        return reportService.getReport(principal.userId());
    }

    @PostMapping("/import-preview")
    public Map<String, Object> importPreview(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return reportService.importPreview(principal.userId(), body);
    }

    @PostMapping("/import-apply")
    public Map<String, Object> importApply(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return reportService.importApply(principal.userId(), body);
    }
}
