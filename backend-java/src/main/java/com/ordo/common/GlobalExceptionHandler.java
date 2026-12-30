package com.ordo.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.async.AsyncRequestNotUsableException;

import java.util.LinkedHashMap;
import java.util.Map;

@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(ApiException.class)
    public ResponseEntity<Map<String, Object>> handleApiException(ApiException ex) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("error", ex.getMessage());
        if (ex.getCode() != null && !ex.getCode().isBlank()) {
            body.put("code", ex.getCode());
        }
        if (ex.getGap() != null) {
            body.put("gap", ex.getGap());
        }
        if (ex.getDetails() != null) {
            body.put("details", ex.getDetails());
        }
        ResponseEntity.BodyBuilder builder = ResponseEntity.status(ex.getStatus())
                .contentType(MediaType.APPLICATION_JSON);
        if (ex.getClearCookieHeader() != null && !ex.getClearCookieHeader().isBlank()) {
            builder.header(HttpHeaders.SET_COOKIE, ex.getClearCookieHeader());
        }
        return builder.body(body);
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<Map<String, Object>> handleMalformedJson(HttpMessageNotReadableException ex) {
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("error", "请求体 JSON 格式无效。"));
    }

    @ExceptionHandler(AsyncRequestNotUsableException.class)
    public ResponseEntity<Void> handleClientDisconnect(AsyncRequestNotUsableException ex) {
        log.debug("Client disconnected during streaming/media transfer: {}", ex.getMessage());
        return null;
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<Map<String, Object>> handleUnexpected(Exception ex) {
        if (isClientDisconnect(ex)) {
            log.debug("Client aborted connection: {}", ex.getMessage());
            return null;
        }
        log.error("Unhandled server error: {}", ex.getMessage(), ex);
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("error", "服务器内部处理失败，请稍后重试。"));
    }

    private static boolean isClientDisconnect(Throwable ex) {
        Throwable cur = ex;
        int depth = 0;
        while (cur != null && depth++ < 8) {
            if (cur instanceof AsyncRequestNotUsableException) return true;
            String name = cur.getClass().getSimpleName();
            if (name.contains("ClientAbortException")) return true;
            cur = cur.getCause();
        }
        return false;
    }
}
