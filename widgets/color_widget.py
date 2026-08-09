"""颜色控件：约 10 色预设格 + 完整调色板（QColorDialog）+ 十六进制输入 + Alpha 滑杆。

颜色统一为 RGBA tuple（0-255）。allow_transparent=True 时显示"无/透明"按钮，
选择后以 alpha=0 的颜色发送（背景透明）。
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui import texts

PRESET_COLORS = [
    (255, 255, 255), (255, 215, 0), (255, 160, 0), (255, 80, 80),
    (255, 0, 128), (200, 100, 255), (100, 100, 255), (0, 200, 200),
    (0, 200, 80), (180, 180, 180), (40, 40, 40), (20, 20, 20),
]


def rgba_to_hex(c: tuple) -> str:
    r, g, b, a = c
    if a < 255:
        return f"#{r:02X}{g:02X}{b:02X}{a:02X}"
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_rgba(text: str):
    text = text.strip().lstrip("#")
    if len(text) == 6:
        try:
            r, g, b = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
            return (r, g, b, 255)
        except ValueError:
            return None
    if len(text) == 8:
        try:
            r, g, b, a = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16), int(text[6:8], 16)
            return (r, g, b, a)
        except ValueError:
            return None
    return None


class ColorWidget(QWidget):
    """颜色选择控件。colorChanged(Optional[tuple])：None 表示当前无该颜色设置。"""

    colorChanged = pyqtSignal(object)

    def __init__(self, label: str, allow_transparent: bool = False, parent=None, show_label: bool = True):
        super().__init__(parent)
        self._updating = False
        self._current: tuple | None = None
        self._allow_transparent = allow_transparent

        grid = QGridLayout()
        grid.setSpacing(4)
        self._buttons = []
        for i, rgb in enumerate(PRESET_COLORS):
            btn = QToolButton()
            btn.setFixedSize(28, 28)
            btn.setStyleSheet(
                f"QToolButton {{ background: {rgba_to_hex((*rgb, 255))}; border: 1px solid #888; border-radius: 4px; }}"
            )
            btn.setToolTip(rgba_to_hex((*rgb, 255)))
            btn.clicked.connect(lambda _=False, c=(*rgb, 255): self._pick_preset(c))
            grid.addWidget(btn, i // 6, i % 6)
            self._buttons.append(btn)

        self.custom_btn = QPushButton("自定义颜色…")
        self.custom_btn.clicked.connect(self._open_dialog)
        self.clear_btn = QPushButton(texts.COLOR_CLEAR_BTN)
        self.clear_btn.clicked.connect(self._clear)
        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("#RRGGBB")
        self.hex_input.setMaximumWidth(110)
        self.hex_input.editingFinished.connect(self._apply_hex)
        self.transparent_btn = QPushButton("无/透明")
        self.transparent_btn.setCheckable(True)
        self.transparent_btn.setVisible(self._allow_transparent)
        self.transparent_btn.clicked.connect(self._pick_transparent)

        alpha_row = QHBoxLayout()
        alpha_row.addWidget(QLabel("透明度"))
        self.alpha_slider = QSlider(Qt.Orientation.Horizontal)
        self.alpha_slider.setRange(0, 255)
        self.alpha_slider.setValue(255)
        self.alpha_slider.valueChanged.connect(self._on_alpha)
        alpha_row.addWidget(self.alpha_slider, 1)
        self.alpha_label = QLabel("255")
        alpha_row.addWidget(self.alpha_label)

        tool_row = QHBoxLayout()
        tool_row.addWidget(self.custom_btn)
        tool_row.addWidget(self.clear_btn)
        tool_row.addWidget(self.hex_input)
        tool_row.addWidget(self.transparent_btn)
        tool_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if show_label:
            layout.addWidget(QLabel(label))
        layout.addLayout(grid)
        layout.addLayout(tool_row)
        layout.addLayout(alpha_row)

    # ---- 交互 -----------------------------------------------------------
    def _pick_preset(self, color: tuple):
        self.transparent_btn.setChecked(False)
        self.set_current((color[0], color[1], color[2], self.alpha_slider.value()))

    def _pick_transparent(self, checked: bool):
        if not checked:
            return
        c = self._current or (0, 0, 0, 255)
        self.set_current((c[0], c[1], c[2], 0))

    def _open_dialog(self):
        base = QColor(255, 255, 255)
        if self._current:
            r, g, b, a = self._current
            base = QColor(r, g, b, a)
        color = QColorDialog.getColor(base, self, "选择颜色")
        if color.isValid():
            self.set_current((color.red(), color.green(), color.blue(), color.alpha()))
            self.alpha_slider.setValue(color.alpha())

    def _apply_hex(self):
        c = hex_to_rgba(self.hex_input.text())
        if c is not None:
            self.alpha_slider.setValue(c[3])
            self.set_current(c)

    def _clear(self):
        self.set_current(None)

    def _on_alpha(self, value: int):
        self.alpha_label.setText(str(value))
        if self._updating:
            return
        if self._current is not None:
            r, g, b, _ = self._current
            self.set_current((r, g, b, value), emit=True)

    # ---- 状态 -----------------------------------------------------------
    def set_current(self, color: tuple | None, emit: bool = True):
        self._current = color
        if color is None:
            self.hex_input.setText("")
            self.transparent_btn.setChecked(False)
            if emit:
                self.colorChanged.emit(None)
            return
        r, g, b, a = color
        self.hex_input.setText(rgba_to_hex(color))
        self._updating = True
        self.alpha_slider.setValue(a)
        self._updating = False
        self.transparent_btn.setChecked(a == 0)
        # 高亮对应预设格
        for btn, rgb in zip(self._buttons, PRESET_COLORS):
            matched = rgb == (r, g, b)
            btn.setStyleSheet(
                f"QToolButton {{ background: {rgba_to_hex((*rgb, 255))}; border: 2px solid {('#00c' if matched else '#888')}; border-radius: 4px; }}"
            )
        if emit:
            self.colorChanged.emit(color)

    def color(self) -> tuple | None:
        return self._current
