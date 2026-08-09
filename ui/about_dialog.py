"""关于对话框：版本、免责、官方渠道、更新指引与禁止二次分发声明。"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.config import APP_VERSION
from ui import texts


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(texts.ABOUT_BTN)
        self.setMinimumWidth(480)

        te = QPlainTextEdit()
        te.setPlainText(self.about_text())
        te.setReadOnly(True)

        close_btn = QPushButton(texts.APP_EXIT)
        close_btn.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(te)
        layout.addLayout(row)

    def about_text(self) -> str:
        return texts.ABOUT_TEMPLATE.format(
            version=APP_VERSION,
            channel=texts.OFFICIAL_CHANNEL,
            update=texts.UPDATE_HINT,
            anti_repack=texts.ANTI_REPACK_TEXT,
        )
