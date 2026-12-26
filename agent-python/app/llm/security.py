from __future__ import annotations

import ipaddress
import re
import socket
from typing import Any
from urllib.parse import urlparse

from app.llm.types import MIN_ACCOUNT_BALANCE_CNY, LlmError

_OBFUSCATED_IP_RE = re.compile(r"^(?:\d+|0x[0-9a-f]+)$", re.IGNORECASE)
_DECIMAL_RE = re.compile(r"^\d+(?:\.\d+)?$")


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
    host = str(raw_host or "").strip().lower().strip("[]")
    if not host:
        return True
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".localdomain")
    ):
        return True
    if _OBFUSCATED_IP_RE.match(host):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return _is_forbidden_ip(ip_obj)
    except ValueError:
        return False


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

    host_lower = parsed.hostname.lower()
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
                infos = socket.getaddrinfo(host_lower, parsed.port or 443, proto=socket.IPPROTO_TCP)
                for info in infos:
                    sock_ip = info[4][0]
                    ip_obj = ipaddress.ip_address(sock_ip)
                    if _is_forbidden_ip(ip_obj):
                        raise LlmError("目标域名解析到内网或本机保留地址，已拦截（SSRF 防护）。", status_code=400)
            except LlmError:
                raise
            except OSError:
                # Let HTTP client surface normal network/DNS error if resolution fails
                pass
    return trimmed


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
