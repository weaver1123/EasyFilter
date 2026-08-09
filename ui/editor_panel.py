"""编辑面板：样式控件（字号联动、颜色预设、音效），条件只读展示在右下角预览区。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.editor import StyleEditor
from app.mapper import CnMapper
from ui import texts
from widgets.color_widget import ColorWidget
from widgets.effect_widget import EffectWidget
from widgets.font_size_widget import FontSizeWidget
from widgets.sound_widget import SoundWidget


class EditorPanel(QWidget):
    """当前选中块的样式编辑。修改即时写回编辑器，并广播 documentChanged。"""

    documentChanged = pyqtSignal()
    saveCurrentRequested = pyqtSignal()
    revertRequested = pyqtSignal()
    soundRevertRequested = pyqtSignal()

    def __init__(self, editor: StyleEditor, mapper: CnMapper, config=None, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.mapper = mapper
        self.config = config
        self._selection: list[int] = []
        self._loading = False
        self.custom_sound_deploy = None  # callable(Sound) -> Sound | None

        self.status_label = QLabel(texts.EDITOR_NO_SELECTION)
        self.status_label.setStyleSheet("font-weight: bold;")
        self.status_label.setWordWrap(True)

        self.save_block_btn = QPushButton(texts.SAVE_BLOCK_BTN)
        self.save_block_btn.setEnabled(False)
        self.save_block_btn.setMinimumHeight(44)
        self.save_block_btn.setStyleSheet(
            "QPushButton { background-color: #1976D2; color: white;"
            " font-size: 16px; font-weight: bold; border-radius: 6px; padding: 4px 12px; }"
            "QPushButton:disabled { background-color: #9FB8D0; color: #E6EDF4; }"
        )
        self.save_block_btn.clicked.connect(self.saveCurrentRequested.emit)

        self.revert_block_btn = QPushButton(texts.REVERT_BLOCK_BTN)
        self.revert_block_btn.setEnabled(False)
        self.revert_block_btn.setMinimumHeight(44)
        self.revert_block_btn.setStyleSheet(
            "QPushButton { background-color: #F57C00; color: white;"
            " font-size: 16px; font-weight: bold; border-radius: 6px; padding: 4px 12px; }"
            "QPushButton:disabled { background-color: #E8C8A0; color: #F7E8D8; }"
        )
        self.revert_block_btn.clicked.connect(self.revertRequested.emit)

        self.font_widget = FontSizeWidget(show_label=False)
        self.color_text = ColorWidget(texts.EDITOR_TEXT_COLOR, show_label=False)
        self.color_bg = ColorWidget(texts.EDITOR_BG_COLOR, allow_transparent=True, show_label=False)
        self.color_border = ColorWidget(texts.EDITOR_BORDER_COLOR, show_label=False)
        self.sound_widget = SoundWidget(config=self.config)
        self.effect_widget = EffectWidget()

        self.vis_state_label = QLabel("")
        self.vis_state_label.setStyleSheet("font-weight: bold; color: #1A4F8B;")
        self.vis_toggle_btn = QPushButton()
        self.vis_toggle_btn.setMinimumHeight(36)
        self.vis_toggle_btn.setEnabled(False)
        self.vis_toggle_btn.clicked.connect(self._on_toggle_visibility)
        vis_box = QWidget()
        vis_layout = QVBoxLayout(vis_box)
        vis_layout.setContentsMargins(0, 0, 0, 0)
        vis_layout.setSpacing(6)
        vis_layout.addWidget(self.vis_state_label)
        vis_layout.addWidget(self.vis_toggle_btn)

        bottom_row = QHBoxLayout()
        bottom_row.addWidget(self.save_block_btn)
        bottom_row.addWidget(self.revert_block_btn)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self._section(None, self.status_label, background="#EEEEEE"))
        layout.addWidget(self._section(texts.EDITOR_VISIBILITY, vis_box))
        layout.addWidget(self._section(texts.EDITOR_FONT_SIZE, self.font_widget))
        layout.addWidget(self._section(texts.EDITOR_TEXT_COLOR, self.color_text))
        layout.addWidget(self._section(texts.EDITOR_BG_COLOR, self.color_bg))
        layout.addWidget(self._section(texts.EDITOR_BORDER_COLOR, self.color_border))
        layout.addWidget(self._section(texts.EDITOR_SOUND, self.sound_widget))
        layout.addWidget(self._section(texts.EDITOR_EFFECT, self.effect_widget))
        layout.addStretch(1)
        layout.addLayout(bottom_row)

        # 信号 → 应用
        self.font_widget.valueChanged.connect(lambda v: self._apply(lambda: self.editor.set_blocks(self._selection, "SetFontSize", v)))
        self.font_widget.clearRequested.connect(lambda: self._apply(lambda: self.editor.remove_style_blocks(self._selection, "SetFontSize")))
        self.color_text.colorChanged.connect(lambda c: self._on_color("SetTextColor", c))
        self.color_bg.colorChanged.connect(lambda c: self._on_color("SetBackgroundColor", c))
        self.color_border.colorChanged.connect(lambda c: self._on_color("SetBorderColor", c))
        self.sound_widget.removeRequested.connect(lambda: self._apply(lambda: self.editor.remove_sound_blocks(self._selection)))
        self.sound_widget.customRequested.connect(self._on_custom_sound)
        self.sound_widget.revertRequested.connect(self.soundRevertRequested.emit)
        self.sound_widget.builtinRequested.connect(self._on_builtin_sound)
        self.effect_widget.beamChanged.connect(self._on_beam)
        self.effect_widget.iconChanged.connect(self._on_icon)

    # ---- 对外 -----------------------------------------------------------
    def set_document(self, editor: StyleEditor):
        self.editor = editor
        self.set_selection([])

    def set_selection(self, indices: list[int]):
        self._selection = sorted(set(indices))
        self._reload()

    # ---- 内部 -----------------------------------------------------------
    def _apply(self, action):
        if not self._selection:
            return
        action()
        self.documentChanged.emit()

    def _on_color(self, directive: str, color):
        if color is None:
            self._apply(lambda: self.editor.remove_style_blocks(self._selection, directive))
        else:
            self._apply(lambda: self.editor.set_blocks(self._selection, directive, color))

    def _on_custom_sound(self):
        if not self._selection:
            return
        if self.config is None:
            return
        from ui.sound_library_dialog import pick_custom_sound

        snd = pick_custom_sound(self.config, self)
        if snd is None:
            return
        if self.custom_sound_deploy is not None:
            snd = self.custom_sound_deploy(snd)
            if snd is None:
                return
        self.sound_widget.set_custom(snd)
        self._apply(lambda: self.editor.set_blocks_custom_sound(self._selection, snd.custom_path))

    def _on_builtin_sound(self, snd):
        if not self._selection:
            return
        if snd is None:
            self._apply(lambda: self.editor.remove_sound_blocks(self._selection))
        elif snd.kind == "custom":
            if self.custom_sound_deploy is not None:
                snd = self.custom_sound_deploy(snd)
                if snd is None:
                    return
            self._apply(lambda: self.editor.set_blocks_custom_sound(self._selection, snd.custom_path))
        else:
            self._apply(lambda: self.editor.set_blocks_sound(self._selection, snd))

    def _on_beam(self, color):
        if color is None:
            self._apply(lambda: self.editor.remove_style_blocks(self._selection, "PlayEffect"))
        else:
            self._apply(lambda: self.editor.set_blocks(self._selection, "PlayEffect", color))

    def _on_icon(self, icon):
        if icon is None:
            self._apply(lambda: self.editor.remove_style_blocks(self._selection, "MinimapIcon"))
        else:
            self._apply(lambda: self.editor.set_blocks(self._selection, "MinimapIcon", icon))

    def _on_toggle_visibility(self):
        if not self._selection:
            return
        self._apply(lambda: self.editor.toggle_blocks_visibility(self._selection))

    def _reload(self):
        self._loading = True
        doc = self.editor.doc
        n = len(self._selection)
        if n == 0:
            self.status_label.setText(texts.EDITOR_NO_SELECTION)
            self.save_block_btn.setEnabled(False)
            self.revert_block_btn.setEnabled(False)
            self.vis_state_label.setText("")
            self.vis_toggle_btn.setEnabled(False)
            return
        self.save_block_btn.setEnabled(True)
        self.revert_block_btn.setEnabled(True)
        if n == 1:
            self.status_label.setText(texts.EDITOR_SINGLE_BLOCK)
        else:
            self.status_label.setText(texts.EDITOR_MULTI_BLOCK.format(n=n))
        blocks = [doc.blocks[i] for i in self._selection]
        first = blocks[0]
        shows = sum(1 for b in blocks if b.is_show)
        if shows == n:
            self.vis_state_label.setText(texts.EDITOR_VIS_LABEL.format(state=texts.EDITOR_VIS_STATE_SHOW))
            self.vis_toggle_btn.setText(texts.EDITOR_VIS_BTN_TO_HIDE)
        elif shows == 0:
            self.vis_state_label.setText(texts.EDITOR_VIS_LABEL.format(state=texts.EDITOR_VIS_STATE_HIDE))
            self.vis_toggle_btn.setText(texts.EDITOR_VIS_BTN_TO_SHOW)
        else:
            self.vis_state_label.setText(
                texts.EDITOR_VIS_LABEL_MIXED.format(n=n, show=shows, hide=n - shows))
            self.vis_toggle_btn.setText(texts.EDITOR_VIS_BTN_TOGGLE)
        self.vis_toggle_btn.setEnabled(True)
        self.font_widget.set_value(self.editor.block_font_size(first))
        self.color_text.set_current(self.editor.block_color(first, "SetTextColor"), emit=False)
        self.color_bg.set_current(self.editor.block_color(first, "SetBackgroundColor"), emit=False)
        self.color_border.set_current(self.editor.block_color(first, "SetBorderColor"), emit=False)
        snd = self.editor.block_sound(first)
        self.sound_widget.set_sound(snd)
        self.effect_widget.set_effect(self.editor.block_effect(first))
        src = getattr(self.editor.doc, "source_path", "") or ""
        self.sound_widget.set_filter_dir(Path(src).parent if src else None)
        self._loading = False

    @staticmethod
    def _section(title: str | None, widget: QWidget, *, background: str = "#FFFFFF") -> QWidget:
        """把功能控件装进圆角卡片，顶部显示醒目的模块名称（title 为空则不显示）。"""
        frame = QFrame()
        frame.setObjectName("editorSection")
        frame.setStyleSheet(
            f"QFrame#editorSection {{ background-color: {background};"
            " border: 1px solid #D8D8D8; border-radius: 8px; }"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        if title:
            title_label = QLabel(title)
            title_label.setStyleSheet(
                "color: #1A4F8B; font-size: 16px; font-weight: bold;"
                " border: none; background: transparent; padding: 0 0 4px 0;"
            )
            lay.addWidget(title_label)
        lay.addWidget(widget)
        return frame
