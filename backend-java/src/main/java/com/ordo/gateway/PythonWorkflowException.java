package com.ordo.gateway;

import org.springframework.http.HttpStatus;

import java.util.List;
import java.util.Map;

public class PythonWorkflowException extends RuntimeException {

    private final HttpStatus status;
    private final String code;
    private final Map<String, Object> gap;
    private final Map<String, Object> details;
    private final List<Map<String, Object>> usageRecords;

    public PythonWorkflowException(
            HttpStatus status,
            String message,
            String code,
            Map<String, Object> gap,
            Map<String, Object> details,
            List<Map<String, Object>> usageRecords
    ) {
        super(message);
        this.status = status;
        this.code = code;
        this.gap = gap;
        this.details = details;
        this.usageRecords = usageRecords == null ? List.of() : usageRecords;
    }

    public HttpStatus getStatus() {
        return status;
    }

    public String getCode() {
        return code;
    }

    public Map<String, Object> getGap() {
        return gap;
    }

    public Map<String, Object> getDetails() {
        return details;
    }

    public List<Map<String, Object>> getUsageRecords() {
        return usageRecords;
    }
}
