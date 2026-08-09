"""物品卡 WYSIWYG 预览控件：模拟游戏内掉落显示效果。

渲染：背景色块（含 Alpha）、边框色、物品名（颜色 + 字号）、可选光柱标识。
长名自动缩小字号不溢出。
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from app.styles import Color


def _qcolor(c: Color) -> QColor:
    r, g, b, a = c
    return QColor(r, g, b, a)


class ItemCard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.item_name = "示例物品"
        self.text_color: Color = (200, 200, 200, 255)
        self.bg_color: Optional[Color] = None
        self.border_color: Optional[Color] = None
        self.font_size: int = 24
        self.beam_color: Optional[Color] = None
        self.setMinimumSize(120, 72)
        self.setMaximumHeight(160)

    def set_card(self, name: str, text_color: Color, font_size: int,
                 bg_color: Optional[Color] = None,
                 border_color: Optional[Color] = None,
                 beam_color: Optional[Color] = None):
        self.item_name = name
        self.text_color = text_color
        self.font_size = font_size
        self.bg_color = bg_color
        self.border_color = border_color
        self.beam_color = beam_color
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        rect = QRectF(2, 2, w - 4, h - 4)

        # 背景
        if self.bg_color:
            p.fillRect(rect, _qcolor(self.bg_color))
        else:
            p.fillRect(rect, QColor(30, 30, 30))

        # 光柱：顶部一条高亮竖条
        if self.beam_color:
            beam = QRectF(6, 6, 10, h - 12)
            p.fillRect(beam, _qcolor(self.beam_color))

        # 边框
        if self.border_color:
            pen = QPen(_qcolor(self.border_color), 2)
            p.setPen(pen)
            p.drawRoundedRect(rect, 4, 4)

        # 物品名
        name = self.item_name
        font = QFont()
        font.setFamily("Microsoft YaHei")
        # 字号换算 + 自动缩小避免溢出
        size = max(9, min(44, int(self.font_size * 0.85)))
        while size > 9:
            font.setPixelSize(size)
            p.setFont(font)
            if p.fontMetrics().horizontalAdvance(name) <= w - 20:
                break
            size -= 1
        p.setFont(font)
        p.setPen(_qcolor(self.text_color))
        text_rect = QRectF(14, 0, w - 28, h)
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, name)
        p.end()
