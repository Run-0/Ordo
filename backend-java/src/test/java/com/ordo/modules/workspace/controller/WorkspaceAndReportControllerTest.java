package com.ordo.modules.workspace.controller;

import com.ordo.common.GlobalExceptionHandler;
import com.ordo.modules.auth.mapper.UserMapper;
import com.ordo.modules.importer.controller.ImportController;
import com.ordo.modules.importer.service.DocumentImporterService;
import com.ordo.modules.report.controller.ReportController;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.service.WorkspaceBackupService;
import com.ordo.modules.workspace.service.WorkspaceService;
import com.ordo.security.AuthPrincipal;
import com.ordo.security.JwtAuthenticationFilter;
import com.ordo.security.JwtTokenService;
import com.ordo.security.SecurityConfig;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = {WorkspaceController.class, ImportController.class, ReportController.class})
@Import({
        WorkspaceController.class,
        ImportController.class,
        ReportController.class,
        GlobalExceptionHandler.class,
        SecurityConfig.class,
        JwtAuthenticationFilter.class
})
class WorkspaceAndReportControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private WorkspaceService workspaceService;

    @MockitoBean
    private WorkspaceBackupService workspaceBackupService;

    @MockitoBean
    private DocumentImporterService documentImporterService;

    @MockitoBean
    private ReportService reportService;

    @MockitoBean
    private JwtTokenService jwtTokenService;

    @MockitoBean
    private UserMapper userMapper;

    private UsernamePasswordAuthenticationToken authUser(long userId) {
        AuthPrincipal p = new AuthPrincipal(userId, "creator@example.com", "Creator", "user", "jti-1", 9999999999L);
        return new UsernamePasswordAuthenticationToken(p, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
    }

    @Test
    void unauthenticatedStateRequestReturns401() throws Exception {
        mockMvc.perform(get("/api/state"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error").exists());
    }

    @Test
    void workspaceAndReportEndpointsRouteCorrectly() throws Exception {
        Map<String, Object> stubState = Map.of(
                "schemaVersion", 1,
                "mode", "template",
                "profile", Map.of("name", "测试工作台"),
                "sources", List.of(),
                "items", List.of(),
                "playbook", List.of(),
                "diagnoses", List.of(),
                "events", List.of()
        );
        when(workspaceService.getState(7L)).thenReturn(stubState);
        when(workspaceService.updateProfile(eq(7L), anyMap())).thenReturn(stubState);
        when(workspaceService.createSource(eq(7L), anyMap())).thenReturn(stubState);
        when(workspaceService.updateSource(eq(7L), eq("s1"), anyMap())).thenReturn(stubState);
        when(workspaceService.deleteSource(7L, "s1")).thenReturn(stubState);
        when(workspaceService.createPlaybook(eq(7L), anyMap())).thenReturn(stubState);
        when(workspaceService.updatePlaybook(eq(7L), eq("p1"), anyMap())).thenReturn(stubState);
        when(workspaceService.deletePlaybook(7L, "p1")).thenReturn(stubState);
        when(documentImporterService.extractDocumentSource("a.txt", "aGVsbG8="))
                .thenReturn(Map.of("title", "a", "content", "hello", "fileType", "txt", "charCount", 5, "maxChars", 20000, "exceedsLimit", false));
        when(reportService.getReport(7L)).thenReturn(Map.of("publishedCount", 0, "measuredCount", 0, "rows", List.of()));
        when(reportService.importPreview(eq(7L), anyMap())).thenReturn(Map.of("sourceKind", "table_paste", "importedRowCount", 1, "matchedCount", 0, "unmatchedCount", 1, "rows", List.of()));
        when(reportService.importApply(eq(7L), anyMap())).thenReturn(stubState);

        var auth = authentication(authUser(7L));

        mockMvc.perform(get("/api/state").with(auth))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.schemaVersion").value(1));

        mockMvc.perform(post("/api/profile").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"platform\":\"小红书图文\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.mode").value("template"));

        mockMvc.perform(post("/api/sources").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"title\":\"t\",\"content\":\"c\"}"))
                .andExpect(status().isOk());

        mockMvc.perform(patch("/api/sources/s1").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"title\":\"t2\"}"))
                .andExpect(status().isOk());

        mockMvc.perform(delete("/api/sources/s1").with(auth).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isOk());

        mockMvc.perform(post("/api/sources/import-file").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"fileName\":\"a.txt\",\"base64\":\"aGVsbG8=\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.fileType").value("txt"));

        mockMvc.perform(post("/api/playbook").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"rule\":\"先抛问题\"}"))
                .andExpect(status().isOk());

        mockMvc.perform(patch("/api/playbook/p1").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"enabled\":false}"))
                .andExpect(status().isOk());

        mockMvc.perform(delete("/api/playbook/p1").with(auth).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isOk());

        mockMvc.perform(get("/api/report").with(auth))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.publishedCount").value(0));

        mockMvc.perform(post("/api/report/import-preview").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"rawText\":\"笔记标题\\t观看量\\t点赞\\nA\\t10\\t1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.importedRowCount").value(1));

        mockMvc.perform(post("/api/report/import-apply").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"createExternal\":[]}"))
                .andExpect(status().isOk());
    }
}
