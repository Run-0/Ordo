from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import ssl
from typing import Any
from urllib.parse import urlparse

import httpcore
import httpx

from app.llm.types import MIN_ACCOUNT_BALANCE_CNY, LlmError

_OBFUSCATED_IP_RE = re.compile(r"^(?:\d+|0x[0-9a-f]+)$", re.IGNORECASE)
_NUMERIC_IPV4_LABEL_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]*|[1-9]\d*)$", re.IGNORECASE)
_DECIMAL_RE = re.compile(r"^\d+(?:\.\d+)?$")
_BLOCKED_INTERNAL_HOSTS = frozenset(
    {
        "localhost",
        "agent-python",
        "backend-java",
        "postgres",
        "redis",
        "caddy",
        "host.docker.internal",
        "metadata.google.internal",
    }
)


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address):
        octets = ip_obj.packed
        # CGNAT / Alibaba metadata 100.64.0.0/10
        if octets[0] == 100 and 64 <= octets[1] <= 127:
            return True
    return False


def is_private_or_local_hostname(raw_host: str) -> bool:
    host = str(raw_host or "").strip().lower().strip("[]").rstrip(".")
    if not host:
        return True
    if (
        host in _BLOCKED_INTERNAL_HOSTS
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".localdomain")
    ):
        return True
    if _OBFUSCATED_IP_RE.match(host):
        return True
    # Reject dotted shorthand/octal/hex IPv4 literals (e.g. 127.1, 0177.0.0.1, 0x7f.0.0.1)
    labels = host.split(".")
    if 2 <= len(labels) <= 4 and all(_NUMERIC_IPV4_LABEL_RE.match(lbl) for lbl in labels):
        if len(labels) != 4 or any(
            (len(lbl) > 1 and lbl.startswith("0")) or lbl.startswith("0x") for lbl in labels
        ):
            return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return _is_forbidden_ip(ip_obj)
    except ValueError:
        # Reject single-label hostnames (e.g. Docker internal service names without dots)
        return "." not in host


def normalize_and_validate_base_url(
    raw_url: str,
    *,
    allow_local_http: bool = False,
    resolve_dns: bool = False,
) -> str:
    trimmed = str(raw_url or "").strip().rstrip("/")
    trimmed = re.sub(r"/(?:chat/completions|responses)$", "", trimmed, flags=re.IGNORECASE)
    if not trimmed:
        raise LlmError("请填写有效的接口地址（Base URL）。", status_code=400)
    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LlmError("接口地址格式无效，请填写完整的 http(s):// 地址。", status_code=400)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LlmError("接口地址不能包含账号密码、查询参数或锚点。", status_code=400)
    try:
        port = parsed.port
    except ValueError as exc:
        raise LlmError("接口地址端口号无效，必须为 1–65535。", status_code=400) from exc
    if port is not None and (port < 1 or port > 65535):
        raise LlmError("接口地址端口号无效，必须为 1–65535。", status_code=400)

    host_lower = parsed.hostname.lower().rstrip(".")
    is_local_host = host_lower in ("localhost", "127.0.0.1", "::1")
    if allow_local_http:
        if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local_host):
            raise LlmError("远程接口必须使用 https://，仅本机（localhost / 127.0.0.1）允许 http://。", status_code=400)
    else:
        if parsed.scheme != "https":
            raise LlmError("公网多租户模式要求模型接口必须使用 https://，不允许 http:// 本地或内网地址。", status_code=400)
        if is_private_or_local_hostname(host_lower):
            raise LlmError("公网多租户模式禁止访问本机或内网私有地址，请填写公网模型服务地址。", status_code=400)
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host_lower, port or 443, proto=socket.IPPROTO_TCP)
                if not infos:
                    raise LlmError("无法解析模型服务域名，请检查接口地址。", status_code=502)
                for info in infos:
                    sock_ip = info[4][0]
                    ip_obj = ipaddress.ip_address(sock_ip)
                    if _is_forbidden_ip(ip_obj):
                        raise LlmError("目标域名解析到内网或本机保留地址，已拦截（SSRF 防护）。", status_code=400)
            except LlmError:
                raise
            except OSError as exc:
                raise LlmError("无法解析模型服务域名，请检查网络与接口地址后重试。", status_code=502) from exc
    return trimmed


class SsrfPinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """
    Async network backend that resolves DNS off the event loop, fails closed on DNS errors or
    forbidden private/loopback/metadata IPs, and pins the TCP connection to the validated IP
    (preventing DNS rebinding TOCTOU while httpcore preserves original host TLS SNI and Host header).
    """

    def __init__(self, inner: httpcore.AsyncNetworkBackend | None = None):
        self._inner = inner if inner is not None else httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        host_clean = str(host or "").strip().lower().strip("[]").rstrip(".")
        if is_private_or_local_hostname(host_clean):
            raise LlmError("公网多租户模式禁止访问本机或内网私有地址，已拦截（SSRF 防护）。", status_code=400)

        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(host_clean, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise LlmError("无法解析模型服务域名，请检查网络与接口地址后重试。", status_code=502) from exc

        if not infos:
            raise LlmError("无法解析模型服务域名，请检查接口地址。", status_code=502)

        pinned_ip: str | None = None
        for info in infos:
            sock_ip = str(info[4][0])
            try:
                ip_obj = ipaddress.ip_address(sock_ip)
            except ValueError as exc:
                raise LlmError("目标域名返回了无效 IP 地址，已拦截（SSRF 防护）。", status_code=400) from exc
            if _is_forbidden_ip(ip_obj):
                raise LlmError("目标域名解析到内网或本机保留地址，已拦截（SSRF 防护）。", status_code=400)
            if pinned_ip is None:
                pinned_ip = sock_ip

        assert pinned_ip is not None
        return await self._inner.connect_tcp(
            host=pinned_ip,
            port=port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        raise LlmError("公网多租户模式禁止通过 Unix Socket 访问本地服务。", status_code=400)

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def _create_default_ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class SsrfPinnedAsyncTransport(httpx.AsyncHTTPTransport):
    """httpx transport enforcing fail-closed async DNS validation and connect-time IP pinning."""

    def __init__(self, backend: httpcore.AsyncNetworkBackend | None = None) -> None:
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=_create_default_ssl_context(),
            max_connections=100,
            max_keepalive_connections=20,
            keepalive_expiry=5.0,
            http1=True,
            http2=False,
            retries=0,
            network_backend=SsrfPinnedNetworkBackend(backend),
        )


def _parse_decimal(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not _DECIMAL_RE.match(s):
        return None
    return float(s)


def _verify_deepseek_balance(payload: Any) -> None:
    if not isinstance(payload, dict) or payload.get("is_available") is not True:
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    infos = payload.get("balance_infos")
    cny = None
    if isinstance(infos, list):
        for entry in infos:
            if isinstance(entry, dict) and entry.get("currency") == "CNY":
                cny = entry
                break
    if not isinstance(cny, dict):
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    granted = _parse_decimal(cny.get("granted_balance"))
    topped = _parse_decimal(cny.get("topped_up_balance"))
    if granted is None or topped is None:
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    if (granted + topped) < MIN_ACCOUNT_BALANCE_CNY:
        raise LlmError(
            f"可用账户余额不足 ¥{MIN_ACCOUNT_BALANCE_CNY:.2f}，已停止，不会自动充值。",
            status_code=400,
        )
