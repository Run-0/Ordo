package com.ordo.modules.importer.controller;

import com.ordo.common.ApiException;
import com.ordo.modules.importer.service.DocumentImporterService;
import com.ordo.security.AuthPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/sources")
public class ImportController {

    private final DocumentImporterService documentImporterService;

    public ImportController(DocumentImporterService documentImporterService) {
        this.documentImporterService = documentImporterService;
    }

    @PostMapping("/import-file")
    public Map<String, Object> importFile(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body == null) {
            throw ApiException.badRequest("文件导入请求格式错误。");
        }
        String fileName = body.get("fileName") instanceof String s ? s : null;
        String base64 = body.get("base64") instanceof String s ? s : null;
        return documentImporterService.extractDocumentSource(fileName, base64);
    }
}
