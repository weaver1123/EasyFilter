"""高层编辑意图：主题/宏/配置码共用的"一组样式修改"表示与应用。

StyleIntent 描述"目标块应当变成什么样"：只包含非 None 的字段才会被应用。
统一走编辑内核（set_blocks* / set_global*），保证撤销一致。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.editor import StyleEditor
from app.styles import Color, Effect, Sound

_DIRECTIVE_COLOR = ("SetTextColor", "SetBackgroundColor", "SetBorderColor")


@dataclass
class StyleIntent:
    text_color: Optional[Color] = None
    bg_color: Optional[Color] = None
    border_color: Optional[Color] = None
    font_size: Optional[int] = None
    sound: Optional[Sound] = None
    effect: Optional[Effect] = None

    def is_empty(self) -> bool:
        return (
            self.text_color is None
            and self.bg_color is None
            and self.border_color is None
            and self.font_size is None
            and self.sound is None
            and self.effect is None
        )


def apply_intent(editor: StyleEditor, block_indices: list[int], intent: StyleIntent) -> int:
    """把意图应用到若干块。返回修改的行数。"""
    if not block_indices:
        return 0
    total = 0
    if intent.text_color is not None:
        total += editor.set_blocks(block_indices, "SetTextColor", intent.text_color)
    if intent.bg_color is not None:
        total += editor.set_blocks(block_indices, "SetBackgroundColor", intent.bg_color)
    if intent.border_color is not None:
        total += editor.set_blocks(block_indices, "SetBorderColor", intent.border_color)
    if intent.font_size is not None:
        total += editor.set_blocks(block_indices, "SetFontSize", intent.font_size)
    if intent.sound is not None:
        total += editor.set_blocks_sound(block_indices, intent.sound)
    if intent.effect is not None:
        total += apply_effect(editor, block_indices, intent.effect)
    return total


def apply_effect(editor: StyleEditor, block_indices: list[int], effect: Effect) -> int:
    """把特效意图应用到若干块：只处理非 None 字段。"""
    total = 0
    if effect.play_effect is not None:
        total += editor.set_blocks(block_indices, "PlayEffect", effect.play_effect)
    if effect.map_icon is not None:
        total += editor.set_blocks(block_indices, "MinimapIcon", effect.map_icon)
    return total


def apply_intent_global(editor: StyleEditor, intent: StyleIntent) -> int:
    """把意图应用到全局指令。返回修改的行数。"""
    total = 0
    if intent.text_color is not None:
        total += editor.set_global("SetTextColor", intent.text_color)
    if intent.bg_color is not None:
        total += editor.set_global("SetBackgroundColor", intent.bg_color)
    if intent.border_color is not None:
        total += editor.set_global("SetBorderColor", intent.border_color)
    if intent.font_size is not None:
        total += editor.set_global("SetFontSize", intent.font_size)
    if intent.sound is not None:
        total += editor.set_global_sound(intent.sound)
    if intent.effect is not None:
        if intent.effect.play_effect is not None:
            total += editor.set_global("PlayEffect", intent.effect.play_effect)
        if intent.effect.map_icon is not None:
            total += editor.set_global("MinimapIcon", intent.effect.map_icon)
    return total
