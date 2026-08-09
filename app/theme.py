"""主题系统：主题模型、槽位解析、一键应用（单步撤销）、主题库管理。

主题 = 名称/作者/说明 + 各槽位（货币/地图/命运卡/装备/其他）风格 + 可选全局样式。
应用走编辑内核（apply_grouped），条件行保持只读。
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.config import Config
from app.editor import StyleEditor
from app.grouping import KINDS, categorize
from app.intent import StyleIntent, apply_intent, apply_intent_global
from app.mapper import CnMapper
from app.parser import FilterDocument
from app.paths import resources_dir
from app.sound_deploy import ensure_custom_sound
from app.styles import (Color, Effect, MapIcon, Sound, parse_color,
                        parse_custom_sound, parse_font_size, parse_map_icon,
                        parse_play_effect, parse_sound)

THEME_FORMAT = "easyfilter-theme"
THEME_VERSION = 1

_resources_dir = resources_dir()

_INVALID = "主题数据格式不正确"
_FIND_ERR = "没有找到主题「{name}」"


@dataclass
class Theme:
    name: str
    author: str = ""
    description: str = ""
    slots: dict[str, StyleIntent] = field(default_factory=dict)
    global_intent: StyleIntent = field(default_factory=StyleIntent)

    def slot(self, kind: str) -> StyleIntent:
        return self.slots.get(kind) or StyleIntent()


@dataclass
class ThemePlan:
    """应用前的受影响统计。"""
    per_slot: dict[str, list[int]] = field(default_factory=dict)
    unmatched: int = 0
    total_blocks: int = 0


@dataclass
class ThemeApplyResult:
    applied_lines: int = 0
    affected_blocks: int = 0
    unmatched: int = 0


# ------------------------------------------------------------------ 序列化
def sound_to_dict(s: Sound) -> dict:
    return {
        "id": s.id,
        "volume": s.volume,
        "positional": s.positional,
        "has_volume": s.has_volume,
        "kind": s.kind,
        "custom_path": s.custom_path,
    }


def sound_from_dict(d: dict) -> Optional[Sound]:
    try:
        kind = d.get("kind", "builtin")
        if kind == "custom":
            s = parse_custom_sound(str(d.get("custom_path", "")))
            return s
        s = parse_sound(f"{d.get('id', '')} {d.get('volume', '')}".strip())
        if s is None:
            return None
        s.positional = bool(d.get("positional", True))
        s.has_volume = bool(d.get("has_volume", False))
        if not s.has_volume:
            s.volume = 0
        return s
    except (TypeError, ValueError):
        return None


def color_to_list(c: Color) -> list[int]:
    return list(c)


def color_from_list(v) -> Optional[Color]:
    if not isinstance(v, (list, tuple)) or len(v) != 4:
        return None
    try:
        r, g, b, a = (int(x) for x in v)
    except (TypeError, ValueError):
        return None
    if not all(0 <= x <= 255 for x in (r, g, b, a)):
        return None
    return (r, g, b, a)


def effect_to_dict(effect: Effect) -> dict:
    out = {}
    if effect.play_effect is not None:
        out["play_effect"] = effect.play_effect
    if effect.map_icon is not None:
        out["map_icon"] = {
            "size": int(effect.map_icon.size),
            "color": effect.map_icon.color,
            "shape": effect.map_icon.shape,
        }
    return out


def effect_from_dict(d: dict) -> Optional[Effect]:
    if not isinstance(d, dict):
        return None
    effect = Effect()
    pe = d.get("play_effect")
    if isinstance(pe, str):
        parsed_pe = parse_play_effect(pe)
        if parsed_pe is not None:
            effect.play_effect = parsed_pe
    raw_icon = d.get("map_icon")
    if isinstance(raw_icon, dict):
        icon = parse_map_icon(
            f"{raw_icon.get('size', '')} {raw_icon.get('color', '')} {raw_icon.get('shape', '')}".strip())
        if icon is not None:
            effect.map_icon = icon
    return effect if not (effect.play_effect is None and effect.map_icon is None) else None


def intent_to_dict(intent: StyleIntent) -> dict:
    out = {}
    if intent.text_color is not None:
        out["text_color"] = color_to_list(intent.text_color)
    if intent.bg_color is not None:
        out["bg_color"] = color_to_list(intent.bg_color)
    if intent.border_color is not None:
        out["border_color"] = color_to_list(intent.border_color)
    if intent.font_size is not None:
        out["font_size"] = int(intent.font_size)
    if intent.sound is not None:
        out["sound"] = sound_to_dict(intent.sound)
    if intent.effect is not None:
        out["effect"] = effect_to_dict(intent.effect)
    return out


def intent_from_dict(d: dict) -> StyleIntent:
    intent = StyleIntent()
    if "text_color" in d:
        intent.text_color = color_from_list(d["text_color"])
    if "bg_color" in d:
        intent.bg_color = color_from_list(d["bg_color"])
    if "border_color" in d:
        intent.border_color = color_from_list(d["border_color"])
    fs = d.get("font_size")
    if isinstance(fs, int):
        intent.font_size = fs
    if "sound" in d:
        intent.sound = sound_from_dict(d["sound"])
    if "effect" in d:
        intent.effect = effect_from_dict(d["effect"])
    return intent


def theme_to_dict(theme: Theme) -> dict:
    slots = {}
    for kind in KINDS:
        intent = theme.slots.get(kind)
        if intent and not intent.is_empty():
            slots[kind] = intent_to_dict(intent)
    return {
        "format": THEME_FORMAT,
        "format_version": THEME_VERSION,
        "name": theme.name,
        "author": theme.author,
        "description": theme.description,
        "slots": slots,
        "global": intent_to_dict(theme.global_intent),
    }


def theme_from_dict(data: dict) -> tuple[Optional[Theme], Optional[str]]:
    """解析主题。返回 (主题, 错误中文信息)。"""
    if not isinstance(data, dict):
        return None, _INVALID
    if data.get("format") != THEME_FORMAT:
        return None, "未知的主题格式，可能来自不兼容版本"
    name = str(data.get("name", "")).strip()
    if not name:
        return None, "主题缺少名称"
    slots = {}
    raw_slots = data.get("slots", {})
    if isinstance(raw_slots, dict):
        for kind, raw in raw_slots.items():
            if isinstance(raw, dict):
                intent = intent_from_dict(raw)
                if not intent.is_empty():
                    slots[kind] = intent
    global_intent = intent_from_dict(data.get("global", {})) if isinstance(data.get("global"), dict) else StyleIntent()
    theme = Theme(
        name=name,
        author=str(data.get("author", "")).strip(),
        description=str(data.get("description", "")).strip(),
        slots=slots,
        global_intent=global_intent,
    )
    return theme, None


# ------------------------------------------------------------------ 槽位与应用
def resolve_slots(doc: FilterDocument, mapper: CnMapper) -> dict[str, list[int]]:
    """每个槽位命中的块索引列表（复用规则树分类，单一来源）。"""
    out = {k: [] for k in KINDS}
    for block in doc.blocks:
        kind = categorize(doc, block, mapper)
        if kind not in out:
            kind = KINDS[-1]
        out[kind].append(block.index)
    return out


def plan_theme(doc: FilterDocument, theme: Theme, mapper: CnMapper) -> ThemePlan:
    """应用前统计：每槽位命中块数、未受影响块数。"""
    slots = resolve_slots(doc, mapper)
    plan = ThemePlan(per_slot={}, unmatched=0, total_blocks=len(doc.blocks))
    for kind in KINDS:
        intent = theme.slot(kind)
        if intent.is_empty():
            continue
        plan.per_slot[kind] = slots.get(kind, [])
    matched = {i for hits in plan.per_slot.values() for i in hits}
    plan.unmatched = len(doc.blocks) - len(matched)
    return plan


def _remap_intent_sound(intent: StyleIntent, config: Config, filter_dir: Path) -> StyleIntent:
    """把一条意图里的自定义音效引用物化到过滤器目录（无自定义音效时原样返回）。"""
    if intent.sound is None or intent.sound.kind != "custom":
        return intent
    new_sound = ensure_custom_sound(config, filter_dir, intent.sound)
    if new_sound.custom_path == intent.sound.custom_path:
        return intent
    new_intent = copy.copy(intent)
    new_intent.sound = new_sound
    return new_intent


def materialize_theme_sounds(theme: Theme, config: Config, filter_dir: Path) -> Theme:
    """把主题中全部自定义音效引用校验/物化到过滤器目录。

    返回新 Theme（不修改原对象）；任一引用无法物化时抛 WritebackError。
    """
    return Theme(
        name=theme.name,
        author=theme.author,
        description=theme.description,
        slots={k: _remap_intent_sound(v, config, filter_dir) for k, v in theme.slots.items()},
        global_intent=_remap_intent_sound(theme.global_intent, config, filter_dir),
    )


def apply_theme(editor: StyleEditor, theme: Theme, mapper: CnMapper,
                config: Config | None = None,
                filter_dir: Path | None = None) -> ThemeApplyResult:
    """一键应用主题（单步撤销）。返回应用统计。

    传入 config/filter_dir 时，应用前先把主题中的自定义音效校验并物化到
    过滤器目录，避免写回时才因文件缺失而失败。
    """
    result = ThemeApplyResult()
    if config is not None and filter_dir is not None:
        theme = materialize_theme_sounds(theme, config, filter_dir)
    slots = resolve_slots(editor.doc, mapper)
    matched: set[int] = set()

    def _run() -> int:
        total = 0
        total += apply_intent_global(editor, theme.global_intent)
        for kind in KINDS:
            intent = theme.slot(kind)
            if intent.is_empty():
                continue
            indices = slots.get(kind, [])
            if indices:
                total += apply_intent(editor, indices, intent)
                result.affected_blocks += len(indices)
                matched.update(indices)
        return total

    result.applied_lines = editor.apply_grouped(_run, description=f"应用主题「{theme.name}」")
    result.unmatched = len(editor.doc.blocks) - len(matched)
    return result


# ------------------------------------------------------------------ 主题库
def _slug(name: str) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    return s or "theme"


class ThemeLibrary:
    """内置主题（resources/themes.json，只读）+ 用户主题（data_dir/themes）。"""

    def __init__(self, config: Config | None = None):
        self.config = config
        self._builtin: list[Theme] | None = None

    # ---- 内置 ----------------------------------------------------------
    @property
    def builtin(self) -> list[Theme]:
        if self._builtin is None:
            self._builtin = self._load_builtin()
        return self._builtin

    def _load_builtin(self) -> list[Theme]:
        themes = []
        path = _resources_dir / "themes.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return themes
        for item in raw if isinstance(raw, list) else []:
            theme, err = theme_from_dict(item)
            if theme is None:
                continue
            theme.author = theme.author or "EasyFilter 内置"
            themes.append(theme)
        return themes

    # ---- 用户库 ----------------------------------------------------------
    def user_dir(self) -> Path:
        if self.config is None:
            return Path(_resources_dir).parent / "user_themes"
        return self.config.themes_dir

    def list_user(self) -> list[Theme]:
        themes = []
        for path in sorted(self.user_dir().glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            theme, _err = theme_from_dict(data)
            if theme is not None:
                themes.append(theme)
        return themes

    def list_themes(self) -> list[Theme]:
        return self.builtin + self.list_user()

    def get(self, name: str) -> Optional[Theme]:
        for theme in self.list_themes():
            if theme.name == name:
                return theme
        return None

    def save(self, theme: Theme) -> None:
        path = self.user_dir() / f"{_slug(theme.name)}.json"
        try:
            self.user_dir().mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(theme_to_dict(theme), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            raise

    def remove(self, name: str) -> bool:
        path = self.user_dir() / f"{_slug(name)}.json"
        if not path.exists():
            return False
        path.unlink()
        return True

    def rename(self, old_name: str, new_name: str) -> bool:
        theme = self.get(old_name)
        if theme is None or self.is_builtin(old_name):
            return False
        theme.name = new_name
        self.remove(old_name)
        self.save(theme)
        return True

    def is_builtin(self, name: str) -> bool:
        return any(t.name == name for t in self.builtin)
