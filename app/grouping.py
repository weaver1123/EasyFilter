"""规则块分类：把块归入 货币/地图/命运卡/装备/宝石/其他 等槽位。

单一来源：规则树分组、主题槽位、批量宏的 slot 范围共用同一分类逻辑。
返回稳定的 kind 键（不随 UI 文案变化）；中文标签由 UI 层映射。

分类依据（优先级）：官方 trade items API 的每物品类别 > 过滤片断/暗金补充表
（resources/item_categories.json）> Class 指令 -> 块无条件时归入「其他」。
"""

from __future__ import annotations

import json
import re

from app.mapper import CnMapper
from app.parser import FilterBlock, FilterDocument
from app.paths import resources_dir

KIND_MAPS = "maps"
KIND_DIVINATION = "divination"
KIND_CURRENCY = "currency"
KIND_EQUIPMENT = "equipment"
KIND_GEMS = "gems"
KIND_OTHER = "other"

KINDS = (KIND_MAPS, KIND_DIVINATION, KIND_CURRENCY, KIND_EQUIPMENT, KIND_GEMS, KIND_OTHER)

_QUOTED_TOKEN = re.compile(r'"([^"]*)"|(\S+)')

_CAT_KIND = {
    "map": KIND_MAPS,
    "currency": KIND_CURRENCY,
    "gem": KIND_GEMS,
    "accessory": KIND_EQUIPMENT,
    "weapon": KIND_EQUIPMENT,
    "armour": KIND_EQUIPMENT,
    "flask": KIND_EQUIPMENT,
    "jewel": KIND_EQUIPMENT,
    "wombgift": KIND_EQUIPMENT,
    "sanctum": KIND_EQUIPMENT,
    "other": KIND_OTHER,
}

_MAP_CLASSES = {
    "map", "maps", "waystones", "tablet", "tablets", "map fragments",
    "map fragment", "pinnacle keys", "vault keys", "expedition logbook",
    "inscribed ultimatum", "trial coins", "breachstone", "incubators",
}
_DIVINATION_CLASSES = {"divination card", "divination cards"}
_CURRENCY_CLASSES = {"currency", "stackable currency", "omen", "augment"}
_GEM_CLASSES = {
    "gem", "gems", "support gem",
    "uncut skill gems", "uncut support gems", "uncut spirit gems",
}
_EQUIP_CLASSES = {
    "body armours", "body armour", "helmets", "helmet", "gloves", "boots",
    "shields", "shield", "bucklers", "foci", "rings", "amulets", "belts",
    "quivers", "charms", "talismans", "jewel", "jewels", "flasks",
    "wombgifts", "relic", "relics",
    "bows", "claws", "crossbows", "daggers", "flails", "one hand axes",
    "one hand maces", "one hand swords", "quarterstaves", "sceptres",
    "spears", "staves", "two hand axes", "two hand maces", "two hand swords",
    "wands", "fishing rods",
}

