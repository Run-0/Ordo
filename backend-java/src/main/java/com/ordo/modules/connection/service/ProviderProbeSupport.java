package com.ordo.modules.connection.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.ordo.common.ApiException;
import com.ordo.modules.connection.model.PresetProviders;
import org.springframework.http.HttpStatus;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Package-private remote provider probing helper (balance verification and /models extraction)
 * extracted from {@link ConnectionService}.
 */
final class ProviderProbeSupport {

    private final ProviderHttpClient providerHttpClient;

    ProviderProbeSupport(ProviderHttpClient providerHttpClient) {
        this.providerHttpClient = providerHttpClient;
    }

    Map<String, Object> probeBalance(ProviderStateStore.ProviderState entry, boolean ready, String apiKey) {
        if (!ready) {
            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", entry != null && "DeepSeek".equals(entry.id));
            res.put("checked", false);
            res.put("message", "尚未配置可用密钥。");
            return res;
        }
        if (!"DeepSeek".equals(entry.id)) {
            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", false);
            res.put("checked", false);
            res.put("message", entry.name + " 暂不支持自动查询账户余额。");
            return res;
        }
        try {
            JsonNode raw = providerHttpClient.getJson(entry.baseUrl, "/user/balance", apiKey);
            JsonNode infos = raw.path("balance_infos");
            JsonNode info = null;
            if (infos.isArray()) {
                for (JsonNode item : infos) {
                    if ("CNY".equals(item.path("currency").asText())) {
                        info = item;
                        break;
                    }
                }
                if (info == null && !infos.isEmpty()) {
                    info = infos.get(0);
                }
            }
            Double granted = parseDecimalField(info == null ? null : info.path("granted_balance"));
            Double topped = parseDecimalField(info == null ? null : info.path("topped_up_balance"));
            Double parsedTotal = parseDecimalField(info == null ? null : info.path("total_balance"));
            double totalCny = parsedTotal != null
                    ? parsedTotal
                    : ((granted != null ? granted : 0.0) + (topped != null ? topped : 0.0));

            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", true);
            res.put("checked", true);
            res.put("available", raw.path("is_available").asBoolean(false));
            res.put("currency", info != null && info.has("currency") ? info.path("currency").asText("CNY") : "CNY");
            res.put("totalCny", totalCny);
            res.put("grantedCny", granted);
            res.put("toppedUpCny", topped);
            res.put("checkedAt", Instant.now().toString());
            return res;
        } catch (ApiException ex) {
            return Map.of("supported", true, "checked", false, "message", ex.getMessage());
        } catch (Exception ex) {
            return Map.of("supported", true, "checked", false, "message", "远端账户余额查询失败，请检查网络连接。");
        }
    }

    Map<String, Object> fetchAndVerifyDeepSeekBalance(String baseUrl, String apiKey) {
        JsonNode bal = providerHttpClient.getJson(baseUrl, "/user/balance", apiKey);
        return verifyDeepSeekBalance(bal);
    }

    List<String> fetchModelIds(String baseUrl, String probePath, String apiKey) {
        return extractModelIds(providerHttpClient.getJson(baseUrl, probePath, apiKey));
    }

    static Map<String, Object> verifyDeepSeekBalance(JsonNode balance) {
        JsonNode infos = balance.path("balance_infos");
        JsonNode cny = null;
        if (infos.isArray()) {
            for (JsonNode entry : infos) {
                if ("CNY".equals(entry.path("currency").asText())) {
                    cny = entry;
                    break;
                }
            }
        }
        Double granted = parseDecimalField(cny == null ? null : cny.path("granted_balance"));
        Double topped = parseDecimalField(cny == null ? null : cny.path("topped_up_balance"));
        if (!balance.path("is_available").asBoolean(false) || cny == null || granted == null || topped == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "无法确认可用余额，已暂停模型生成。");
        }
        double total = granted + topped;
        if (total < PresetProviders.MIN_ACCOUNT_BALANCE_CNY) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    String.format("可用账户余额不足 ¥%.2f，已停止，不会自动充值。", PresetProviders.MIN_ACCOUNT_BALANCE_CNY)
            );
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("grantedCny", granted);
        out.put("toppedUpCny", topped);
        return out;
    }

    static Double parseDecimalField(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull()) return null;
        String text = node.asText("").trim();
        if (!text.matches("^\\d+(?:\\.\\d+)?$")) return null;
        return Double.parseDouble(text);
    }

    static List<String> extractModelIds(JsonNode payload) {
        Set<String> seen = new LinkedHashSet<>();
        JsonNode data = payload.path("data");
        if (data.isArray()) {
            for (JsonNode item : data) {
                String id = item.path("id").asText("").trim();
                if (!id.isEmpty()) seen.add(id);
            }
        } else {
            JsonNode models = payload.path("models");
            if (models.isArray()) {
                for (JsonNode item : models) {
                    String id = item.path("name").asText("").trim();
                    if (id.isEmpty()) id = item.path("id").asText("").trim();
                    if (!id.isEmpty()) seen.add(id);
                }
            }
        }
        return new ArrayList<>(seen);
    }
}
