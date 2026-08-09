"""导入页：扫描游戏目录 / 手动选择 / 拖拽打开 .filter 文件。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.importer import FilterFileInfo, ImportError, has_game_dirs, import_filter_file, scan_filters
from ui import texts

_FILTER_FILTER = "过滤器文件 (*.filter);;所有文件 (*.*)"


class ImportPage(QWidget):
    """打开请求信号：openRequested(FilterDocument, Path, str)（doc, 路径, 版本）。"""

    openRequested = pyqtSignal(object, object, str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._results: list[FilterFileInfo] = []

        header = QLabel(texts.IMPORT_HEADER)
        header.setStyleSheet("font-size: 22px; font-weight: bold;")
        subtitle = QLabel(texts.IMPORT_SUBTITLE)
        subtitle.setWordWrap(True)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda _i: self._open_selected())
        self.status_label = QLabel("")

        self.manual_btn = QPushButton(texts.MANUAL_BUTTON)
        self.manual_btn.clicked.connect(self._manual_pick)
        self.refresh_btn = QPushButton(texts.REFRESH_BUTTON)
        self.refresh_btn.clicked.connect(self.refresh)
        self.open_btn = QPushButton(texts.DROP_OPEN)
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_selected)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)

        drop = QFrame()
        drop.setFrameShape(QFrame.Shape.StyledPanel)
        drop_layout = QVBoxLayout(drop)
        drop_layout.addWidget(QLabel(texts.DROP_HINT), alignment=Qt.AlignmentFlag.AlignCenter)
        drop.setAcceptDrops(True)
        drop.dragEnterEvent = self._drag_enter
        drop.dropEvent = self._drop

        buttons = QHBoxLayout()
        buttons.addWidget(self.manual_btn)
        buttons.addWidget(self.refresh_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.open_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(header)
        layout.addWidget(subtitle)
        layout.addLayout(buttons)
        layout.addWidget(QLabel(texts.SCAN_SECTION))
        layout.addWidget(self.list_widget, 1)
        layout.addWidget(self.status_label)
        layout.addWidget(sep)
        layout.addWidget(drop)

        self.refresh()

    # ---- 扫描 -----------------------------------------------------------
    def refresh(self):
        self._results = scan_filters()
        self.list_widget.clear()
        if self._results:
            for info in self._results:
                item = QListWidgetItem(info.describe())
                item.setData(Qt.ItemDataRole.UserRole, info)
                self.list_widget.addItem(item)
            self.status_label.setText(f"找到 {len(self._results)} 个过滤器文件")
            self.open_btn.setEnabled(True)
        elif has_game_dirs():
            self.status_label.setText(texts.NO_FILTERS)
        else:
            self.status_label.setText(texts.NO_GAME_DIR)

    # ---- 打开 -----------------------------------------------------------
    def _selected_info(self):
        item = self.list_widget.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _open_selected(self):
        info = self._selected_info()
        if info is None:
            return
        self._open_path(info.path, info.version)

    def _manual_pick(self):
        path, _ = QFileDialog.getOpenFileName(self, texts.IMPORT_HEADER, "", _FILTER_FILTER)
        if path:
            self._open_path(Path(path), "未知")

    def _open_path(self, path: Path, version: str):
        try:
            doc = import_filter_file(path, self.config)
        except ImportError as exc:
            QMessageBox.critical(self, texts.ERR_TITLE, texts.ERR_IMPORT.format(e=exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, texts.ERR_TITLE, texts.ERR_PARSER.format(e=exc))
            return
        self.openRequested.emit(doc, path, version)

    # ---- 拖拽 -----------------------------------------------------------
    def _drag_enter(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def _drop(self, event):
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local and local.lower().endswith(".filter"):
                self._open_path(Path(local), "未知")
                break
