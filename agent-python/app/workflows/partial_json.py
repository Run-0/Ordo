from __future__ import annotations

import re
from typing import Sequence

_HEX4_RE = re.compile(r"^[0-9a-fA-F]{4}$")
_CITATION_TAG_RE = re.compile(r"\[\d+\]")


def extract_partial_json_string_fields(
    raw: str,
    keys: Sequence[str] = ("title", "body"),
) -> dict[str, str]:
    """
    Incrementally extract top-level string fields (e.g. title / body / replacement)
    from an unclosed streaming JSON object so the frontend renders live typewriter deltas.
    Exact port of workflow-analysis.mjs::extractPartialJsonStringFields.
    """
    if not isinstance(raw, str) or not raw:
        return {}
    wanted = set(keys)
    out: dict[str, str] = {}
    length = len(raw)
    i = 0
    depth = 0
    expecting_key = False
    current_key: str | None = None
    after_colon = False

    def read_json_string(start_idx: int) -> tuple[str, int, bool]:
        idx = start_idx + 1
        chars: list[str] = []
        while idx < length:
            ch = raw[idx]
            if ch == '"':
                return "".join(chars), idx + 1, True
            if ch == "\\":
                if idx + 1 >= length:
                    return "".join(chars), length, False
                esc = raw[idx + 1]
                if esc == '"':
                    chars.append('"')
                    idx += 2
                    continue
                if esc == "\\":
                    chars.append("\\")
                    idx += 2
                    continue
                if esc == "/":
                    chars.append("/")
                    idx += 2
                    continue
                if esc == "b":
                    chars.append("\b")
                    idx += 2
                    continue
                if esc == "f":
                    chars.append("\f")
                    idx += 2
                    continue
                if esc == "n":
                    chars.append("\n")
                    idx += 2
                    continue
                if esc == "r":
                    chars.append("\r")
                    idx += 2
                    continue
                if esc == "t":
                    chars.append("\t")
                    idx += 2
                    continue
                if esc == "u":
                    if idx + 6 > length:
                        return "".join(chars), length, False
                    hex_str = raw[idx + 2 : idx + 6]
                    if _HEX4_RE.match(hex_str):
                        chars.append(chr(int(hex_str, 16)))
                        idx += 6
                        continue
                chars.append(esc)
                idx += 2
                continue
            chars.append(ch)
            idx += 1
        return "".join(chars), length, False

    while i < length:
        ch = raw[i]
        if ch in (" ", "\t", "\r", "\n"):
            i += 1
            continue
        if ch == "{":
            depth += 1
            if depth == 1:
                expecting_key = True
                current_key = None
                after_colon = False
            i += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            if depth == 1:
                expecting_key = False
                current_key = None
                after_colon = False
            i += 1
            continue
        if ch == "[":
            depth += 1
            i += 1
            continue
        if ch == "]":
            depth = max(0, depth - 1)
            i += 1
            continue
        if ch == '"':
            val, next_idx, closed = read_json_string(i)
            if depth == 1 and expecting_key:
                current_key = val if closed else None
                expecting_key = False
            elif depth == 1 and after_colon and current_key and current_key in wanted:
                out[current_key] = _CITATION_TAG_RE.sub("", val) if current_key == "body" else val
                after_colon = False
                current_key = None
            i = next_idx
            if not closed:
                break
            continue
        if depth == 1 and ch == ":":
            after_colon = True
            i += 1
            continue
        if depth == 1 and ch == ",":
            expecting_key = True
            current_key = None
            after_colon = False
            i += 1
            continue
        i += 1

    return out
