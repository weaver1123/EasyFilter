"""主窗口：导入页 + 编辑视图（规则树 | 编辑面板 | 预览），工具栏与对话框。"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.backup import BackupStore
from app.checker import collect_fixes, has_fixable_issues, inspect
from app.config import APP_VERSION, Config, get_config
from app.editor import StyleEditor
from app.logging_util import setup_logging
from app.mapper import CnMapper, get_mapper
from app.parser import parse_filter_text
from app.session import clear_session, load_session
from app.sound_deploy import deploy_custom_sound
from app.styles import Sound
from app.writeback import WritebackError, build_partial_document, save_document, save_document_as
from ui import texts
from ui.about_dialog import AboutDialog
from ui.editor_panel import EditorPanel
from ui.import_page import ImportPage
from ui.preview_panel import PreviewPanel
from ui.rule_tree import RuleTree
from ui.share_dialog import export_share_package, import_share_package
from ui.sound_library_dialog import manage_sound_library, pick_custom_sound
from ui.theme_dialog import manage_themes
from ui.config_code_dialog import manage_config_code
from widgets.color_widget import ColorWidget
from widgets.effect_widget import EffectWidget
from widgets.font_size_widget import FontSizeWidget
from widgets.sound_widget import SoundWidget

_FILTER_FILTER = "过滤器文件 (*.filter);;所有文件 (*.*)"


class MainWindow(QMainWindow):
    def __init__(self, config: Config | None = None, mapper: CnMapper | None = None):
        super().__init__()
        self.config = config or get_config()
        self.config.ensure_dirs()
        self.logger = setup_logging(self.config.logs_dir)
        self.mapper = mapper or get_mapper()
        if self.mapper.load_error:
            self.statusBar().showMessage(texts.ERR_LOAD_MAPPING)

        self.doc = None
        self.editor: StyleEditor | None = None
        self.current_path: Path | None = None
        self.dirty = False
        self._restored_session = False
        self._actions = {}
        self._saved_doc = None

        self._build_ui()

        self.setWindowTitle(self._title())
        self.resize(1180, 760)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.toolbar = self.addToolBar(texts.TOOLBAR_OPEN)
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        for label, slot in (
            (texts.TOOLBAR_OPEN, self.show_import_page),
            (texts.TOOLBAR_SAVE, self.save),
            (texts.TOOLBAR_SAVE_AS, self.save_as),
            (texts.TOOLBAR_UNDO, self.undo),
            (texts.TOOLBAR_REDO, self.redo),
            (texts.TOOLBAR_HISTORY, self.show_history),
            (texts.TOOLBAR_CHECK, self.show_health_check),
            (texts.TOOLBAR_GLOBAL, self.show_global_styles),
            (texts.TOOLBAR_SOUNDLIB, self.show_sound_library),
            (texts.TOOLBAR_SHARE, self.show_share),
            (texts.TOOLBAR_THEME, self.show_themes),
            (texts.TOOLBAR_CONFIG, self.show_config_code),
            (texts.ABOUT_BTN, self.show_about),
        ):
            act = self.toolbar.addAction(label)
            act.triggered.connect(slot)
            if label in (texts.TOOLBAR_UNDO, texts.TOOLBAR_REDO):
                act.setEnabled(False)
            self._actions[label] = act

        self.import_page = ImportPage(self.config)
        self.import_page.openRequested.connect(self._open_document)

        self.rule_tree = RuleTree()
        self.rule_search = QLineEdit()
        self.rule_search.setPlaceholderText(texts.TREE_SEARCH_PLACEHOLDER)
        self.rule_search.setClearButtonEnabled(True)
        self.rule_search.textChanged.connect(self.rule_tree.set_filter_text)
        tree_box = QWidget()
        tree_layout = QVBoxLayout(tree_box)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.addWidget(self.rule_search)
        tree_layout.addWidget(self.rule_tree, 1)
        self.editor_panel = EditorPanel(self.editor if self.editor else StyleEditor(parse_filter_text("", encoding="utf-8")), self.mapper, config=self.config)
        self.preview_panel = PreviewPanel(self.editor if self.editor else StyleEditor(parse_filter_text("", encoding="utf-8")), self.mapper)

        from PyQt6.QtWidgets import QTabWidget

        self.right_tabs = QTabWidget()
        self.right_tabs.addTab(self.preview_panel, texts.PREVIEW_TITLE)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(tree_box)
        self.splitter.addWidget(self.editor_panel)
        self.splitter.addWidget(self.right_tabs)
        self.splitter.setSizes([320, 420, 440])

        editor_view = QWidget()
        ev_layout = QVBoxLayout(editor_view)
        ev_layout.setContentsMargins(0, 0, 0, 0)
        ev_layout.addWidget(self.splitter)

        self.stack = QWidget()
        self._stack_layout = QVBoxLayout(self.stack)
        self._stack_layout.setContentsMargins(0, 0, 0, 0)
        self._stack_layout.addWidget(self.import_page)
        self._stack_layout.addWidget(editor_view)
        self.editor_view = editor_view
        self.setCentralWidget(self.stack)

        self.rule_tree.blocksSelected.connect(self._on_selection)
        self.editor_panel.documentChanged.connect(self._on_document_changed)
        self.editor_panel.saveCurrentRequested.connect(self.save_current_block)
        self.editor_panel.revertRequested.connect(self.revert_current_block)
        self.editor_panel.soundRevertRequested.connect(self.revert_sound_current_block)
        self.editor_panel.custom_sound_deploy = self._deploy_custom_sound
        self.preview_panel.documentChanged.connect(self._on_document_changed)
        self.preview_panel.locateRequested.connect(self._locate_in_tree)
        self.editor_view.hide()

    # ------------------------------------------------------------------ 视图切换
    def show_import_page(self):
        if self.dirty and self.doc is not None:
            ret = QMessageBox.question(
                self, texts.UNSAVED_TITLE, texts.UNSAVED_PROMPT,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            )
            if ret == QMessageBox.StandardButton.Cancel:
                return
            if ret == QMessageBox.StandardButton.Yes and not self.save():
                return
        self.editor_view.hide()
        self.import_page.show()
        self.import_page.refresh()

    def _show_editor_view(self):
        self.import_page.hide()
        self.editor_view.show()

    # ------------------------------------------------------------------ 文档
    def _open_document(self, doc, path: Path, version: str, from_session: bool = False):
        if self.dirty and not from_session and self.doc is not None:
            ret = QMessageBox.question(
                self, texts.UNSAVED_TITLE, texts.UNSAVED_PROMPT,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            )
            if ret == QMessageBox.StandardButton.Cancel:
                return
            if ret == QMessageBox.StandardButton.Yes and not self.save():
                return
        self._set_document(doc, Path(path), from_session=from_session)
        self._show_editor_view()

    def _set_document(self, doc, path: Path, from_session: bool = False):
        self.doc = doc
        self.editor = StyleEditor(doc)
        self.current_path = path
        self.dirty = False
        self._saved_doc = copy.deepcopy(doc)
        self.rule_tree.set_document(doc, self.mapper)
        self.editor_panel.set_document(self.editor)
        self.preview_panel.set_document(self.editor)
        self.preview_panel.set_baseline(self._saved_doc)
        self._update_title()
        self._update_actions()
        if not from_session:
            self._auto_health_check()

    def try_restore_session(self):
        if self._restored_session:
            return
        self._restored_session = True
        session = load_session(self.config)
        if session is None or not session.dirty or not session.text:
            clear_session(self.config)
            return
        ret = QMessageBox.question(
            self, texts.SESSION_TITLE, texts.SESSION_PROMPT + "\n\n" + session.describe(),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ret == QMessageBox.StandardButton.Yes:
            try:
                doc = parse_filter_text(session.text, encoding=session.encoding,
                                        source_path=session.source_path)
            except Exception:  # noqa: BLE001
                clear_session(self.config)
                return
            self._open_document(doc, Path(session.source_path), "未知", from_session=True)
        else:
            clear_session(self.config)

    # ------------------------------------------------------------------ 选择与变更
    def _on_selection(self, indices: list[int]):
        self.editor_panel.set_selection(indices)
        self.preview_panel.update_for_selection(indices)

    def _locate_in_tree(self, index: int):
        self.rule_tree.scroll_to_block(index)

    def _on_document_changed(self):
        self.dirty = True
        self._update_title()
        self._update_actions()
        self.rule_tree.reload()
        indices = self.rule_tree.selected_block_indices()
        self.editor_panel.set_selection(indices)
        self.preview_panel.update_for_selection(indices)

    # ------------------------------------------------------------------ 撤销/重做
    def undo(self):
        if self.editor and self.editor.can_undo:
            self.editor.undo()
            self._on_document_changed()

    def redo(self):
        if self.editor and self.editor.can_redo:
            self.editor.redo()
            self._on_document_changed()

    def _update_actions(self):
        if texts.TOOLBAR_UNDO in self._actions:
            self._actions[texts.TOOLBAR_UNDO].setEnabled(bool(self.editor and self.editor.can_undo))
        if texts.TOOLBAR_REDO in self._actions:
            self._actions[texts.TOOLBAR_REDO].setEnabled(bool(self.editor and self.editor.can_redo))

    # ------------------------------------------------------------------ 保存
    def save(self) -> bool:
        if self.doc is None:
            return False
        if self.current_path is None:
            return self.save_as()
        try:
            save_document(self.doc, self.current_path, self.config,
                          baseline=self._saved_doc)
        except WritebackError as exc:
            QMessageBox.warning(self, texts.ERR_TITLE,
                                texts.SAVE_FAILED_TEMPLATE.format(reason=exc))
            return False
        except OSError as exc:
            QMessageBox.warning(self, texts.ERR_TITLE,
                                texts.SAVE_FAILED_TEMPLATE.format(reason=exc))
            return False
        self.dirty = False
        self._saved_doc = copy.deepcopy(self.doc)
        self.preview_panel.set_baseline(self._saved_doc)
        clear_session(self.config)
        self._update_title()
        QMessageBox.information(self, texts.APP_TITLE,
                                texts.SAVE_OK_TEMPLATE.format(path=self.current_path))
        return True

    def save_as(self) -> bool:
        if self.doc is None:
            return False
        start = str(self.current_path) if self.current_path else ""
        path, _ = QFileDialog.getSaveFileName(self, texts.TOOLBAR_SAVE_AS, start, _FILTER_FILTER)
        if not path:
            return False
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".filter")
        try:
            save_document_as(self.doc, target, self.config, baseline=self._saved_doc)
        except (WritebackError, OSError) as exc:
            QMessageBox.warning(self, texts.ERR_TITLE,
                                texts.SAVE_FAILED_TEMPLATE.format(reason=exc))
            return False
        self.current_path = target
        self.doc.source_path = str(target)
        self.dirty = False
        self._saved_doc = copy.deepcopy(self.doc)
        self.preview_panel.set_baseline(self._saved_doc)
        clear_session(self.config)
        self._update_title()
        QMessageBox.information(self, texts.APP_TITLE,
                                texts.SAVE_AS_OK_TEMPLATE.format(path=target))
        return True

    def save_current_block(self) -> None:
        """局部提交：只把当前选中规则块的改动写入磁盘，其他块保持磁盘原样。"""
        if self.doc is None or self.editor is None:
            return
        indices = self.rule_tree.selected_block_indices()
        if not indices:
            QMessageBox.information(self, texts.APP_TITLE, texts.SAVE_BLOCK_NO_SELECTION)
            return
        if self.current_path is None:
            QMessageBox.information(self, texts.APP_TITLE, texts.SAVE_BLOCK_NO_FILE)
            return
        base = self._saved_doc if self._saved_doc is not None else self.doc
        try:
            partial = build_partial_document(base, self.doc, set(indices))
        except WritebackError as exc:
            QMessageBox.warning(self, texts.ERR_TITLE, str(exc))
            return
        try:
            save_document(partial, self.current_path, self.config,
                          note="局部保存当前规则块", baseline=self._saved_doc)
        except (WritebackError, OSError) as exc:
            QMessageBox.warning(self, texts.ERR_TITLE,
                                texts.SAVE_FAILED_TEMPLATE.format(reason=exc))
            return
        self._saved_doc = copy.deepcopy(partial)
        self.preview_panel.set_baseline(self._saved_doc)
        self.dirty = self.doc.serialize() != self._saved_doc.serialize()
        self._update_title()
        QMessageBox.information(self, texts.APP_TITLE,
                                texts.SAVE_BLOCK_OK.format(path=self.current_path))

    def revert_current_block(self) -> None:
        """撤销当前选中规则块的本次改动，恢复到上一次保存的状态。"""
        if self.doc is None or self.editor is None:
            return
        indices = self.rule_tree.selected_block_indices()
        if not indices:
            QMessageBox.information(self, texts.APP_TITLE, texts.SAVE_BLOCK_NO_SELECTION)
            return
        base = self._saved_doc
        if base is None or len(base.blocks) != len(self.doc.blocks):
            QMessageBox.information(self, texts.APP_TITLE, texts.REVERT_BLOCK_NO_BASE)
            return
        try:
            reverted = build_partial_document(self.doc, base, set(indices))
        except WritebackError as exc:
            QMessageBox.warning(self, texts.ERR_TITLE, str(exc))
            return
        self.editor.doc = reverted
        self.editor.clear_history()
        self.doc = reverted
        self.preview_panel.set_baseline(base)
        self._on_document_changed()
        self.dirty = reverted.serialize() != base.serialize()
        self._update_actions()
        QMessageBox.information(self, texts.APP_TITLE, texts.REVERT_BLOCK_OK)

    def revert_sound_current_block(self) -> None:
        """撤销当前选中块的音效改动，恢复到保存时的原音效。"""
        if self.doc is None or self.editor is None:
            return
        indices = self.rule_tree.selected_block_indices()
        if not indices:
            return
        base = self._saved_doc
        if base is None or len(base.blocks) != len(self.doc.blocks):
            return
        base_editor = StyleEditor(base)
        target = base_editor.block_sound(base.blocks[indices[0]])
        if target is None:
            self.editor.remove_sound_blocks(indices)
        elif target.kind == "custom":
            self.editor.set_blocks_custom_sound(indices, target.custom_path)
        else:
            self.editor.set_blocks_sound(indices, target)
        self._on_document_changed()

    def _title(self) -> str:
        if self.current_path is None:
            return f"EasyFilter v{APP_VERSION}"
        name = Path(self.current_path).name
        marker = "*" if self.dirty else ""
        return f"{marker}{name} - EasyFilter v{APP_VERSION}"

    def _update_title(self):
        self.setWindowTitle(self._title())

    # ------------------------------------------------------------------ 体检
    def _auto_health_check(self):
        if self.doc is None:
            return
        result = inspect(self.doc)
        if result.ok:
            return
        self.show_health_check()

    def show_health_check(self):
        if self.doc is None:
            return
        result = inspect(self.doc)
        if result.ok:
            QMessageBox.information(self, texts.CHECK_TITLE, texts.CHECK_NONE)
            return
        msg = result.summary()
        if result.problem_count <= 10:
            lines = "\n".join(f"· {i.message}" for i in result.issues[:10])
            msg += "\n\n" + lines
        box = QMessageBox(self)
        box.setWindowTitle(texts.CHECK_TITLE)
        box.setText(msg)
        if has_fixable_issues(self.doc):
            fix_btn = box.addButton(texts.CHECK_BTN_FIX, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(texts.CHECK_BTN_OK, QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is None or clicked.text() != texts.CHECK_BTN_FIX:
            return
        changes = collect_fixes(self.doc)
        n = self.editor.apply_raw_changes(changes, "体检自动修复")
        self._on_document_changed()
        fixed = inspect(self.doc)
        if fixed.ok:
            QMessageBox.information(self, texts.CHECK_TITLE,
                                    texts.CHECK_FIXED_TEMPLATE.format(n=n))
        else:
            QMessageBox.information(self, texts.CHECK_TITLE,
                                    texts.CHECK_FIXED_TEMPLATE.format(n=n) + "\n\n" + fixed.summary())
        complex_list = [i for i in fixed.issues if not i.fixable]
        if complex_list:
            QMessageBox.warning(self, texts.CHECK_TITLE,
                                texts.CHECK_COMPLEX_TEMPLATE.format(n=len(complex_list)))

    # ------------------------------------------------------------------ 版本历史
    def show_history(self):
        if self.doc is None:
            return
        store = BackupStore(self.config)
        records = store.list_backups()
        if not records:
            QMessageBox.information(self, texts.HISTORY_TITLE, texts.HISTORY_EMPTY)
            return

        dlg = QDialog(self)
        dlg.setWindowTitle(texts.HISTORY_TITLE)
        dlg.resize(760, 420)
        table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels([texts.HISTORY_COL_TIME, texts.HISTORY_COL_NOTE, texts.HISTORY_COL_SIZE])
        table.horizontalHeader().setStretchLastSection(True)
        for rec in records:
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(rec.time.strftime("%Y-%m-%d %H:%M:%S")))
            table.setItem(row, 1, QTableWidgetItem(rec.note or rec.source_name))
            table.setItem(row, 2, QTableWidgetItem(f"{rec.size} B"))
        preview_btn = QPushButton(texts.HISTORY_BTN_PREVIEW)
        restore_btn = QPushButton(texts.HISTORY_BTN_RESTORE)
        clear_btn = QPushButton(texts.HISTORY_BTN_CLEAR)
        row_btn = QHBoxLayout()
        row_btn.addWidget(preview_btn)
        row_btn.addWidget(restore_btn)
        row_btn.addStretch(1)
        row_btn.addWidget(clear_btn)
        layout = QVBoxLayout(dlg)
        layout.addWidget(table)
        layout.addLayout(row_btn)

        def selected_record():
            row = table.currentRow()
            if row < 0:
                return None
            return records[row]

        def do_preview():
            rec = selected_record()
            if rec is None:
                return
            text = store.preview(rec)
            pv = QDialog(dlg)
            pv.setWindowTitle(texts.HISTORY_BTN_PREVIEW)
            pv.resize(640, 420)
            from PyQt6.QtWidgets import QPlainTextEdit
            te = QPlainTextEdit()
            te.setPlainText(text)
            te.setReadOnly(True)
            pv_layout = QVBoxLayout(pv)
            pv_layout.addWidget(te)
            pv.exec()

        def do_restore():
            rec = selected_record()
            if rec is None:
                return
            target = self.current_path
            if target is None:
                path, _ = QFileDialog.getSaveFileName(dlg, texts.HISTORY_BTN_RESTORE, "", _FILTER_FILTER)
                if not path:
                    return
                target = Path(path)
            summary = texts.DIFF_NO_CHANGE
            if self.doc is not None:
                try:
                    current_text = self.doc.serialize()
                    target_text = store.preview(rec)
                    diffs = sum(1 for a, b in zip(current_text.splitlines(), target_text.splitlines()) if a != b)
                    summary = f"差异行数：{diffs}"
                except Exception:  # noqa: BLE001
                    pass
            ret = QMessageBox.question(
                dlg, texts.HISTORY_TITLE,
                texts.RESTORE_CONFIRM_TEMPLATE.format(note=rec.note or rec.source_name, summary=summary),
            )
            if ret != QMessageBox.StandardButton.Yes:
                return
            store.restore_safe(rec, target)
            if self.current_path and str(target) == str(self.current_path):
                from app.parser import parse_filter_file
                try:
                    doc = parse_filter_file(target)
                    self._set_document(doc, target)
                except Exception:  # noqa: BLE001
                    pass
            dlg.accept()
            QMessageBox.information(self, texts.HISTORY_TITLE,
                                    texts.RESTORE_OK_TEMPLATE.format(note=rec.note or rec.source_name))

        def do_clear():
            ret = QMessageBox.question(dlg, texts.HISTORY_TITLE, texts.CLEAR_CONFIRM)
            if ret == QMessageBox.StandardButton.Yes:
                store.clear_all()
                dlg.accept()

        preview_btn.clicked.connect(do_preview)
        restore_btn.clicked.connect(do_restore)
        clear_btn.clicked.connect(do_clear)
        dlg.exec()

    # ------------------------------------------------------------------ 音效库 / 分享
    def show_sound_library(self):
        manage_sound_library(self.config, self, editor=self.editor)

    def show_share(self):
        from PyQt6.QtWidgets import QDialog

        dlg = QDialog(self)
        dlg.setWindowTitle(texts.SHARE_TITLE)
        dlg.resize(360, 180)
        label = QLabel("把当前的换肤方案导出为 .easyfilter 文件，或导入他人分享的方案。")
        label.setWordWrap(True)
        export_btn = QPushButton(texts.SHARE_EXPORT_BTN)
        import_btn = QPushButton(texts.SHARE_IMPORT_BTN)
        export_btn.clicked.connect(lambda: (export_share_package(self), dlg.accept()))
        import_btn.clicked.connect(lambda: (import_share_package(self), dlg.accept()))
        cancel_btn = QPushButton(texts.APP_EXIT)
        cancel_btn.clicked.connect(dlg.reject)
        btns = QVBoxLayout()
        btns.addWidget(export_btn)
        btns.addWidget(import_btn)
        btns.addWidget(cancel_btn)
        layout = QVBoxLayout(dlg)
        layout.addWidget(label)
        layout.addLayout(btns)
        dlg.exec()

    # ------------------------------------------------------------------ 全局样式
    def show_global_styles(self):
        if self.doc is None or not self.doc.blocks:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(texts.GLOBAL_TITLE)
        dlg.resize(440, 300)

        type_label = QLabel(texts.GLOBAL_CHOOSE)
        type_combo = self._make_style_type_combo()
        font_w = FontSizeWidget()
        color_text = ColorWidget(texts.GLOBAL_TEXT_COLOR)
        color_bg = ColorWidget(texts.GLOBAL_BG_COLOR, allow_transparent=True)
        color_border = ColorWidget(texts.GLOBAL_BORDER_COLOR)
        sound_w = SoundWidget(config=self.config)
        if self.current_path is not None:
            sound_w.set_filter_dir(self.current_path.parent)
        sound_w.customRequested.connect(lambda: self._global_custom_sound(sound_w))
        sound_w.remove_btn.hide()
        sound_w.revert_btn.hide()
        effect_w = EffectWidget()
        for w in (font_w, color_text, color_bg, color_border, sound_w, effect_w):
            w.hide()
        stack_container = QVBoxLayout()
        stack_container.addWidget(font_w)
        stack_container.addWidget(color_text)
        stack_container.addWidget(color_bg)
        stack_container.addWidget(color_border)
        stack_container.addWidget(sound_w)
        stack_container.addWidget(effect_w)

        def on_type(idx):
            for w in (font_w, color_text, color_bg, color_border, sound_w, effect_w):
                w.hide()
            visible = [font_w, color_text, color_bg, color_border, sound_w, effect_w]
            if 0 <= idx < len(visible):
                visible[idx].show()

        type_combo.currentIndexChanged.connect(on_type)
        on_type(0)

        ok_btn = QPushButton("确定")
        cancel_btn = QPushButton(texts.APP_EXIT)
        cancel_btn.clicked.connect(dlg.reject)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)

        layout = QVBoxLayout(dlg)
        layout.addWidget(type_label)
        layout.addWidget(type_combo)
        layout.addLayout(stack_container)
        layout.addLayout(btns)

        def do_apply():
            idx = type_combo.currentData()
            try:
                if idx == "font":
                    n = self.editor.set_global("SetFontSize", font_w.value())
                elif idx == "text":
                    if color_text.color() is None:
                        QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                        return
                    n = self.editor.set_global("SetTextColor", color_text.color())
                elif idx == "bg":
                    if color_bg.color() is None:
                        QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                        return
                    n = self.editor.set_global("SetBackgroundColor", color_bg.color())
                elif idx == "border":
                    if color_border.color() is None:
                        QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                        return
                    n = self.editor.set_global("SetBorderColor", color_border.color())
                elif idx == "sound":
                    snd = sound_w.sound()
                    n = self.editor.set_global_sound(snd) if snd is not None else self.editor.remove_sound_global()
                elif idx == "no_sound":
                    n = self.editor.remove_sound_global()
                elif idx == "beam":
                    if effect_w.beam() is None:
                        QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                        return
                    n = self.editor.set_global("PlayEffect", effect_w.beam())
                elif idx == "icon":
                    if effect_w.icon() is None:
                        QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                        return
                    n = self.editor.set_global("MinimapIcon", effect_w.icon())
                else:
                    n = 0
            except (ValueError, TypeError):
                n = 0
            if n == 0:
                QMessageBox.information(dlg, texts.GLOBAL_TITLE, texts.GLOBAL_NONE)
                return
            ret = QMessageBox.question(
                dlg, texts.GLOBAL_TITLE, texts.GLOBAL_CONFIRM_TEMPLATE.format(n=n))
            if ret != QMessageBox.StandardButton.Yes:
                return
            dlg.accept()
            self._on_document_changed()

        ok_btn.clicked.connect(do_apply)
        dlg.exec()

    def _global_custom_sound(self, sound_w: SoundWidget):
        snd = pick_custom_sound(self.config, self, editor=self.editor)
        if snd is not None:
            snd = self._deploy_custom_sound(snd)
            if snd is None:
                return
            sound_w.set_custom(snd)

    # ------------------------------------------------------------------ 自定义音效落地
    def _deploy_custom_sound(self, snd: Sound) -> Sound | None:
        """把选中的自定义音效复制到过滤器目录的 Sounds 文件夹，返回更新引用路径的 Sound。

        未打开文件时原样返回（保存时仍会尝试物化到过滤器目录）；复制失败返回 None。
        """
        if snd is None or self.current_path is None:
            return snd
        filter_dir = self.current_path.parent
        filename = Path(snd.custom_path).name
        try:
            rel, _used = deploy_custom_sound(
                self.config, filter_dir, filename, filter_dir / "Sounds")
        except WritebackError as exc:
            QMessageBox.warning(self, texts.ERR_TITLE,
                                texts.SOUND_DEPLOY_FAIL.format(reason=exc))
            return None
        return Sound(id=0, kind="custom", custom_path=rel)

    def _make_style_type_combo(self):
        from PyQt6.QtWidgets import QComboBox
        combo = QComboBox()
        combo.addItem(texts.GLOBAL_FONT_SIZE, "font")
        combo.addItem(texts.GLOBAL_TEXT_COLOR, "text")
        combo.addItem(texts.GLOBAL_BG_COLOR, "bg")
        combo.addItem(texts.GLOBAL_BORDER_COLOR, "border")
        combo.addItem(texts.GLOBAL_SOUND, "sound")
        combo.addItem(texts.GLOBAL_REMOVE_SOUND, "no_sound")
        combo.addItem(texts.GLOBAL_BEAM, "beam")
        combo.addItem(texts.GLOBAL_MAP_ICON, "icon")
        return combo

    def show_themes(self):
        manage_themes(self)

    def show_config_code(self):
        manage_config_code(self)

    def show_about(self):
        dlg = AboutDialog(self)
        dlg.exec()

    # ------------------------------------------------------------------ 退出
    def closeEvent(self, event):
        if self.dirty and self.doc is not None:
            ret = QMessageBox.question(
                self, texts.UNSAVED_TITLE, texts.UNSAVED_PROMPT,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            )
            if ret == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if ret == QMessageBox.StandardButton.Yes:
                if not self.save():
                    event.ignore()
                    return
        clear_session(self.config)
        event.accept()


def run_app() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("EasyFilter")
    window = MainWindow()
    window.show()
    window.try_restore_session()
    return app.exec()
