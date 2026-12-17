package com.ordo.modules.connection.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.common.SsrfGuard;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;

@Component
public class ProviderHttpClient {

    private final HttpClient httpClient;
    private final SsrfGuard ssrfGuard;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    public ProviderHttpClient(SsrfGuard ssrfGuard, OrdoProperties properties, ObjectMapper objectMapper) {
        this.httpClient = HttpClient.newBuilder()
                .followRedirects(HttpClient.Redirect.NEVER)
                .connectTimeout(Duration.ofSeconds(10))
                .build();
        this.ssrfGuard = ssrfGuard;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public JsonNode getJson(String rawBaseUrl, String path, String apiKey) {
        boolean allowLocal = properties.guard().allowLocalHttp();
        String cleanUrl = ssrfGuard.normalizeAndValidateBaseUrl(rawBaseUrl, allowLocal);
        ssrfGuard.validateResolvedHostForOutbound(cleanUrl, allowLocal);

        String target = cleanUrl + path;
        HttpRequest.Builder reqBuilder = HttpRequest.newBuilder()
                .uri(URI.create(target))
                .timeout(Duration.ofSeconds(15))
                .header("Accept", "application/json")
                .GET();
        if (apiKey != null && !apiKey.isBlank()) {
            reqBuilder.header("Authorization", "Bearer " + apiKey);
        }

        HttpResponse<String> response;
        try {
            response = httpClient.send(reqBuilder.build(), HttpResponse.BodyHandlers.ofString());
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.BAD_GATEWAY, "无法连接模型服务接口，请检查网络与接口地址后重试。");
        }

        int code = response.statusCode();
        if (code < 200 || code >= 300) {
            if (code == 401 || code == 403) {
                throw new ApiException(HttpStatus.valueOf(code), "密钥验证失败，请检查是否复制完整。", "HTTP_" + code);
            }
            HttpStatus status = (code >= 400 && code < 500) ? HttpStatus.valueOf(code) : HttpStatus.BAD_REQUEST;
            throw new ApiException(status, "模型服务只读验证失败（HTTP " + code + "），未发起付费生成。", "HTTP_" + code);
        }

        try {
            return objectMapper.readTree(response.body());
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.BAD_GATEWAY, "模型服务返回的响应格式无法解析。");
        }
    }
}
