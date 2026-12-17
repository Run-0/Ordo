package com.ordo.common;

import org.springframework.http.HttpStatus;

import java.util.Map;

public class ApiException extends RuntimeException {

    private final HttpStatus status;
    private final String code;
    private final Map<String, Object> details;
    private final Map<String, Object> gap;
    private final String clearCookieHeader;

    public ApiException(HttpStatus status, String message) {
        this(status, message, null, null, null, null);
    }

    public ApiException(int statusCode, String message) {
        this(HttpStatus.valueOf(statusCode), message, null, null, null, null);
    }

    public ApiException(HttpStatus status, String message, String code) {
        this(status, message, code, null, null, null);
    }

    public static ApiException badRequest(String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, message);
    }

    public static ApiException notFound(String message) {
        return new ApiException(HttpStatus.NOT_FOUND, message);
    }

    public static ApiException conflict(String message) {
        return new ApiException(HttpStatus.CONFLICT, message);
    }

    public ApiException(
            HttpStatus status,
            String message,
            String code,
            Map<String, Object> details,
            Map<String, Object> gap,
            String clearCookieHeader
    ) {
        super(message);
        this.status = status;
        this.code = code;
        this.details = details;
        this.gap = gap;
        this.clearCookieHeader = clearCookieHeader;
    }

    public HttpStatus getStatus() {
        return status;
    }

    public String getCode() {
        return code;
    }

    public Map<String, Object> getDetails() {
        return details;
    }

    public Map<String, Object> getGap() {
        return gap;
    }

    public String getClearCookieHeader() {
        return clearCookieHeader;
    }
}
