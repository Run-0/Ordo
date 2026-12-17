package com.ordo.modules.workspace.controller;

import com.ordo.modules.workspace.service.WorkspaceBackupService;
import com.ordo.modules.workspace.service.WorkspaceService;
import com.ordo.security.AuthPrincipal;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Map;

@RestController
@RequestMapping("/api")
public class WorkspaceController {

    private final WorkspaceService workspaceService;
    private final WorkspaceBackupService workspaceBackupService;

    public WorkspaceController(WorkspaceService workspaceService, WorkspaceBackupService workspaceBackupService) {
        this.workspaceService = workspaceService;
        this.workspaceBackupService = workspaceBackupService;
    }

    @GetMapping("/state")
    public Map<String, Object> state(@AuthenticationPrincipal AuthPrincipal principal) {
        return workspaceService.getState(principal.userId());
    }

    @GetMapping("/export")
    public ResponseEntity<Map<String, Object>> exportWorkspace(@AuthenticationPrincipal AuthPrincipal principal) {
        String date = LocalDate.now(ZoneOffset.UTC).toString();
        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"solo-workspace-" + date + ".json\"")
                .body(workspaceBackupService.exportWorkspace(principal.userId()));
    }

    @PostMapping("/import-backup")
    public Map<String, Object> importBackup(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceBackupService.importBackup(principal.userId(), body);
    }

    @PostMapping("/profile")
    public Map<String, Object> updateProfile(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceService.updateProfile(principal.userId(), body);
    }

    @PostMapping("/sources")
    public Map<String, Object> createSource(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceService.createSource(principal.userId(), body);
    }

    @PatchMapping("/sources/{id}")
    public Map<String, Object> updateSource(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String sourceId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceService.updateSource(principal.userId(), sourceId, body);
    }

    @DeleteMapping("/sources/{id}")
    public Map<String, Object> deleteSource(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String sourceId
    ) {
        return workspaceService.deleteSource(principal.userId(), sourceId);
    }

    @PostMapping("/playbook")
    public Map<String, Object> createPlaybook(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceService.createPlaybook(principal.userId(), body);
    }

    @PatchMapping("/playbook/{id}")
    public Map<String, Object> updatePlaybook(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String playbookId,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        return workspaceService.updatePlaybook(principal.userId(), playbookId, body);
    }

    @DeleteMapping("/playbook/{id}")
    public Map<String, Object> deletePlaybook(
            @AuthenticationPrincipal AuthPrincipal principal,
            @PathVariable("id") String playbookId
    ) {
        return workspaceService.deletePlaybook(principal.userId(), playbookId);
    }
}
