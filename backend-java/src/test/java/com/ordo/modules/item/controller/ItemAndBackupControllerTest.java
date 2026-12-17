package com.ordo.modules.item.controller;

import com.ordo.common.GlobalExceptionHandler;
import com.ordo.modules.auth.mapper.UserMapper;
import com.ordo.modules.ai.service.AiStreamingService;
import com.ordo.modules.ai.service.AiWorkflowService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.modules.report.controller.ReportController;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.controller.WorkspaceController;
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
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.hamcrest.Matchers.containsString;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = {ItemController.class, WorkspaceController.class, ReportController.class})
@Import({
        ItemController.class,
        WorkspaceController.class,
        ReportController.class,
        GlobalExceptionHandler.class,
        SecurityConfig.class,
        JwtAuthenticationFilter.class
})
class ItemAndBackupControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private ItemService itemService;

    @MockitoBean
    private AiWorkflowService aiWorkflowService;

    @MockitoBean
    private AiStreamingService aiStreamingService;

    @MockitoBean
    private WorkspaceService workspaceService;

    @MockitoBean
    private WorkspaceBackupService workspaceBackupService;

    @MockitoBean
    private ReportService reportService;

    @MockitoBean
    private JwtTokenService jwtTokenService;

    @MockitoBean
    private UserMapper userMapper;

    private UsernamePasswordAuthenticationToken authUser(long userId) {
        AuthPrincipal p = new AuthPrincipal(userId, "creator@example.com", "Creator", "user", "jti-4", 9999999999L);
        return new UsernamePasswordAuthenticationToken(p, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
    }

    @Test
    void unauthenticatedRequestsReturn401() throws Exception {
        mockMvc.perform(post("/api/plan").contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/api/export"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void allStep4EndpointsRouteWithTenantPrincipal() throws Exception {
        Map<String, Object> stubState = Map.of("schemaVersion", 1, "mode", "template");
        when(itemService.plan(eq(12L), anyMap())).thenReturn(stubState);
        when(itemService.editItem(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.deleteItem(12L, "i1")).thenReturn(stubState);
        when(itemService.updateItemSources(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.restoreVersion(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.reviewItem(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.approveItem(12L, "i1")).thenReturn(stubState);
        when(itemService.publishItem(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.updatePublishedTitle(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.saveMetrics(eq(12L), eq("i1"), anyMap())).thenReturn(stubState);
        when(itemService.archiveItem(12L, "i1")).thenReturn(stubState);
        when(itemService.unarchiveItem(12L, "i1")).thenReturn(stubState);
        when(itemService.videoStoryboard(eq(12L), eq("i1"), anyMap()))
                .thenReturn(Map.of("mode", "local", "aspectRatio", "9:16", "scenes", List.of()));
        when(reportService.createDiagnosis(eq(12L), anyMap())).thenReturn(stubState);
        when(reportService.deleteDiagnosis(12L, "d1")).thenReturn(stubState);
        when(workspaceBackupService.exportWorkspace(12L)).thenReturn(stubState);
        when(workspaceBackupService.importBackup(eq(12L), anyMap())).thenReturn(stubState);

        var auth = authentication(authUser(12L));

        mockMvc.perform(post("/api/plan").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"count\":2}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.schemaVersion").value(1));
        mockMvc.perform(patch("/api/items/i1").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"title\":\"T\",\"body\":\"B\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(patch("/api/items/i1/sources").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"sourceIds\":[]}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/restore-version").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"versionId\":\"v1\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/review").with(auth).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/approve").with(auth))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/publish").with(auth).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isOk());
        mockMvc.perform(patch("/api/items/i1/published-title").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"publishedTitle\":\"Alias\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/metrics").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"views\":10,\"likes\":1,\"comments\":0,\"saves\":1}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/archive").with(auth))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/unarchive").with(auth))
                .andExpect(status().isOk());
        mockMvc.perform(delete("/api/items/i1").with(auth))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/items/i1/video-storyboard").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"mode\":\"local\"}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.mode").value("local"));

        mockMvc.perform(post("/api/report/diagnoses").with(auth).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isOk());
        mockMvc.perform(delete("/api/report/diagnoses/d1").with(auth))
                .andExpect(status().isOk());

        mockMvc.perform(get("/api/export").with(auth))
                .andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CONTENT_DISPOSITION, containsString("solo-workspace-")));
        mockMvc.perform(post("/api/import-backup").with(auth).contentType(MediaType.APPLICATION_JSON).content("{\"schemaVersion\":1}"))
                .andExpect(status().isOk());
    }
}
