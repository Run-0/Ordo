package com.ordo.common;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.net.Inet4Address;
import java.net.Inet6Address;
import java.net.InetAddress;
import java.net.URI;
import java.net.UnknownHostException;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

@Component
public class SsrfGuard {

    private static final Pattern OBFUSCATED_IPV4 = Pattern.compile("^(?:\\d+|0x[0-9a-f]+)$", Pattern.CASE_INSENSITIVE);
    private static final Pattern NUMERIC_IPV4_LABEL = Pattern.compile("^(?:0x[0-9a-f]+|0[0-7]*|[1-9]\\d*)$", Pattern.CASE_INSENSITIVE);
    private static final Pattern IPV4_LITERAL = Pattern.compile("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$");
    private static final Set<String> BLOCKED_INTERNAL_HOSTS = Set.of(
            "localhost", "agent-python", "backend-java", "postgres", "redis", "caddy",
            "host.docker.internal", "metadata.google.internal"
    );

    public String normalizeAndValidateBaseUrl(String rawUrl, boolean allowLocalHttp) {
        if (rawUrl == null || rawUrl.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请填写有效的接口地址（Base URL）。");
        }
        String trimmed = rawUrl.trim()
                .replaceAll("/+$", "")
                .replaceAll("(?i)/(?:chat/completions|responses)$", "");
        if (trimmed.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请填写有效的接口地址（Base URL）。");
        }

        URI uri;
        try {
            uri = URI.create(trimmed);
        } catch (IllegalArgumentException ex) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "接口地址格式无效，请填写完整的 http(s):// 地址。");
        }

        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        String host = uri.getHost();
        if (host == null || host.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "接口地址格式无效，请填写完整的 http(s):// 地址。");
        }
        if (uri.getRawUserInfo() != null || uri.getRawQuery() != null || uri.getRawFragment() != null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "接口地址不能包含账号密码、查询参数或锚点。");
        }
        int port = uri.getPort();
        if (port != -1 && (port < 1 || port > 65535)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "接口地址端口号无效，必须为 1–65535。");
        }

        String normalizedHost = host.trim().toLowerCase(Locale.ROOT).replaceAll("^\\[|\\]$", "").replaceAll("\\.+$", "");
        boolean isLoopbackLiteral = "localhost".equals(normalizedHost)
                || "127.0.0.1".equals(normalizedHost)
                || "::1".equals(normalizedHost);

        if (allowLocalHttp) {
            if (!"https".equals(scheme) && !("http".equals(scheme) && isLoopbackLiteral)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "远程接口必须使用 https://，仅本机（localhost / 127.0.0.1）允许 http://。");
            }
        } else {
            if (!"https".equals(scheme)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "公网多租户模式要求模型接口必须使用 https://，不允许 http:// 本地或内网地址。", "SSRF_BLOCKED");
            }
            if (isPrivateOrLocalHostname(normalizedHost)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "公网多租户模式禁止访问本机或内网私有地址，请填写公网模型服务地址。", "SSRF_BLOCKED");
            }
        }
        return trimmed;
    }

    public void validateResolvedHostForOutbound(String normalizedBaseUrl, boolean allowLocalHttp) {
        if (allowLocalHttp) {
            return;
        }
        URI uri = URI.create(normalizedBaseUrl);
        String host = uri.getHost();
        if (host == null || isPrivateOrLocalHostname(host)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "禁止访问本机或内网私有地址。", "SSRF_BLOCKED");
        }
        try {
            InetAddress[] addresses = InetAddress.getAllByName(host);
            if (addresses.length == 0) {
                throw new ApiException(HttpStatus.BAD_GATEWAY, "无法解析模型服务域名，请检查接口地址。");
            }
            for (InetAddress addr : addresses) {
                if (isPrivateOrReservedAddress(addr)) {
                    throw new ApiException(HttpStatus.BAD_REQUEST, "目标域名解析到内网或保留地址，已被 SSRF 安全策略拦截。", "SSRF_BLOCKED");
                }
            }
        } catch (UnknownHostException ex) {
            throw new ApiException(HttpStatus.BAD_GATEWAY, "无法解析模型服务域名，请检查网络与接口地址后重试。");
        }
    }

    public boolean isPrivateOrLocalHostname(String rawHost) {
        if (rawHost == null) return true;
        String host = rawHost.trim().toLowerCase(Locale.ROOT).replaceAll("^\\[|\\]$", "").replaceAll("\\.+$", "");
        if (host.isEmpty()) return true;

        if (BLOCKED_INTERNAL_HOSTS.contains(host)
                || host.endsWith(".localhost")
                || host.endsWith(".local")
                || host.endsWith(".internal")
                || host.endsWith(".localdomain")) {
            return true;
        }

        // Reject decimal/hex obfuscated IPv4 literals (e.g. 2130706433, 0x7f000001)
        if (OBFUSCATED_IPV4.matcher(host).matches()) {
            return true;
        }

        // Reject dotted shorthand/octal/hex IPv4 literals (e.g. 127.1, 0177.0.0.1, 0x7f.0.0.1)
        String[] labels = host.split("\\.", -1);
        if (labels.length >= 2 && labels.length <= 4) {
            boolean allNumeric = true;
            boolean anyNonStandard = labels.length != 4;
            for (String label : labels) {
                if (!NUMERIC_IPV4_LABEL.matcher(label).matches()) {
                    allNumeric = false;
                    break;
                }
                if ((label.length() > 1 && label.startsWith("0")) || label.startsWith("0x")) {
                    anyNonStandard = true;
                }
            }
            if (allNumeric && anyNonStandard) {
                return true;
            }
        }

        // Check IPv4 literal
        var m = IPV4_LITERAL.matcher(host);
        if (m.matches()) {
            int a = Integer.parseInt(m.group(1));
            int b = Integer.parseInt(m.group(2));
            int c = Integer.parseInt(m.group(3));
            int d = Integer.parseInt(m.group(4));
            if (a > 255 || b > 255 || c > 255 || d > 255) return true;
            return isPrivateIpv4Octets(a, b);
        }

        // Check IPv6 literal
        if (host.contains(":")) {
            if ("::".equals(host) || "::1".equals(host)) return true;
            if (host.startsWith("fe80:") || host.startsWith("fc") || host.startsWith("fd")) return true;
            if (host.startsWith("::ffff:")) {
                return isPrivateOrLocalHostname(host.substring(7));
            }
            try {
                InetAddress addr = InetAddress.getByName(host);
                return isPrivateOrReservedAddress(addr);
            } catch (UnknownHostException ex) {
                return true;
            }
        }

        // Reject single-label hostnames (e.g. docker compose service names without dots)
        return !host.contains(".");
    }

    public boolean isPrivateOrReservedAddress(InetAddress addr) {
        if (addr.isAnyLocalAddress()
                || addr.isLoopbackAddress()
                || addr.isLinkLocalAddress()
                || addr.isSiteLocalAddress()
                || addr.isMulticastAddress()) {
            return true;
        }
        byte[] bytes = addr.getAddress();
        if (addr instanceof Inet4Address && bytes.length == 4) {
            int a = bytes[0] & 0xFF;
            int b = bytes[1] & 0xFF;
            return isPrivateIpv4Octets(a, b);
        }
        if (addr instanceof Inet6Address && bytes.length == 16) {
            // Check unique local fc00::/7
            int first = bytes[0] & 0xFF;
            if ((first & 0xFE) == 0xFC) return true;
            // Check IPv4-mapped ::ffff:a.b.c.d
            boolean v4Mapped = true;
            for (int i = 0; i < 10; i++) {
                if (bytes[i] != 0) { v4Mapped = false; break; }
            }
            if (v4Mapped && (bytes[10] & 0xFF) == 0xFF && (bytes[11] & 0xFF) == 0xFF) {
                return isPrivateIpv4Octets(bytes[12] & 0xFF, bytes[13] & 0xFF);
            }
        }
        return false;
    }

    private static boolean isPrivateIpv4Octets(int a, int b) {
        if (a == 0 || a == 10 || a == 127) return true;
        if (a == 169 && b == 254) return true; // Cloud metadata 169.254.169.254
        if (a == 172 && b >= 16 && b <= 31) return true;
        if (a == 192 && b == 168) return true;
        if (a == 100 && b >= 64 && b <= 127) return true; // CGNAT / Alibaba Cloud 100.100.100.200
        return a >= 224;
    }
}
