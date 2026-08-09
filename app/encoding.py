"""过滤器文件编码探测与回写。

读取顺序：utf-8-sig（含 BOM）→ utf-8 → gbk → latin-1（保证永不崩溃）。
写回使用探测到的编码，保持与原文件兼容（含 BOM 状态）。
"""

from __future__ import annotations

from pathlib import Path


class DecodeError(RuntimeError):
    pass


def decode_filter(raw: bytes) -> tuple[str, str]:
    """返回 (text, encoding)。latin-1 永不失败，因此本函数不抛异常。

    仅当文件确实以 UTF-8 BOM 开头才返回 utf-8-sig（写回才补 BOM）；
    否则按 utf-8 → gbk → latin-1 顺序探测，避免给无 BOM 文件凭空加 BOM。
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def encode_filter(text: str, encoding: str) -> bytes:
    """按指定编码编码。utf-8-sig 编码会重新写入 BOM，与读取对称。"""
    try:
        return text.encode(encoding)
    except UnicodeEncodeError:
        return text.encode("utf-8-sig")


def read_filter_file(path: Path) -> tuple[str, str, bytes]:
    """读取过滤器文件，返回 (text, encoding, raw_bytes)。"""
    raw = path.read_bytes()
    text, enc = decode_filter(raw)
    return text, enc, raw


def write_filter_file(path: Path, text: str, encoding: str) -> None:
    """按探测到的编码写回文件。"""
    path.write_bytes(encode_filter(text, encoding))
