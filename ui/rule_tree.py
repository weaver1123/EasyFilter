"""规则树：按类型分组显示规则块，多选，Show/Hide 状态图标 + 模糊搜索。

分组标签使用灰色底色突出，行号不再展示给用户。
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

from app.grouping import base_values, categorize, class_values
from app.mapper import CnMapper
from app.parser import FilterDocument, FilterBlock, strip_newline
from ui import texts

_KIND_LABELS = {
    "maps": texts.TREE_GROUP_MAPS,
    "divination": texts.TREE_GROUP_DIVINATION,
    "currency": texts.TREE_GROUP_CURRENCY,
    "equipment": texts.TREE_GROUP_EQUIPMENT,
    "gems": texts.TREE_GROUP_GEMS,
    "other": texts.TREE_GROUP_OTHER,
}

GROUP_BG = QColor("#D0D0D0")


def _group_label(doc: FilterDocument, block: FilterBlock, mapper: CnMapper) -> str:
    kind = categorize(doc, block, mapper)
    return _KIND_LABELS.get(kind, texts.TREE_GROUP_OTHER)


def block_label(doc: FilterDocument, block: FilterBlock, mapper: CnMapper) -> str:
    base = base_values(doc, block)
    if base:
        first = base[0]
        cn = mapper.display(first) if mapper else first
        suffix = f" 等 {len(base)} 个" if len(base) > 1 else ""
        return f"{cn}{suffix}"
    classes = class_values(doc, block)
    if classes:
        first = mapper.display(classes[0]) if mapper else classes[0]
        suffix = f" 等 {len(classes)} 个" if len(classes) > 1 else ""
        return f"{first}{suffix}"
    return f"规则块 {block.index + 1}"


# --------------------------------------------------------------------------
# 同名块消歧：同标签块追加（稀有度 / 物等 / 其他条件 / 第N块）后缀，
# 保证规则树菜单中不出现重复标签。
# --------------------------------------------------------------------------

_COND_RE = re.compile(r"^\s*([A-Za-z]+)\s*(==|!=|<=|>=|<>|<|>|=)?\s*(.*)$")

_RARITY_CN = {
    "normal": "普通",
    "magic": "魔法",
    "rare": "稀有",
    "unique": "传奇",
}

_EXTRA_ORDER = (
    "Quality", "Sockets", "LinkedSockets", "StackSize", "GemLevel",
    "MapTier", "AreaLevel", "Corrupted", "Identified", "AnyEnchantment",
    "Mirrored", "Width", "Height",
)
_NUM_CN = {
    "Quality": "品质", "Sockets": "孔", "LinkedSockets": "连孔",
    "StackSize": "数量", "GemLevel": "宝石", "MapTier": "图",
    "AreaLevel": "区域", "Width": "宽", "Height": "高",
}
_BOOL_CN = {
    "Corrupted": "腐化", "Identified": "鉴定", "Mirrored": "镜像",
    "AnyEnchantment": "附魔",
}


def _block_conditions(doc: FilterDocument, block: FilterBlock) -> dict[str, list[tuple[str, str]]]:
    """directive -> [(op, value)]，保留比较运算符，参数剥离引号。"""
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for ln in block.conditions:
        text = strip_newline(doc.lines[ln].text)
        content = text.split("#", 1)[0].strip()
        m = _COND_RE.match(content)
        if not m:
            continue
        directive, op, value = m.group(1), m.group(2) or "", m.group(3).strip()
        out[directive].append((op, value.strip('"').strip("'")))
    return out


def _rarity_cn(doc: FilterDocument, block: FilterBlock) -> Optional[str]:
    conds = _block_conditions(doc, block).get("Rarity", [])
    if not conds:
        return None
    op, value = conds[0]
    cn = _RARITY_CN.get(value.lower(), value)
    if op in ("<=", "<"):
        cn += "及以下"
    elif op in (">=", ">"):
        cn += "及以上"
    elif op == "!=":
        cn = "非" + cn
    return cn


def _ilvl_cn(doc: FilterDocument, block: FilterBlock) -> Optional[str]:
    conds = _block_conditions(doc, block).get("ItemLevel", [])
    if not conds:
        return None
    lows, highs, exacts = [], [], []
    for op, value in conds:
        try:
            n = int(value)
        except ValueError:
            continue
        if op in ("", ">="):
            lows.append(n)
        elif op == ">":
            lows.append(n + 1)
        elif op == "<=":
            highs.append(n)
        elif op == "<":
            highs.append(n - 1)
        else:  # "=" / "=="
            exacts.append(n)
    if lows and highs:
        lo, hi = max(lows), min(highs)
        text = f"{lo}" if lo == hi else f"{lo}-{hi}"
    elif lows:
        if max(lows) == 1 and not exacts:
            return None  # ItemLevel >= 1 无实际约束
        text = f"{max(lows)}+"
    elif highs:
        text = f"{min(highs)}-"
    elif exacts:
        text = ",".join(str(x) for x in sorted(set(exacts)))
    else:
        return None
    return f"物等{text}"


def _extra_cn(doc: FilterDocument, block: FilterBlock) -> Optional[str]:
    """其余可区分条件摘要（品质/孔数/数量/腐化 等），用于稀有度与物等仍相同时去重。"""
    conds = _block_conditions(doc, block)
    parts = []
    for directive in _EXTRA_ORDER:
        if directive not in conds:
            continue
        if directive in _BOOL_CN:
            for _op, value in conds[directive]:
                state = value.strip().lower() == "true"
                parts.append(("已" if state else "未") + _BOOL_CN[directive])
            continue
        if directive in _NUM_CN:
            for op, value in conds[directive]:
                try:
                    n = int(value)
                except ValueError:
                    continue
                pre = _NUM_CN[directive]
                if op in (">=", ""):
                    parts.append(f"{pre}{n}+")
                elif op == ">":
                    parts.append(f"{pre}>{n}")
                elif op == "<=":
                    parts.append(f"{pre}{n}-")
                elif op == "<":
                    parts.append(f"{pre}<{n}")
                else:
                    parts.append(f"{pre}{n}")
            continue
    return " ".join(parts) if parts else None


def _resolve_group(doc: FilterDocument, blocks: list[FilterBlock]) -> dict[int, str]:
    """把同一标签的多个块区分开，返回 {block.index: 后缀内文}。

    按 稀有度 → 物等 → 其余条件 层次递归：有值的字段先全部标注，
    再按值分桶；桶内仍冲突则下探下一层次；全部相同时追加「第N块」兜底。
    """
    fields = [
        lambda d, b: _rarity_cn(d, b),
        lambda d, b: _ilvl_cn(d, b),
        lambda d, b: _extra_cn(d, b),
    ]
    inner: dict[int, list[str]] = defaultdict(list)
    pool = {b.index: b for b in blocks}

    def step(items: list[int], field_idx: int) -> None:
        if len(items) <= 1:
            return
        for i in range(field_idx, len(fields)):
            values = {idx: fields[i](doc, pool[idx]) for idx in items}
            if not any(values.values()):
                continue  # 该字段对所有块都没有值
            buckets: dict[Optional[str], list[int]] = defaultdict(list)
            for idx in items:
                v = values[idx]
                if v:
                    inner[idx].append(v)
                buckets[v].append(idx)
            for _v, sub in buckets.items():
                step(sub, i + 1)
            return
        for idx in items:
            inner[idx].append(f"第{idx + 1}块")

    step(list(pool), 0)
    return {idx: " ".join(inner[idx]) for idx in pool}


def resolve_block_labels(doc: FilterDocument, mapper: CnMapper) -> dict[int, str]:
    """返回 {block.index: 最终标签}；同名块自动追加消歧后缀，保证标签唯一。"""
    base = {b.index: block_label(doc, b, mapper) for b in doc.blocks}
    groups: dict[str, list[FilterBlock]] = defaultdict(list)
    for b in doc.blocks:
        groups[base[b.index]].append(b)
    labels = dict(base)
    for label, blocks in groups.items():
        if len(blocks) < 2:
            continue
        suffixes = _resolve_group(doc, blocks)
        for b in blocks:
            sfx = suffixes[b.index]
            if sfx:
                labels[b.index] = f"{label}（{sfx}）"
    return labels


class RuleTree(QTreeWidget):
    blocksSelected = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(1)
        self.setHeaderHidden(True)
        self.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.itemSelectionChanged.connect(self._on_selection)
        self._mapper: Optional[CnMapper] = None
        self._doc: Optional[FilterDocument] = None
        self._group_items = {}
        self._filter_text = ""

    def set_document(self, doc: FilterDocument, mapper: CnMapper):
        self._doc = doc
        self._mapper = mapper
        self.clear()
        self._group_items = {}
        labels = resolve_block_labels(doc, mapper)
        for block in doc.blocks:
            group = _group_label(doc, block, mapper)
            gi = self._group_items.get(group)
            if gi is None:
                gi = QTreeWidgetItem([group])
                gi.setFlags(gi.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                gi.setBackground(0, GROUP_BG)
                gi.setForeground(0, QColor("#333333"))
                font = gi.font(0)
                font.setBold(True)
                gi.setFont(0, font)
                self.addTopLevelItem(gi)
                self._group_items[group] = gi
            mark = texts.TREE_SHOW_MARK if block.is_show else texts.TREE_HIDE_MARK
            item = QTreeWidgetItem([f"[{mark}] {labels[block.index]}"])
            item.setData(0, Qt.ItemDataRole.UserRole, block.index)
            gi.addChild(item)
        self.expandAll()
        self._apply_filter()

    def set_filter_text(self, text: str):
        """模糊搜索：只显示块标签包含关键词的分组项。"""
        self._filter_text = text.strip().lower()
        self._apply_filter()

    def _apply_filter(self):
        keyword = self._filter_text
        for gi in range(self.topLevelItemCount()):
            group = self.topLevelItem(gi)
            visible = 0
            for ci in range(group.childCount()):
                item = group.child(ci)
                matched = not keyword or keyword in item.text(0).lower()
                item.setHidden(not matched)
                visible += 1 if matched else 0
            group.setHidden(visible == 0)

    def reload(self):
        """文档变化后重建（保留选中），并滚动到首个选中块。"""
        doc, mapper = self._doc, self._mapper
        if doc is None or mapper is None:
            return
        indices = self.selected_block_indices()
        self.blockSignals(True)
        self.set_document(doc, mapper)
        self._select_indices(indices)
        self.blockSignals(False)
        self._scroll_to_first_selected()

    def _select_indices(self, indices: set[int]):
        for gi in range(self.topLevelItemCount()):
            group = self.topLevelItem(gi)
            for ci in range(group.childCount()):
                item = group.child(ci)
                idx = item.data(0, Qt.ItemDataRole.UserRole)
                item.setSelected(idx in indices)

    def scroll_to_block(self, index: int):
        """滚动到指定块，并选中高亮。"""
        target = None
        for gi in range(self.topLevelItemCount()):
            group = self.topLevelItem(gi)
            for ci in range(group.childCount()):
                item = group.child(ci)
                if item.data(0, Qt.ItemDataRole.UserRole) == index:
                    target = item
                    break
            if target is not None:
                break
        if target is None:
            return
        target.setSelected(True)
        self.setCurrentItem(target)
        self.scrollToItem(target, QAbstractItemView.ScrollHint.EnsureVisible)

    def _scroll_to_first_selected(self):
        for gi in range(self.topLevelItemCount()):
            group = self.topLevelItem(gi)
            for ci in range(group.childCount()):
                item = group.child(ci)
                if item.isSelected():
                    self.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
                    return

    def selected_block_indices(self) -> list[int]:
        indices = []
        for item in self.selectedItems():
            idx = item.data(0, Qt.ItemDataRole.UserRole)
            if idx is not None:
                indices.append(idx)
        return sorted(set(indices))

    def _on_selection(self):
        self.blocksSelected.emit(self.selected_block_indices())
