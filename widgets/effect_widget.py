"""特效控件：掉落光柱颜色（PlayEffect）+ 小地图图标（MinimapIcon）。

光柱：命名颜色色块按钮，点击即写回；「无光柱」清除。
图标：尺寸(0-2)/颜色/形状三个下拉联动；「无图标」清除。
实时写回（beamChanged / iconChanged），None 表示无对应特效。
"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.styles import EFFECT_COLORS, EFFECT_COLOR_RGB, MAP_ICON_SHAPES, Effect, MapIcon
from ui import texts


class EffectWidget(QWidget):
    beamChanged = pyqtSignal(object)  # None | str（命名颜色）
    iconChanged = pyqtSignal(object)  # None | MapIcon

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self._beam: str | None = None
        self._icon: MapIcon | None = None

        # ---- 光柱颜色 ----
        self.beam_status = QLabel(texts.EFFECT_NO_BEAM)
        self.beam_status.setWordWrap(True)
        beam_row = QHBoxLayout()
        beam_row.addWidget(QLabel(texts.EFFECT_BEAM))
        self._beam_buttons = []
        for color in EFFECT_COLORS:
            rgb = EFFECT_COLOR_RGB[color]
            btn = QToolButton()
            btn.setFixedSize(24, 24)
            q = QColor(*rgb[:3])
            btn.setStyleSheet(
                f"QToolButton {{ background: {q.name()}; border: 1px solid #888;"
                " border-radius: 4px; }"
            )
            btn.setToolTip(color)
            btn.clicked.connect(lambda _=False, c=color: self._pick_beam(c))
            beam_row.addWidget(btn)
            self._beam_buttons.append((btn, color))
        self.beam_none_btn = QPushButton(texts.EFFECT_NO_BEAM_BTN)
        self.beam_none_btn.clicked.connect(lambda: self._pick_beam(None))
        beam_row.addWidget(self.beam_none_btn)
        beam_row.addStretch(1)

        # ---- 小地图图标 ----
        self.icon_status = QLabel(texts.EFFECT_NO_ICON)
        self.icon_status.setWordWrap(True)
        icon_row = QHBoxLayout()
        icon_row.addWidget(QLabel(texts.EFFECT_ICON))
        self.size_combo = QComboBox()
        self.size_combo.addItem(texts.EFFECT_ICON_NONE, None)
        for s in (0, 1, 2):
            self.size_combo.addItem(
                f"{texts.EFFECT_ICON_SIZE_PREFIX} {s}", s)
        self.color_combo = QComboBox()
        self.shape_combo = QComboBox()
        for c in EFFECT_COLORS:
            self.color_combo.addItem(c, c)
        for sh in MAP_ICON_SHAPES:
            self.shape_combo.addItem(sh, sh)
        self.icon_none_btn = QPushButton(texts.EFFECT_ICON_NONE_BTN)
        self.icon_none_btn.clicked.connect(self._pick_icon_none)
        icon_row.addWidget(self.size_combo)
        icon_row.addWidget(self.color_combo)
        icon_row.addWidget(self.shape_combo)
        icon_row.addWidget(self.icon_none_btn)
        icon_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.beam_status)
        layout.addLayout(beam_row)
        layout.addWidget(self.icon_status)
        layout.addLayout(icon_row)

        self.size_combo.currentIndexChanged.connect(self._on_icon_part)
        self.color_combo.currentIndexChanged.connect(self._on_icon_part)
        self.shape_combo.currentIndexChanged.connect(self._on_icon_part)

    # ---- 光柱 -----------------------------------------------------------
    def _pick_beam(self, color: str | None):
        self._beam = color
        self._set_beam_ui(color)
        self.beamChanged.emit(color)

    def _set_beam_ui(self, color: str | None):
        self._beam = color
        for btn, c in self._beam_buttons:
            selected = c == color
            btn.setStyleSheet(
                f"QToolButton {{ background: {QColor(*EFFECT_COLOR_RGB[c][:3]).name()};"
                f" border: {('2px solid #0000cc' if selected else '1px solid #888')};"
                " border-radius: 4px; }"
            )
        if color:
            self.beam_status.setText(texts.EFFECT_BEAM_LABEL.format(color=color))
        else:
            self.beam_status.setText(texts.EFFECT_NO_BEAM)

    def beam(self) -> str | None:
        return self._beam

    # ---- 小地图图标 -----------------------------------------------------
    def _pick_icon_none(self):
        self._loading = True
        self.size_combo.setCurrentIndex(0)
        self._loading = False
        self._icon = None
        self.icon_status.setText(texts.EFFECT_NO_ICON)
        self.iconChanged.emit(None)

    def _on_icon_part(self, *_args):
        if self._loading:
            return
        if self.size_combo.currentData() is None:
            self._icon = None
            self.icon_status.setText(texts.EFFECT_NO_ICON)
            self.iconChanged.emit(None)
            return
        icon = MapIcon(
            size=int(self.size_combo.currentData()),
            color=str(self.color_combo.currentData()),
            shape=str(self.shape_combo.currentData()),
        )
        self._icon = icon
        self.icon_status.setText(
            texts.EFFECT_ICON_LABEL.format(icon=icon.to_text()))
        self.iconChanged.emit(icon)

    def _set_icon_ui(self, icon: MapIcon | None):
        self._icon = icon
        self._loading = True
        try:
            if icon is None:
                self.size_combo.setCurrentIndex(0)
            else:
                for i in range(self.size_combo.count()):
                    if self.size_combo.itemData(i) == icon.size:
                        self.size_combo.setCurrentIndex(i)
                        break
                ci = self.color_combo.findData(icon.color)
                if ci >= 0:
                    self.color_combo.setCurrentIndex(ci)
                si = self.shape_combo.findData(icon.shape)
                if si >= 0:
                    self.shape_combo.setCurrentIndex(si)
        finally:
            self._loading = False
        if icon is not None:
            self.icon_status.setText(
                texts.EFFECT_ICON_LABEL.format(icon=icon.to_text()))
        else:
            self.icon_status.setText(texts.EFFECT_NO_ICON)

    def icon(self) -> MapIcon | None:
        return self._icon

    # ---- 状态 -----------------------------------------------------------
    def set_effect(self, effect: Effect | None):
        beam = effect.play_effect if effect is not None else None
        icon = effect.map_icon if effect is not None else None
        self._set_beam_ui(beam)
        self._set_icon_ui(icon)

    def effect(self) -> Effect:
        return Effect(play_effect=self._beam, map_icon=self._icon)
