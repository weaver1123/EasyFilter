"""分享包：换肤方案导出/导入/按条件签名匹配/一键应用。

包格式（JSON）：
- format / format_version：格式标识与版本。
- meta：名称、作者、说明、创建时间、工具版本。
- summary：可选，与"导入前原样"备份相比改动块数统计。
- global：全局样式 [(指令, 参数)]。
- blocks：逐块 { label, signature, styles }，signature 用于跨文件匹配。

应用走编辑内核（apply_grouped 单次撤销），条件行不被触碰。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from app.config import APP_VERSION, Config
from app.editor import StyleEditor
from app.parser import FilterDocument
from app.sound_deploy import ensure_custom_sound
from app.styles import parse_color, parse_custom_sound, parse_font_size, parse_map_icon, parse_play_effect, parse_sound

PACKAGE_FORMAT = "easyfilter-share"
PACKAGE_VERSION = 1

_COLOR_DIRECTIVES = ("SetTextColor", "SetBackgroundColor", "SetBorderColor")
_SOUND_DIRECTIVES = ("PlayAlertSoundPositional", "PlayAlertSound")


@dataclass
class ApplySummary:
    matched_blocks: int = 0
    applied_styles: int = 0
    skipped_styles: int = 0
    skipped_directives: list[str] = field(default_factory=list)
    unmatched_pkg: int = 0


def _normalize_value(value: str) -> str:
    return " ".join(value.split())


def block_signature(doc: FilterDocument, block) -> list[list[str]]:
    """条件签名：[(指令, 规范化值)]，作为跨文件匹配键。"""
    sig = []
    for directive, value in doc.condition_items(block):
        sig.append([directive, _normalize_value(value)])
    return sig


def block_styles(doc: FilterDocument, block) -> list[list[str]]:
    """当前样式快照：[(指令, 原始参数)]。"""
    styles = []
    for ln in block.styles:
        code = doc.lines[ln].text.split("#", 1)[0].strip()
        parts = code.split(None, 1)
        directive = doc.lines[ln].directive
        args = parts[1].strip() if len(parts) == 2 else ""
        styles.append([directive, args])
    return styles


def diff_summary(doc: FilterDocument, config: Config) -> Optional[dict]:
    """与"导入前原样"备份相比的改动块统计（无备份返回 None）。"""
    from app.backup import BackupStore
    from app.encoding import decode_filter
    from app.parser import parse_filter_text

    store = BackupStore(config)
    target = None
    for rec in store.list_backups():
        if rec.note == "导入前原样":
            target = rec
            break
    if target is None:
        return None
    try:
        text, enc = decode_filter(target.backup_path.read_bytes())
        orig = parse_filter_text(text, encoding=enc)
    except Exception:  # noqa: BLE001
        return None
    if len(orig.blocks) != len(doc.blocks):
        return None
    changed = 0
    for i, block in enumerate(doc.blocks):
        if block_styles(doc, block) != block_styles(orig, orig.blocks[i]):
            changed += 1
    return {"changed_blocks": changed, "total_blocks": len(doc.blocks)}


def export_package(doc: FilterDocument, config: Config, meta: dict) -> dict:
    """导出换肤方案包（dict，尚未序列化）。"""
    global_styles: list[list[str]] = []
    blocks = []
    for block in doc.blocks:
        styles = block_styles(doc, block)
        blocks.append({
            "label": block.kind_label,
            "signature": block_signature(doc, block),
            "styles": styles,
        })
    return {
        "format": PACKAGE_FORMAT,
        "format_version": PACKAGE_VERSION,
        "meta": {
            "name": str(meta.get("name", "")).strip() or "未命名方案",
            "author": str(meta.get("author", "")).strip(),
            "description": str(meta.get("description", "")).strip(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "app_version": APP_VERSION,
        },
        "summary": diff_summary(doc, config),
        "global": global_styles,
        "blocks": blocks,
    }


def encode_package(pkg: dict) -> bytes:
    return json.dumps(pkg, ensure_ascii=False, indent=2).encode("utf-8")


def decode_package(data: bytes) -> tuple[Optional[dict], Optional[str]]:
    """解析并校验包。返回 (包, 错误中文信息)。"""
    try:
        pkg = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "分享包不是有效的 JSON 文件"
    if not isinstance(pkg, dict):
        return None, "分享包结构不正确"
    if pkg.get("format") != PACKAGE_FORMAT:
        return None, "未知的分享包格式，可能来自不兼容版本"
    if not isinstance(pkg.get("blocks"), list):
        return None, "分享包缺少规则块数据"
    return pkg, None


def _parse_block_value(directive: str, args: str):
    if directive in _COLOR_DIRECTIVES:
        return parse_color(args)
    if directive == "SetFontSize":
        n = parse_font_size(args)
        return n
    if directive in _SOUND_DIRECTIVES:
        return parse_sound(args)
    if directive == "CustomAlertSound":
        return parse_custom_sound(args)
    if directive == "PlayEffect":
        return parse_play_effect(args)
    if directive == "MinimapIcon":
        return parse_map_icon(args)
    return None


def match_blocks(doc: FilterDocument, pkg: dict) -> tuple[list[list[int]], int]:
    """按条件签名匹配当前文档的块。

    返回 (matched: 每个包块命中的文档块索引列表, unmatched_pkg_count)。
    """
    doc_sigs = []
    for block in doc.blocks:
        sig = frozenset(tuple(x) for x in block_signature(doc, block))
        doc_sigs.append(sig)
    matched = []
    unmatched = 0
    for pblock in pkg.get("blocks", []):
        sig = frozenset(tuple(x) for x in pblock.get("signature", []))
        hits = [i for i, s in enumerate(doc_sigs) if s == sig]
        if hits:
            matched.append(hits)
        else:
            unmatched += 1
    return matched, unmatched


def _collect_custom_sound_fixes(pkg: dict, matched: list[list[int]],
                                config: Config, filter_dir) -> dict[str, str]:
    """物化匹配块样式中的自定义音效引用，返回 {原路径: 新相对路径}。

    任一引用无法从过滤器目录或音效库解析时抛 WritebackError（应用前拦截）。
    """
    fixes: dict[str, str] = {}
    for hits in matched:
        if not hits:
            continue
        try:
            styles = pkg["blocks"][hits[0]].get("styles", [])
        except (IndexError, TypeError, AttributeError):
            continue
        for directive, args in styles:
            if directive != "CustomAlertSound":
                continue
            snd = parse_custom_sound(str(args))
            if snd is None or snd.custom_path in fixes:
                continue
            new_snd = ensure_custom_sound(config, filter_dir, snd)
            if new_snd.custom_path != snd.custom_path:
                fixes[snd.custom_path] = new_snd.custom_path
    return fixes


def apply_package(editor: StyleEditor, pkg: dict, matched: list[list[int]],
                  config: Config | None = None,
                  filter_dir=None) -> ApplySummary:
    """把包中样式应用到匹配块（编辑内核，单次撤销）。返回应用摘要。

    传入 config/filter_dir 时，应用前先把匹配块中的自定义音效引用校验并
    物化到过滤器目录，避免写回时才因文件缺失而失败。
    """
    summary = ApplySummary(unmatched_pkg=len(pkg.get("blocks", [])) - len(matched))
    fixes: dict[str, str] = {}
    if config is not None and filter_dir is not None:
        fixes = _collect_custom_sound_fixes(pkg, matched, config, filter_dir)

    def _apply_styles_for(indices: list[int], styles) -> int:
        count = 0
        for directive, args in styles:
            if directive == "DisableDropSound":
                count += editor.remove_sound_blocks(indices)
                summary.applied_styles += 1
                continue
            value = _parse_block_value(directive, args)
            if value is None:
                if directive not in summary.skipped_directives:
                    summary.skipped_directives.append(directive)
                summary.skipped_styles += 1
                continue
            if directive in _COLOR_DIRECTIVES or directive in ("SetFontSize", "PlayEffect", "MinimapIcon"):
                count += editor.set_blocks(indices, directive, value)
            elif directive in _SOUND_DIRECTIVES:
                count += editor.set_blocks_sound(indices, value)
            elif directive == "CustomAlertSound":
                path = fixes.get(value.custom_path, value.custom_path)
                count += editor.set_blocks_custom_sound(indices, path)
            summary.applied_styles += 1
        return count

    def _run() -> int:
        total = 0
        for hits in matched:
            if not hits:
                continue
            summary.matched_blocks += len(hits)
            try:
                styles = pkg["blocks"][hits[0]].get("styles", [])
            except (IndexError, TypeError, AttributeError):
                continue
            total += _apply_styles_for(hits, styles)
        return total

    if not matched:
        return summary
    editor.apply_grouped(_run, description="应用分享包")
    return summary
