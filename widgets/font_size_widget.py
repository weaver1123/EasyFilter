"""字号控件：输入框 + 横向滑杆联动 + 常用字号快捷按钮。

范围校验（1-60），越界即时纠正；修改即时发信号。
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget

from app.config import FONT_SIZE_MAX, FONT_SIZE_MIN
from app.editor import clamp_font_size
from ui import texts

PRESET_SIZES = (20, 24, 32, 40)


class FontSizeWidget(QWidget):
    valueChanged = pyqtSignal(int)
    clearRequested = pyqtSignal()

    def __init__(self, parent=None, show_label: bool = True):
        super().__init__(parent)
        self._updating = False
        self._cleared = False

        self.spin = QSpinBox()
        self.spin.setRange(FONT_SIZE_MIN, FONT_SIZE_MAX)
        self.spin.setValue(32)
        self.spin.setSuffix(" 号")

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(FONT_SIZE_MIN, FONT_SIZE_MAX)
        self.slider.setValue(32)

        row = QHBoxLayout()
        if show_label:
            row.addWidget(QLabel(texts.EDITOR_FONT_SIZE))
        row.addWidget(self.spin, 1)
        row.addWidget(self.slider, 2)

        presets = QHBoxLayout()
        self.clear_btn = QPushButton(texts.EDITOR_FONT_CLEAR)
        self.clear_btn.setFixedWidth(44)
        self.clear_btn.clicked.connect(self._clear)
        presets.addWidget(self.clear_btn)
        for size in PRESET_SIZES:
            btn = QPushButton(str(size))
            btn.setFixedWidth(40)
            btn.clicked.connect(lambda _=False, s=size: self._preset(s))
            presets.addWidget(btn)
        presets.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addLayout(presets)

        self.spin.valueChanged.connect(self._on_spin)
        self.slider.valueChanged.connect(self._on_slider)

    def _preset(self, size: int):
        self.set_value(size, emit=True)

    def _clear(self):
        self._set_cleared(True)
        self.clearRequested.emit()

    def _on_spin(self, value: int):
        if self._updating:
            return
        self._updating = True
        v = clamp_font_size(value)
        if v != value:
            self.spin.setValue(v)
        self.slider.setValue(v)
        self._updating = False
        self.valueChanged.emit(v)

    def _on_slider(self, value: int):
        if self._updating:
            return
        self._updating = True
        self.spin.setValue(value)
        self._updating = False
        self.valueChanged.emit(value)

    def set_value(self, value, emit: bool = False):
        if value is None:
            self._set_cleared(True)
            return
        self._set_cleared(False)
        self._updating = True
        v = clamp_font_size(value)
        self.spin.setValue(v)
        self.slider.setValue(v)
        self._updating = False
        if emit:
            self.valueChanged.emit(v)

    def value(self):
        if self._cleared:
            return None
        return self.spin.value()

    def _set_cleared(self, cleared: bool):
        self._cleared = cleared
        self.spin.setEnabled(not cleared)
        self.slider.setEnabled(not cleared)
        if cleared:
            self._updating = True
            self.spin.setValue(0)
            self.slider.setValue(0)
            self._updating = False
