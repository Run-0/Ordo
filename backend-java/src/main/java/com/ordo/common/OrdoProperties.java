package com.ordo.common;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "ordo")
public record OrdoProperties(
        String internalToken,
        PythonAgent pythonAgent
) {
    public record PythonAgent(
            String baseUrl,
            int timeoutMs
    ) {
    }
}
