"""配置码：换肤意图（主题/分享方案）<-> 紧凑文本。

文本格式（design.md D3）：
    EFC1:<base64url(json 载荷)>:<crc32 六位十六进制>
- 版本前缀 `EFC1`，载荷 base64url 无填充，尾部 CRC32 校验（覆盖前缀+载荷）。
- 载荷 JSON: {"type": "theme"|"share", "data": {...}}。
  - theme 复用主题序列化（app/theme.theme_to_dict）
  - share 复用 v2 分享包结构（app/share.export_package）
解码：前缀/CRC 失败或未知 type 时给中文原因，不产生任何改动。
"""

from __future__ import annotations

import base64
import binascii
import json
import zlib
from dataclasses import dataclass
from typing import Optional

PREFIX = "EFC1"
_TYPES = ("theme", "share")

_ERR_PREFIX = "未知的配置码格式，可能来自不兼容版本"
_ERR_CRC = "配置码校验失败，可能已被截断或修改"
_ERR_PAYLOAD = "配置码载荷无法解析"
_ERR_TYPE = "配置码类型不受支持"


@dataclass
class ConfigCode:
    """解码结果。"""
    type: str
    data: dict
    raw: str


def _crc32(body: str) -> str:
    return format(zlib.crc32(body.encode("utf-8")) & 0xFFFFFF, "06x")


def encode(type_: str, data: dict) -> str:
    """把意图 dict 编码为配置码文本。type_ ∈ {theme, share}。"""
    if type_ not in _TYPES:
        raise ValueError(f"不支持的配置码类型: {type_}")
    payload = json.dumps(
        {"type": type_, "data": data}, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    body = f"{PREFIX}:{b64}:"
    return body + _crc32(body)


def encode_theme(theme) -> str:
    from app.theme import theme_to_dict

    return encode("theme", theme_to_dict(theme))


def encode_share(pkg: dict) -> str:
    return encode("share", pkg)


def decode(text: str) -> tuple[Optional[ConfigCode], Optional[str]]:
    """解码配置码。返回 (结果, 错误中文信息)，失败时结果为空且不产生修改。"""
    if not isinstance(text, str):
        return None, _ERR_PAYLOAD
    text = text.strip()
    if not text.startswith(f"{PREFIX}:"):
        return None, _ERR_PREFIX
    parts = text.split(":")
    if len(parts) != 3:
        return None, _ERR_PAYLOAD
    prefix, b64, crc = parts
    body = f"{prefix}:{b64}:"
    if _crc32(body) != crc.lower():
        return None, _ERR_CRC
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        raw = base64.urlsafe_b64decode(padded)
    except (binascii.Error, ValueError):
        return None, _ERR_PAYLOAD
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, _ERR_PAYLOAD
    if not isinstance(obj, dict):
        return None, _ERR_PAYLOAD
    type_ = obj.get("type")
    if type_ not in _TYPES:
        return None, _ERR_TYPE
    data = obj.get("data")
    if not isinstance(data, dict):
        return None, _ERR_PAYLOAD
    return ConfigCode(type=type_, data=data, raw=text), None


def validate_content(code: ConfigCode) -> tuple[Optional[object], Optional[str]]:
    """按类型校验载荷。返回 (业务对象, 错误中文信息)。

    theme → Theme；share → 分享包 dict（与 app.share.decode_package 同等约束）。
    """
    if code.type == "theme":
        from app.theme import theme_from_dict

        return theme_from_dict(code.data)
    if code.type == "share":
        pkg = code.data
        if not isinstance(pkg.get("blocks"), list):
            return None, "分享包缺少规则块数据"
        return pkg, None
    return None, _ERR_TYPE


def max_qr_chars() -> int:
    """byte 模式 + EC M 下 version 40 可容纳的最大字符数（约 2300）。"""
    return 2953  # v40-M byte 模式数据码字总数
