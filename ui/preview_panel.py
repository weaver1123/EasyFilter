"""预览面板：WYSIWYG 物品卡 + 示例物品切换 + 新旧对比 + 底部条件只读区。"""

from __future__ import annotations

import copy
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.editor import StyleEditor
from app.explain import infer_example_names
from app.mapper import CnMapper
from app.styles import EFFECT_COLOR_RGB, Color
from ui import texts
from widgets.item_card import ItemCard

MAX_CARDS = 6

# 条件指令 → 中文名（只读展示用）
CONDITION_CN = {
    "BaseType": "物品基底",
    "Class": "物品种类",
    "Rarity": "稀有度",
    "ItemLevel": "物品等级",
    "AreaLevel": "区域等级",
    "MapTier": "地图阶层",
    "Identified": "已鉴定",
    "Corrupted": "已腐化",
    "LinkedSockets": "孔位连接",
    "Sockets": "孔位",
    "StackSize": "堆叠数量",
    "GemLevel": "宝石等级",
    "Quality": "品质",
    "HasExplicitMod": "含词缀",
}


def _clean(value: str) -> str:
    return value.strip().strip('"').strip("'").split()[0] if value.strip() else ""


class PreviewPanel(QWidget):
    documentChanged = pyqtSignal()
    locateRequested = pyqtSignal(int)

    def __init__(self, editor: StyleEditor, mapper: CnMapper, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.mapper = mapper
        self._indices: list[int] = []
        self._compare_on = False
        self._before: dict[int, dict] = {}
        self._baseline_editor: StyleEditor | None = None

        self.title = QLabel(texts.PREVIEW_TITLE)
        self.title.setStyleSheet("font-weight: bold;")

        self.example_combo = QComboBox()
        self.example_combo.setMaximumWidth(220)
        self.example_combo.currentIndexChanged.connect(self._on_example)
        self.example_combo_label = QLabel(texts.PREVIEW_EXAMPLE)

        self.line_label = QLabel("")
        self.line_label.setStyleSheet("color: #666;")
        self.locate_btn = QPushButton(texts.PREVIEW_LOCATE)
        self.locate_btn.setEnabled(False)
        self.locate_btn.clicked.connect(self._on_locate)

        self.compare_btn = QPushButton(texts.PREVIEW_COMPARE)
        self.compare_btn.setCheckable(True)
        self.compare_btn.toggled.connect(self._on_compare_toggled)
        self.revert_btn = QPushButton(texts.PREVIEW_REVERT)
        self.revert_btn.setEnabled(False)
        self.revert_btn.clicked.connect(self._on_revert)

        top = QHBoxLayout()
        top.addWidget(self.example_combo_label)
        top.addWidget(self.example_combo)
        top.addWidget(self.line_label)
        top.addStretch(1)
        top.addWidget(self.locate_btn)
        top.addWidget(self.compare_btn)
        top.addWidget(self.revert_btn)

        self.cards_widget = QWidget()
        self.cards_layout = QHBoxLayout(self.cards_widget)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.cards_widget)

        self.cond_label = QLabel(texts.EDITOR_CONDITIONS)
        self.cond_list = QListWidget()
        self.cond_list.setMaximumHeight(150)
        self.cond_list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
        self.cond_label.setVisible(False)
        self.cond_list.setVisible(False)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addLayout(top)
        layout.addWidget(self.scroll, 1)
        layout.addWidget(self.cond_label)
        layout.addWidget(self.cond_list)

    # ---- 对外 -----------------------------------------------------------
    def set_document(self, editor: StyleEditor):
        self.editor = editor
        self._baseline_editor = None
        self._compare_on = False
        self.compare_btn.setChecked(False)
        self.revert_btn.setEnabled(False)
        self._before = {}
        self.update_for_selection([])

    def set_baseline(self, doc):
        """设置磁盘上的基准文档，新旧对比的「编辑前」以它为准。"""
        self._baseline_editor = StyleEditor(doc) if doc is not None else None
        self._render()

    def update_for_selection(self, indices: list[int]):
        self._indices = sorted(set(indices))
        self._rebuild_example_combo()
        self._update_line_label()
        self._update_conditions()
        self._render()

    # ---- 示例物品 -------------------------------------------------------
    def _candidates(self, index: int) -> list[str]:
        doc = self.editor.doc
        return infer_example_names(doc, doc.blocks[index], max_cards=MAX_CARDS)

    def _rebuild_example_combo(self):
        self.example_combo.blockSignals(True)
        self.example_combo.clear()
        if len(self._indices) == 1:
            for name in self._candidates(self._indices[0]):
                self.example_combo.addItem(self.mapper.display(name))
        elif len(self._indices) > 1:
            self.example_combo.addItem(texts.EDITOR_MULTI_BLOCK.format(n=len(self._indices)))
        self.example_combo_label.setVisible(len(self._indices) == 1)
        self.example_combo.setVisible(len(self._indices) == 1)
        self.example_combo.blockSignals(False)

    def _on_example(self, _idx: int):
        self._render()

    # ---- 行号 / 定位 ----------------------------------------------------
    def _update_line_label(self):
        doc = self.editor.doc
        if not self._indices:
            self.line_label.setText("")
            self.locate_btn.setEnabled(False)
            return
        parts = []
        for idx in self._indices:
            if 0 <= idx < len(doc.blocks):
                parts.append(str(doc.blocks[idx].header_lineno + 1))
        self.line_label.setText(texts.PREVIEW_LINE_TEMPLATE.format(lines=", ".join(parts)))
        self.locate_btn.setEnabled(len(self._indices) == 1)

    def _on_locate(self):
        if len(self._indices) == 1:
            self.locateRequested.emit(self._indices[0])

    # ---- 条件（只读，右下角） -------------------------------------------
    def _update_conditions(self):
        self.cond_list.clear()
        doc = self.editor.doc
        if not self._indices:
            self.cond_label.setVisible(False)
            self.cond_list.setVisible(False)
            return
        self.cond_label.setVisible(True)
        self.cond_list.setVisible(True)
        if len(self._indices) > 1:
            self.cond_list.addItem(f"（共 {len(self._indices)} 个块，条件已锁定只读）")
            return
        block = doc.blocks[self._indices[0]]
        for directive, value in doc.condition_items(block):
            cn = CONDITION_CN.get(directive, directive)
            shown = self.mapper.display(_clean(value)) if directive == "BaseType" else value
            self.cond_list.addItem(f"{cn}：{shown}")
        if block.is_show:
            self.cond_list.addItem(f"状态：{texts.TREE_SHOW_MARK}显示")
        else:
            self.cond_list.addItem(f"状态：{texts.TREE_HIDE_MARK}隐藏")

    # ---- 渲染 -----------------------------------------------------------
    def _card_state_from(self, ed: StyleEditor, index: int, name: str) -> dict:
        doc = ed.doc
        block = doc.blocks[index]
        text_color = ed.block_color(block, "SetTextColor") or (220, 220, 220, 255)
        bg = ed.block_color(block, "SetBackgroundColor")
        border = ed.block_color(block, "SetBorderColor")
        size = ed.block_font_size(block) or 32
        beam = None
        color_name = ed.block_effect(block).play_effect
        if color_name:
            beam = EFFECT_COLOR_RGB.get(color_name)
        return {
            "name": name,
            "text_color": text_color,
            "font_size": size,
            "bg": bg,
            "border": border,
            "beam": beam,
        }

    def _card_state(self, index: int, name: str) -> dict:
        return self._card_state_from(self.editor, index, name)

    def _clear_cards(self):
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _add_card(self, state: dict, label: Optional[str] = None):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 4, 0)
        if label:
            v.addWidget(QLabel(label))
        card = ItemCard()
        card.set_card(
            name=state["name"],
            text_color=state["text_color"],
            font_size=state["font_size"],
            bg_color=state["bg"],
            border_color=state["border"],
            beam_color=state.get("beam"),
        )
        card.setMinimumWidth(180)
        v.addWidget(card)
        self.cards_layout.addWidget(box)

    def _render(self):
        self._clear_cards()
        if not self._indices:
            self._add_card({"name": texts.PREVIEW_NO_BLOCK, "text_color": (120, 120, 120, 255),
                            "font_size": 24, "bg": None, "border": None, "beam": None})
            return
        for idx in self._indices:
            names = self._candidates(idx)
            sel = self.example_combo.currentIndex()
            if sel >= 0 and len(self._indices) == 1:
                base_name = names[sel] if sel < len(names) else names[0]
            else:
                base_name = names[0]
            state = self._card_state(idx, self.mapper.display(base_name))
            self._add_card(state)
        if self._compare_on:
            before_names = {}
            for idx in self._indices:
                names = self._candidates(idx)
                sel = self.example_combo.currentIndex()
                base_name = names[sel] if sel >= 0 and sel < len(names) else names[0]
                before_names[idx] = base_name
            self._add_before_cards(before_names)

    def _add_before_cards(self, names: dict):
        for idx, name in names.items():
            st = self._before.get(idx)
            if st is None:
                continue
            state = copy.deepcopy(st)
            state["name"] = self.mapper.display(name)
            self._add_card(state, texts.PREVIEW_BEFORE)

    # ---- 对比 / 回退 ----------------------------------------------------
    def _on_compare_toggled(self, on: bool):
        self._compare_on = on
        if on:
            self._before = {}
            baseline_ed = self._baseline_editor if self._baseline_editor is not None else self.editor
            for idx in self._indices:
                if idx >= len(baseline_ed.doc.blocks):
                    continue
                names = self._candidates(idx)
                sel = self.example_combo.currentIndex()
                base = names[sel] if sel >= 0 and sel < len(names) else names[0]
                self._before[idx] = self._card_state_from(baseline_ed, idx, base)
            self.revert_btn.setEnabled(True)
        else:
            self._before = {}
            self.revert_btn.setEnabled(False)
        self._render()

    def _on_revert(self):
        if self.editor.can_undo:
            self.editor.undo()
            self.documentChanged.emit()
        self.compare_btn.setChecked(False)
