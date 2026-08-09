"""配置码对话框：导出 tab（主题/方案→文本+二维码+复制）与导入 tab（粘贴→校验→预览→应用）。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.codec import ConfigCode, decode, encode_share, encode_theme, max_qr_chars, validate_content
from app.config import Config
from app.editor import StyleEditor
from app.mapper import CnMapper
from app.parser import FilterDocument
from app.share import (
    apply_package,
    decode_package,
    encode_package,
    export_package,
    match_blocks,
)
from app.theme import ThemeLibrary, apply_theme, plan_theme
from app.writeback import WritebackError
from ui import texts
from widgets.qr_view import QRView


class ConfigCodeDialog(QDialog):
    """配置码管理对话框。"""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.config = window.config
        self.mapper = window.mapper
        self.editor = window.editor
        self.doc = window.doc
        self._decoded: ConfigCode | None = None

        self.setWindowTitle(texts.CONFIG_TITLE)
        self.resize(720, 520)
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_export_tab(), texts.CONFIG_TAB_EXPORT)
        self.tabs.addTab(self._build_import_tab(), texts.CONFIG_TAB_IMPORT)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        close_btn = QPushButton(texts.CONFIG_BTN_CLOSE)
        close_btn.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(close_btn, 0, alignment=Qt.AlignmentFlag.AlignRight)

    # --------------------- 导出 Tab ---------------------
    def _build_export_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        # 类型选择
        type_row = QHBoxLayout()
        type_row.addWidget(QLabel(texts.CONFIG_TYPE))
        self.export_type_combo = self._make_type_combo()
        type_row.addWidget(self.export_type_combo)
        type_row.addStretch(1)
        layout.addLayout(type_row)

        # 主题选择（仅导出主题时显示）
        self.theme_list = QListWidget()
        self.theme_list.setMaximumHeight(120)
        self.theme_list.currentItemChanged.connect(self._on_theme_selected)
        layout.addWidget(QLabel(texts.CONFIG_CHOOSE_THEME))
        layout.addWidget(self.theme_list)

        # 生成按钮
        gen_btn = QPushButton(texts.CONFIG_GENERATE)
        gen_btn.clicked.connect(self._generate)
        layout.addWidget(gen_btn)

        # 结果显示
        layout.addWidget(QLabel(texts.CONFIG_TEXT_LABEL))
        self.export_text = QTextEdit()
        self.export_text.setReadOnly(True)
        self.export_text.setMaximumHeight(100)
        layout.addWidget(self.export_text)

        # 二维码预览
        layout.addWidget(QLabel("二维码预览"))
        self.qr_view = QRView()
        self.qr_view.setMinimumSize(200, 200)
        layout.addWidget(self.qr_view, alignment=Qt.AlignmentFlag.AlignHCenter)

        # 复制按钮
        copy_btn = QPushButton(texts.CONFIG_COPY)
        copy_btn.clicked.connect(self._copy_text)
        layout.addWidget(copy_btn, 0, alignment=Qt.AlignmentFlag.AlignRight)

        return w

    def _make_type_combo(self):
        from PyQt6.QtWidgets import QComboBox
        combo = QComboBox()
        combo.addItem(texts.CONFIG_TYPE_THEME, "theme")
        combo.addItem(texts.CONFIG_TYPE_SHARE, "share")
        combo.currentIndexChanged.connect(self._on_export_type_changed)
        return combo

    def _on_export_type_changed(self):
        is_theme = self.export_type_combo.currentData() == "theme"
        self.theme_list.setVisible(is_theme)
        self._reload_theme_list()
        self.export_text.clear()
        self.qr_view.set_qr(None)

    def _reload_theme_list(self):
        self.theme_list.clear()
        lib = ThemeLibrary(self.config)
        for theme in lib.list_themes():
            item = QListWidgetItem(theme.name + ("  [内置]" if lib.is_builtin(theme.name) else ""))
            item.setData(256, theme.name)
            self.theme_list.addItem(item)
        if self.theme_list.count():
            self.theme_list.setCurrentRow(0)

    def _on_theme_selected(self):
        self.export_text.clear()
        self.qr_view.set_qr(None)

    def _generate(self):
        if self.doc is None:
            QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_NO_DOC)
            return

        type_ = self.export_type_combo.currentData()
        if type_ == "theme":
            item = self.theme_list.currentItem()
            if item is None:
                QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_EMPTY_THEME)
                return
            lib = ThemeLibrary(self.config)
            theme = lib.get(item.data(256))
            if theme is None:
                QMessageBox.warning(self, texts.CONFIG_TITLE, texts.CONFIG_INVALID.format(reason="主题不存在"))
                return
            code_text = encode_theme(theme)
        else:  # share
            try:
                pkg = export_package(self.editor, self.doc, self.mapper)
            except Exception as exc:
                QMessageBox.warning(self, texts.CONFIG_TITLE, texts.CONFIG_INVALID.format(reason=str(exc)))
                return
            code_text = encode_share(pkg)

        if len(code_text) > max_qr_chars():
            self.qr_view.set_qr(None)
            QMessageBox.warning(self, texts.CONFIG_TITLE, texts.CONFIG_QR_FAIL)
        else:
            self.qr_view.set_qr(code_text)

        self.export_text.setPlainText(code_text)
        QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_GENERATED)

    def _copy_text(self):
        text = self.export_text.toPlainText().strip()
        if not text:
            return
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_COPY_OK)

    # --------------------- 导入 Tab ---------------------
    def _build_import_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        layout.addWidget(QLabel(texts.CONFIG_IMPORT_HINT))
        self.import_text = QTextEdit()
        self.import_text.setPlaceholderText(texts.CONFIG_PASTE_LABEL)
        self.import_text.setMaximumHeight(80)
        layout.addWidget(self.import_text)

        parse_btn = QPushButton(texts.CONFIG_PARSE)
        parse_btn.clicked.connect(self._parse)
        layout.addWidget(parse_btn)

        layout.addWidget(QLabel(texts.CONFIG_PREVIEW_LABEL))
        self.import_preview = QTextEdit()
        self.import_preview.setReadOnly(True)
        self.import_preview.setMaximumHeight(120)
        layout.addWidget(self.import_preview)

        apply_btn = QPushButton(texts.CONFIG_APPLY)
        apply_btn.clicked.connect(self._apply)
        layout.addWidget(apply_btn, 0, alignment=Qt.AlignmentFlag.AlignRight)

        return w

    def _parse(self):
        text = self.import_text.toPlainText().strip()
        if not text:
            QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_NO_DATA)
            return

        code, err = decode(text)
        if code is None:
            self._decoded = None
            self.import_preview.setPlainText(texts.CONFIG_INVALID.format(reason=err))
            return

        obj, err = validate_content(code)
        if obj is None:
            self._decoded = None
            self.import_preview.setPlainText(texts.CONFIG_INVALID.format(reason=err))
            return

        self._decoded = code
        if code.type == "theme":
            from app.theme import theme_from_dict
            theme, _ = theme_from_dict(code.data)
            if theme is None:
                self.import_preview.setPlainText(texts.CONFIG_INVALID.format(reason="主题数据无效"))
                return
            if self.doc is None:
                self.import_preview.setPlainText(texts.CONFIG_NO_DOC)
                return
            plan = plan_theme(self.doc, theme, self.mapper)
            hit = sum(len(v) for v in plan.per_slot.values())
            self.import_preview.setPlainText(
                texts.CONFIG_PREVIEW_THEME_TEMPLATE.format(name=theme.name, hit=hit, miss=plan.unmatched)
            )
        else:  # share
            if self.doc is None:
                self.import_preview.setPlainText(texts.CONFIG_NO_DOC)
                return
            from app.share import match_blocks
            matched, unmatched = match_blocks(self.doc, code.data)
            total_matched = sum(len(hits) for hits in matched)
            name = code.data.get("meta", {}).get("name", "未命名方案")
            self.import_preview.setPlainText(
                texts.CONFIG_PREVIEW_SHARE_TEMPLATE.format(name=name, hit=total_matched, miss=unmatched)
            )

    def _apply(self):
        if self._decoded is None:
            QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_NEED_PARSE)
            return
        if self.doc is None or self.editor is None:
            QMessageBox.information(self, texts.CONFIG_TITLE, texts.CONFIG_NO_DOC)
            return

        filter_dir = self.window.current_path.parent if self.window.current_path else None
        if self._decoded.type == "theme":
            from app.theme import theme_from_dict
            theme, _ = theme_from_dict(self._decoded.data)
            if theme is None:
                QMessageBox.warning(self, texts.CONFIG_TITLE, texts.CONFIG_INVALID.format(reason="主题数据无效"))
                return
            try:
                result = apply_theme(self.editor, theme, self.mapper,
                                     config=self.window.config, filter_dir=filter_dir)
            except WritebackError as exc:
                QMessageBox.warning(self, texts.CONFIG_TITLE,
                                    texts.CONFIG_INVALID.format(reason=exc))
                return
            self.window._on_document_changed()
            QMessageBox.information(
                self, texts.CONFIG_TITLE,
                texts.CONFIG_APPLIED_THEME_TEMPLATE.format(
                    name=theme.name, lines=result.applied_lines, miss=result.unmatched)
            )
        else:  # share
            from app.share import apply_package, match_blocks
            matched, unmatched = match_blocks(self.doc, self._decoded.data)
            try:
                result = apply_package(self.editor, self._decoded.data, matched,
                                       config=self.window.config, filter_dir=filter_dir)
            except WritebackError as exc:
                QMessageBox.warning(self, texts.CONFIG_TITLE,
                                    texts.CONFIG_INVALID.format(reason=exc))
                return
            self.window._on_document_changed()
            msg = texts.CONFIG_APPLIED_SHARE_TEMPLATE.format(
                name=self._decoded.data.get("meta", {}).get("name", "未命名方案"),
                lines=result.applied_styles
            )
            if result.skipped_styles:
                msg += "\n\n" + texts.SHARE_SKIPPED_TEMPLATE.format(
                    n=result.skipped_styles,
                    directives="、".join(result.skipped_directives),
                )
            QMessageBox.information(self, texts.CONFIG_TITLE, msg)

    # ------------------------------------------------------------------ 通用
    def _on_tab_changed(self, idx: int):
        if idx == 0:
            self._reload_theme_list()

    def reject(self):
        super().reject()


def manage_config_code(window) -> None:
    dialog = ConfigCodeDialog(window)
    dialog.exec()