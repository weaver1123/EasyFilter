"""二维码自绘控件：把 app.qrcode 的模块矩阵用 QPainter 按像素缩放绘制。

不依赖图片文件 / Pillow，随窗口缩放保持清晰（按模块等比分块绘制）。
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from app.qrcode import make_qr, matrix_with_quiet_zone

QUIET = 4  # 静区模块数（QR 规范要求 >=4）


class QRView(QWidget):
    """显示二维码。调用 set_code(QrCode) 更新，或 set_qr(text) 直接生成并显示。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._modules: list[list[bool]] | None = None
        self.setMinimumSize(160, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_code(self, modules: list[list[bool]] | None):
        self._modules = modules
        self.update()

    def set_qr(self, text: str | None):
        """直接接受文本，内部生成二维码并显示。"""
        if text is None:
            self._modules = None
            self.update()
            return
        try:
            qr = make_qr(text)
            self._modules = matrix_with_quiet_zone(qr.modules, quiet=QUIET)
        except Exception:
            self._modules = None
        self.update()

    def clear(self):
        self.set_code(None)

    def sizeHint(self):
        from PyQt6.QtCore import QSize

        return QSize(220, 220)

    def _draw(self, painter: QPainter):
        rect = QRectF(self.rect())
        painter.fillRect(rect, QColor("white"))
        if not self._modules:
            painter.setPen(QColor("#888"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "生成配置码后在此显示二维码")
            return

        n = len(self._modules) + QUIET * 2
        cell = min(rect.width(), rect.height()) / n
        size = cell * n
        left = (rect.width() - size) / 2
        top = (rect.height() - size) / 2
        painter.setPen(QPen(QColor("white"), 0))
        painter.setBrush(QColor("black"))
        for r in range(len(self._modules)):
            y = top + (r + QUIET) * cell
            for c in range(len(self._modules[r])):
                if self._modules[r][c]:
                    painter.drawRect(QRectF(left + (c + QUIET) * cell, y, cell, cell))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self._draw(painter)
