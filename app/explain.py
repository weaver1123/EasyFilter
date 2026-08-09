"""中文解读：把规则块的逐行内容翻译成中文解释与整块结论。

纯函数、无 GUI 依赖，便于单测。指令解释集中在 CONDITION_EXPLAIN /
STYLE_EXPLAIN；示例物品反推逻辑供预览区与解读区共用（infer_example_names）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from app.editor import StyleEditor
from app.mapper import CnMapper
from app.parser import FilterBlock, FilterDocument
from app.styles import parse_color, parse_custom_sound, parse_map_icon, parse_sound

_QUOTED_TOKEN = re.compile(r'"([^"]*)"|(\S+)')

# 条件指令 → 中文名
CONDITION_CN: dict[str, str] = {
    "Show": "显示",
    "Hide": "隐藏",
    "Class": "物品类别",
    "BaseType": "物品基底类型",
    "Rarity": "稀有度",
    "ItemLevel": "物品等级",
    "DropLevel": "掉落等级",
    "AreaLevel": "区域等级",
    "StackSize": "堆叠数量",
    "Quality": "品质",
    "Width": "宽度",
    "Height": "高度",
    "Corrupted": "已腐化",
    "ShaperItem": "塑界物品",
    "ElderItem": "裂界物品",
    "MapTier": "地图阶数",
    "Sockets": "插槽数量",
    "LinkedSockets": "已连接插槽",
    "SocketGroup": "插槽组合",
    "GemLevel": "宝石等级",
    "Identified": "已鉴定",
    "SynthesisedItem": "合成物品",
    "FracturedItem": "破裂物品",
    "AlternateQuality": "替代品质",
    "Replica": "仿品",
    "AnyEnchantment": "带有附魔",
    "HasExplicitMod": "含有显式词缀",
    "HasInfluence": "带有势力影响",
    "MapSeries": "地图系列",
}

# 样式指令 → 中文名
STYLE_CN: dict[str, str] = {
    "SetTextColor": "文字颜色",
    "SetBackgroundColor": "背景颜色",
    "SetBorderColor": "边框颜色",
    "SetFontSize": "字体大小",
    "PlayAlertSoundPositional": "提示音（带方位）",
    "PlayAlertSound": "提示音",
    "CustomAlertSound": "自定义提示音",
    "DisableDropSound": "禁用掉落音效",
    "SetMapIcon": "地图图标",
    "SetMinimapIcon": "小地图图标",
    "SetBeam": "光柱",
    "SetWaypointBeam": "传送点光柱",
    "SetCornerText": "角落文字",
    "SetTownText": "城镇文字",
    "PlayEffect": "光柱特效",
    "MinimapIcon": "小地图图标",
}

CONDITION_EXPLAIN: dict[str, str] = {
    "Class": "限制为该物品类别",
    "BaseType": "限制为该基底物品",
    "Rarity": "限定稀有度",
    "ItemLevel": "物品等级需满足",
    "DropLevel": "掉落等级需满足",
    "AreaLevel": "区域等级需满足",
    "StackSize": "堆叠数量需满足",
    "Quality": "品质需满足",
    "Corrupted": "需为已腐化物品",
    "ShaperItem": "需为塑界物品",
    "ElderItem": "需为裂界物品",
    "MapTier": "地图阶数需满足",
    "Sockets": "插槽数量需满足",
    "LinkedSockets": "已连接插槽数量需满足",
    "Identified": "需为已鉴定物品",
}

STYLE_EXPLAIN: dict[str, str] = {
    "SetTextColor": "设置物品名文字颜色",
    "SetBackgroundColor": "设置物品名背景色块",
    "SetBorderColor": "设置物品名边框颜色",
    "SetFontSize": "设置物品名字号",
    "PlayAlertSoundPositional": "播放带方位提示音",
    "PlayAlertSound": "播放提示音",
    "CustomAlertSound": "播放自定义音频文件",
    "DisableDropSound": "静音该物品（不播放掉落音效）",
    "SetMapIcon": "设置地图图标",
    "SetMinimapIcon": "设置小地图图标",
    "SetBeam": "设置掉落光柱",
    "SetWaypointBeam": "设置传送点光柱",
    "SetCornerText": "设置角落提示文字",
    "SetTownText": "设置城镇提示文字",
    "PlayEffect": "设置掉落光柱（彩色光束）",
    "MinimapIcon": "设置小地图图标",
}

_RARITY_CN = {
    "normal": "普通",
    "magic": "魔法",
    "rare": "稀有",
    "unique": "传说",
    "currency": "通货",
    "quest": "任务",
}


@dataclass
class ExplainLine:
    directive: str
    cn: str
    value_raw: str
    value_cn: str = ""
    note: str = ""
    known: bool = True
    is_style: bool = False
    lineno: int = -1


@dataclass
class BlockExplanation:
    show: bool = True
    lines: list[ExplainLine] = field(default_factory=list)
    conclusion: str = ""
    example_names: list[str] = field(default_factory=list)


def _strip_quotes(v: str) -> str:
    return v.strip().strip('"').strip("'")


def _translate_item_value(value: str, mapper: CnMapper) -> str:
    parts = [_strip_quotes(p) for p in value.split()]
    translated = []
    unknown = []
    for p in parts:
        cn = mapper.lookup(p)
        if cn:
            translated.append(cn)
        else:
            unknown.append(p)
    if not translated:
        return "、".join(parts)
    result = "、".join(translated)
    if unknown:
        result += f"（原文：{'、'.join(unknown)}）"
    return result


def _color_hex(args: str) -> str:
    c = parse_color(args)
    if not c:
        return args
    r, g, b, a = c
    if a == 255:
        return f"RGB({r},{g},{b})"
    return f"RGBA({r},{g},{b},{a})"


def _value_cn(directive: str, value: str, mapper: CnMapper) -> str:
    if directive in ("Class", "BaseType"):
        return _translate_item_value(value, mapper)
    if directive == "Rarity":
        key = value.strip().lower()
        if key in _RARITY_CN:
            cn = _RARITY_CN[key]
            neg = value.strip().startswith("Not")
            return f"{'非' if neg else ''}{cn}"
        return value.strip()
    if directive in ("ItemLevel", "DropLevel", "AreaLevel", "StackSize", "Quality", "MapTier", "Sockets", "GemLevel"):
        return value.strip()
    if directive in ("SetTextColor", "SetBackgroundColor", "SetBorderColor"):
        return _color_hex(value)
    if directive == "SetFontSize":
        return f"{value.strip()} 号"
    if directive in ("PlayAlertSound", "PlayAlertSoundPositional"):
        s = parse_sound(value)
        if s:
            vol = f"，音量 {s.volume}" if s.has_volume else ""
            return f"ID {s.id}{vol}"
        return value.strip()
    if directive == "CustomAlertSound":
        s = parse_custom_sound(value)
        if s:
            return s.custom_path
        return value.strip()
    if directive == "PlayEffect":
        return f"{value.strip()}色光柱"
    if directive == "MinimapIcon":
        icon = parse_map_icon(value)
        if icon:
            size_cn = {0: "小", 1: "中", 2: "大"}.get(icon.size, str(icon.size))
            return f"{size_cn}号 {icon.color} {icon.shape}"
        return value.strip()
    return value.strip()


def infer_example_names(doc: FilterDocument, block: FilterBlock, max_cards: int = 6) -> list[str]:
    """根据块条件反推代表物品名（英文原词，展示时由调用方翻译）。

    BaseType 按引号感知分词，带引号的多词名作为一个整体。
    """
    names: list[str] = []
    for directive, value in doc.condition_items(block):
        if directive == "BaseType":
            for tok in _QUOTED_TOKEN.findall(value):
                name = (tok[0] or tok[1]).strip()
                if name:
                    names.append(name)
    if len(names) > max_cards:
        names = names[:max_cards]
    if not names:
        for directive, value in doc.condition_items(block):
            if directive == "Class":
                names.append(_strip_quotes(value))
    if not names:
        names = ["示例传奇装备"]
    return names


def explain_block(doc: FilterDocument, block: FilterBlock, mapper: CnMapper) -> BlockExplanation:
    """生成选中块的整块中文解读。"""
    editor = StyleEditor(doc)
    expl = BlockExplanation(show=block.is_show)
    all_cn = {**CONDITION_CN, **STYLE_CN}
    explain_map = {**CONDITION_EXPLAIN, **STYLE_EXPLAIN}

    for directive, value in doc.condition_items(block):
        known = directive in CONDITION_CN or directive in ("Show", "Hide")
        expl.lines.append(ExplainLine(
            directive=directive,
            cn=all_cn.get(directive, directive),
            value_raw=value,
            value_cn=_value_cn(directive, value, mapper) if known else "",
            note=CONDITION_EXPLAIN.get(directive, ""),
            known=known,
        ))

    for ln in block.styles:
        code = doc.lines[ln].text.split("#", 1)[0].strip()
        parts = code.split(None, 1)
        directive = doc.lines[ln].directive
        value = parts[1].strip() if len(parts) == 2 else ""
        known = directive in STYLE_CN
        expl.lines.append(ExplainLine(
            directive=directive,
            cn=all_cn.get(directive, directive),
            value_raw=value,
            value_cn=_value_cn(directive, value, mapper) if known else "",
            note=STYLE_EXPLAIN.get(directive, ""),
            known=known,
            is_style=True,
            lineno=ln,
        ))

    for ln in block.passthrough:
        text = doc.lines[ln].text.strip()
        if not text:
            continue
        directive = doc.lines[ln].directive
        code = text.split("#", 1)[0].strip()
        parts = code.split(None, 1)
        value = parts[1].strip() if len(parts) == 2 else ""
        expl.lines.append(ExplainLine(
            directive=directive or code,
            cn=directive or code,
            value_raw=value,
            known=False,
            is_style=True,
            lineno=ln,
        ))

    expl.example_names = infer_example_names(doc, block)
    expl.conclusion = _conclusion(expl, mapper)
    return expl


def _conclusion(expl: BlockExplanation, mapper: CnMapper) -> str:
    head = "显示" if expl.show else "隐藏"
    features = []
    for line in expl.lines:
        if not line.known:
            continue
        if line.is_style:
            if line.directive == "SetTextColor" and line.value_cn:
                features.append(f"文字颜色为 {line.value_cn}")
            elif line.directive == "SetFontSize" and line.value_cn:
                features.append(f"字号 {line.value_cn}")
            elif line.directive == "SetBackgroundColor" and line.value_cn:
                features.append(f"带背景色 {line.value_cn}")
            elif line.directive in ("PlayAlertSound", "PlayAlertSoundPositional", "CustomAlertSound"):
                features.append("并播放提示音")
            elif line.directive == "DisableDropSound":
                features.append("静音（无掉落音效）")
            elif line.directive == "SetBeam":
                features.append("带掉落光柱")
            elif line.directive == "PlayEffect":
                features.append(f"带{line.value_cn}")
            elif line.directive == "MinimapIcon":
                features.append("并显示小地图图标")
        else:
            if line.directive in ("Class", "BaseType") and line.value_cn:
                features.append(f"物品为 {line.value_cn}")
            elif line.directive == "Rarity" and line.value_cn:
                features.append(f"稀有度为 {line.value_cn}")
            elif line.directive == "ItemLevel" and line.value_cn:
                features.append(f"物品等级 ≥ {line.value_cn}")
            elif line.directive == "MapTier" and line.value_cn:
                features.append(f"地图阶数 {line.value_cn}")
    condition_part = "满足上述条件时" if expl.lines else "无条件"
    if features:
        return f"当{condition_part}：{head}{'，'.join(features)}。"
    return f"当{condition_part}：{head}。"