# 官方 API 未收录的 BaseType 值：过滤片断（如 "Rune of "）/ 暗金 / 特殊基底。
# 片断与通货均归「通货」以贴合作者「特殊通货」分组习惯；仅当 Class 无法判定时兜底。
_FRAGMENT_KIND = {
    "alloy": KIND_CURRENCY, "catalyst": KIND_CURRENCY,
    "essence of": KIND_CURRENCY, "greater essence of": KIND_CURRENCY,
    "lesser essence of": KIND_CURRENCY, "perfect essence of": KIND_CURRENCY,
    "rune": KIND_CURRENCY, "rune of": KIND_CURRENCY,
    "'s rune of": KIND_CURRENCY, "' rune of": KIND_CURRENCY,
    "warding rune of": KIND_CURRENCY, "ancient rune of": KIND_CURRENCY,
    "soul core of": KIND_CURRENCY, "omen of": KIND_CURRENCY,
    "liquid": KIND_CURRENCY, "greater": KIND_CURRENCY,
    "refined": KIND_CURRENCY, "perfect": KIND_CURRENCY,
    "idol": KIND_CURRENCY, "idol of": KIND_CURRENCY, "of aldur": KIND_CURRENCY,
    "legacy": KIND_CURRENCY, "legacy of": KIND_CURRENCY,
    "'s gaze": KIND_CURRENCY, "'s saga": KIND_CURRENCY,
    "carved": KIND_CURRENCY, "emergent": KIND_CURRENCY,
    "scarab": KIND_CURRENCY, "shard": KIND_CURRENCY, "coin": KIND_CURRENCY,
    "gold": KIND_CURRENCY, "starlit ore": KIND_CURRENCY,
    "thaumaturgic flux": KIND_CURRENCY, "alteration shard": KIND_CURRENCY,
    "silver key": KIND_CURRENCY, "bronze key": KIND_CURRENCY,
    "gold key": KIND_CURRENCY, "uncarved gemstone": KIND_CURRENCY,
    "zarokh's reliquary key": KIND_CURRENCY,
    "zarokh's reliquary key: blessed bonds": KIND_CURRENCY,
    "zarokh's reliquary key: sandstorm visage": KIND_CURRENCY,
    "zarokh's reliquary key: sekhema's resolve": KIND_CURRENCY,
    "wombgift": KIND_EQUIPMENT,
    "ancient gauntlets": KIND_EQUIPMENT, "golden bracers": KIND_EQUIPMENT,
    "golden caligae": KIND_EQUIPMENT, "golden mantle": KIND_EQUIPMENT,
    "golden wreath": KIND_EQUIPMENT, "tournament mail": KIND_EQUIPMENT,
    "atziri's call": KIND_EQUIPMENT, "dreamer's knell": KIND_EQUIPMENT,
}

_ITEM_CATS: dict[str, str] | None = None


def _item_categories() -> dict[str, str]:
    """物品名（小写）-> 官方类别。加载失败时返回空表，退化为 Class 判定。"""
    global _ITEM_CATS
    if _ITEM_CATS is None:
        try:
            path = resources_dir() / "item_categories.json"
            _ITEM_CATS = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ITEM_CATS = {}
    return _ITEM_CATS


def split_values(value: str) -> list[str]:
    """按双引号感知的方式拆分 BaseType 等参数：引号内整体保留。"""
    return [a or b for a, b in _QUOTED_TOKEN.findall(value) if a or b]


def strip_quotes(value: str) -> str:
    return value.strip().strip('"').strip("'")


def base_values(doc: FilterDocument, block: FilterBlock) -> list[str]:
    vals = []
    for directive, value in doc.condition_items(block):
        if directive == "BaseType":
            vals.extend(split_values(value))
    return vals


def class_values(doc: FilterDocument, block: FilterBlock) -> list[str]:
    vals = []
    for directive, value in doc.condition_items(block):
        if directive == "Class":
            vals.extend(split_values(value))
    return vals


def categorize(doc: FilterDocument, block: FilterBlock, mapper: CnMapper) -> str:
    """返回块所属槽位 kind（maps/divination/currency/equipment/gems/other）。

    mapper 保留在签名中以兼容调用方；分类不再依赖词表覆盖范围。
    """
    items = dict(doc.condition_items(block))
    base = base_values(doc, block)
    classes = {v.lower() for v in class_values(doc, block)}

    if items.get("MapTier"):
        return KIND_MAPS

    cats = _item_categories()
    for v in base:
        kind = _CAT_KIND.get(cats.get(v.strip().lower()))
        if kind:
            return kind

    if classes & _DIVINATION_CLASSES or any(v.startswith("The ") for v in base):
        return KIND_DIVINATION

    if classes & _MAP_CLASSES:
        return KIND_MAPS
    if classes & _CURRENCY_CLASSES:
        return KIND_CURRENCY
    if classes & _GEM_CLASSES:
        return KIND_GEMS
    if classes & _EQUIP_CLASSES:
        return KIND_EQUIPMENT

    for v in base:
        kind = _FRAGMENT_KIND.get(v.strip().lower())
        if kind:
            return kind
    return KIND_OTHER
