"""样式数据模型与指令解析/序列化。

统一内部表示：
- 颜色：RGBA（各通道 0-255），alpha=255 时序列化省略 A。
- 字号：整数 1-60。
- 音效：ID（1-50）+ 音量（0-300）。
- 特效：光柱（PlayEffect 命名颜色）+ 小地图图标（MinimapIcon 尺寸/颜色/形状）。

序列化严格按 PoE 过滤器语法：
  SetTextColor R G B [A]
  SetBackgroundColor R G B [A]
  SetBorderColor R G B [A]
  SetFontSize N
  PlayAlertSoundPositional ID [Volume]   （无位置版本：PlayAlertSound）
  DisableDropSound
  PlayEffect Color
  MinimapIcon Size Color Shape
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Union

from app.config import FONT_SIZE_MAX, FONT_SIZE_MIN, SOUND_ID_MAX, SOUND_ID_MIN, VOLUME_MAX, VOLUME_MIN

Color = tuple[int, int, int, int]  # RGBA 0-255

# 指令 → 参数解析器
_COLOR_RE = re.compile(r"^\s*(\d{1,3})\s+(\d{1,3})\s+(\d{1,3})(?:\s+(\d{1,3}))?\s*$")

# 特效（光柱 / 小地图图标）命名颜色（PoE 过滤器标准）
EFFECT_COLORS = (
    "Red", "Green", "Blue", "Brown", "White", "Yellow",
    "Cyan", "Grey", "Orange", "Pink", "Purple",
)

MAP_ICON_SIZES = (0, 1, 2)

MAP_ICON_SHAPES = (
    "Circle", "Diamond", "Hexagon", "Square", "Star", "Triangle",
    "Cross", "Moon", "Raindrop", "Kite", "Pentagon", "UpsideDownHouse",
)

# 命名颜色 → RGB（预览光柱渲染用，alpha 固定 255）
EFFECT_COLOR_RGB: dict[str, Color] = {
    "Red": (255, 70, 70, 255),
    "Green": (60, 220, 80, 255),
    "Blue": (70, 130, 255, 255),
    "Brown": (150, 95, 55, 255),
    "White": (255, 255, 255, 255),
    "Yellow": (255, 220, 70, 255),
    "Cyan": (70, 220, 255, 255),
    "Grey": (150, 150, 150, 255),
    "Orange": (255, 155, 45, 255),
    "Pink": (255, 90, 170, 255),
    "Purple": (185, 70, 255, 255),
}


@dataclass
class MapIcon:
    """小地图图标：尺寸(0-2)/颜色/形状。"""
    size: int
    color: str
    shape: str

    def to_text(self) -> str:
        return f"{self.size} {self.color} {self.shape}"


@dataclass
class Effect:
    """特效设置：光柱颜色（None=无光柱）+ 小地图图标（None=无图标）。"""
    play_effect: Optional[str] = None
    map_icon: Optional[MapIcon] = None


@dataclass
class Sound:
    id: int
    volume: int = 0  # 缺省音量时内部用 0 表示未指定
    positional: bool = True
    has_volume: bool = False
    kind: str = "builtin"  # builtin | custom
    custom_path: str = ""  # kind=custom 时的相对路径

    def __post_init__(self):
        if self.has_volume:
            return
        if self.volume:
            self.has_volume = True
        else:
            self.volume = 0


def clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def color_to_text(c: Color) -> str:
    r, g, b, a = c
    if a == 255:
        return f"{r} {g} {b}"
    return f"{r} {g} {b} {a}"


def parse_color(args: str) -> Optional[Color]:
    m = _COLOR_RE.match(args)
    if not m:
        return None
    r, g, b = (int(m.group(i)) for i in (1, 2, 3))
    a = int(m.group(4)) if m.group(4) is not None else 255
    if not all(0 <= v <= 255 for v in (r, g, b, a)):
        return None
    return (r, g, b, a)


def parse_font_size(args: str) -> Optional[int]:
    try:
        n = int(args.strip())
    except ValueError:
        return None
    return n


def parse_sound(args: str) -> Optional[Sound]:
    parts = args.split()
    if not parts:
        return None
    try:
        sid = int(parts[0])
    except ValueError:
        return None
    has_vol = len(parts) >= 2
    try:
        vol = int(parts[1]) if has_vol else 0
    except ValueError:
        has_vol = False
        vol = 0
    if not (SOUND_ID_MIN <= sid <= SOUND_ID_MAX):
        return None
    return Sound(id=sid, volume=vol, positional=True, has_volume=has_vol)


def parse_play_effect(args: str) -> Optional[str]:
    """解析 PlayEffect 参数，返回命名颜色（如 Red）。非法时返回 None。"""
    parts = args.split()
    if len(parts) < 1:
        return None
    color = parts[0]
    if color in EFFECT_COLORS:
        return color
    return None


def parse_map_icon(args: str) -> Optional[MapIcon]:
    """解析 MinimapIcon 参数（Size Color Shape），非法时返回 None。"""
    parts = args.split()
    if len(parts) != 3:
        return None
    size_s, color, shape = parts
    if size_s not in ("0", "1", "2"):
        return None
    if color not in EFFECT_COLORS or shape not in MAP_ICON_SHAPES:
        return None
    return MapIcon(size=int(size_s), color=color, shape=shape)


def parse_custom_sound(args: str) -> Optional[Sound]:
    """解析 CustomAlertSound 参数：去引号，剥离可选尾随音量。

    兼容 `"剑心音效/卡兰德的魔镜.mp3" 300` 这类写法（部分过滤器的非标准音量后缀）。
    """
    args = args.strip()
    if not args:
        return None
    path = args
    volume = 0
    if args.startswith('"'):
        end = args.find('"', 1)
        if end == -1:
            return None
        path = args[1:end].strip()
        rest = args[end + 1:].strip()
        if rest:
            try:
                volume = int(rest)
            except ValueError:
                volume = 0
    else:
        parts = args.split()
        if len(parts) >= 2:
            try:
                volume = int(parts[-1])
                path = " ".join(parts[:-1]).strip()
            except ValueError:
                pass
    if not path:
        return None
    return Sound(id=0, kind="custom", custom_path=path, volume=volume, has_volume=bool(volume))


def sound_to_text(s: Sound) -> str:
    if s.kind == "custom":
        return s.custom_path or ""
    if s.has_volume:
        return f"{s.id} {s.volume}"
    return str(s.id)


# 不同样式指令 → 参数构造器（v1 可编辑范围）
def make_color_line(directive: str, c: Color) -> str:
    return f"{directive} {color_to_text(c)}"


def make_font_size_line(size: int) -> str:
    return f"SetFontSize {clamp(size, FONT_SIZE_MIN, FONT_SIZE_MAX)}"


def make_sound_line(s: Sound, positional: bool = True) -> str:
    if s.kind == "custom":
        # PoE 的 CustomAlertSound 参数是带引号的字符串（可含路径/空格/分号分隔多文件）
        return f'CustomAlertSound "{sound_to_text(s)}"'
    directive = "PlayAlertSoundPositional" if positional else "PlayAlertSound"
    return f"{directive} {sound_to_text(s)}"


def make_disable_drop_sound() -> str:
    return "DisableDropSound"


def make_play_effect_line(color: str) -> str:
    return f"PlayEffect {color}"


def make_map_icon_line(icon: MapIcon) -> str:
    return f"MinimapIcon {icon.to_text()}"


def build_style_line(directive: str, value: Union[Color, int, Sound, str, MapIcon]) -> str:
    """把内部表示序列化为完整样式指令行（含注释剥离后的写法）。"""
    if directive == "SetTextColor":
        return make_color_line(directive, value)
    if directive == "SetBackgroundColor":
        return make_color_line(directive, value)
    if directive == "SetBorderColor":
        return make_color_line(directive, value)
    if directive == "SetFontSize":
        return make_font_size_line(int(value))
    if directive in ("PlayAlertSound", "PlayAlertSoundPositional", "CustomAlertSound"):
        positional = directive == "PlayAlertSoundPositional"
        return make_sound_line(value, positional=positional)
    if directive == "PlayEffect":
        return make_play_effect_line(str(value))
    if directive == "MinimapIcon":
        return make_map_icon_line(value)
    raise ValueError(f"不支持的样式指令: {directive}")
