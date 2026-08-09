"""分享包对话框：导出方案表单 / 导入预览与一键应用。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.share import (
    apply_package,
    decode_package,
    encode_package,
    export_package,
    match_blocks,
)
from app.writeback import WritebackError
from ui import texts


def _save_filter() -> str:
    return texts.SHARE_SAVE_FILTER + ";;所有文件 (*.*)"


def export_share_package(window) -> None:
    """从主窗口导出当前方案的 .easyfilter 包。"""
    if window.doc is None or not window.doc.blocks:
        QMessageBox.information(window, texts.SHARE_TITLE, texts.SHARE_NO_DOC)
        return

    dlg = QDialog(window)
    dlg.setWindowTitle(texts.SHARE_TITLE + " · " + texts.SHARE_EXPORT)
    dlg.resize(420, 300)
    name_edit = QLineEdit()
    author_edit = QLineEdit()
    desc_edit = QPlainTextEdit()
    desc_edit.setPlaceholderText("说明这块方案改了什么、适合什么玩法…")
    desc_edit.setMaximumHeight(120)

    form = QFormLayout()
    form.addRow(texts.SHARE_NAME, name_edit)
    form.addRow(texts.SHARE_AUTHOR, author_edit)
    form.addRow(texts.SHARE_DESC, desc_edit)

    ok_btn = QPushButton("导出")
    cancel_btn = QPushButton(texts.APP_EXIT)
    cancel_btn.clicked.connect(dlg.reject)
    btns = QHBoxLayout()
    btns.addStretch(1)
    btns.addWidget(ok_btn)
    btns.addWidget(cancel_btn)

    layout = QVBoxLayout(dlg)
    layout.addLayout(form)
    layout.addLayout(btns)

    def do_export():
        meta = {
            "name": name_edit.text(),
            "author": author_edit.text(),
            "description": desc_edit.toPlainText(),
        }
        start = str(Path(window.current_path).with_suffix(".easyfilter")) if window.current_path else ""
        path, _ = QFileDialog.getSaveFileName(dlg, texts.SHARE_EXPORT, start, _save_filter())
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".easyfilter")
        pkg = export_package(window.doc, window.config, meta)
        try:
            target.write_bytes(encode_package(pkg))
        except OSError as exc:
            QMessageBox.warning(dlg, texts.SHARE_TITLE,
                                texts.SHARE_INVALID_TEMPLATE.format(reason=exc))
            return
        dlg.accept()
        QMessageBox.information(window, texts.SHARE_TITLE,
                                texts.SHARE_EXPORTED_OK.format(path=target))

    ok_btn.clicked.connect(do_export)
    dlg.exec()


def import_share_package(window) -> None:
    """导入 .easyfilter 包：预览匹配结果并一键应用。"""
    if window.doc is None:
        QMessageBox.information(window, texts.SHARE_TITLE, texts.SHARE_NO_DOC)
        return
    path, _ = QFileDialog.getOpenFileName(window, texts.SHARE_IMPORT, "", _save_filter())
    if not path:
        return
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        QMessageBox.warning(window, texts.SHARE_TITLE,
                            texts.SHARE_INVALID_TEMPLATE.format(reason=exc))
        return
    pkg, err = decode_package(raw)
    if err:
        QMessageBox.warning(window, texts.SHARE_TITLE,
                            texts.SHARE_INVALID_TEMPLATE.format(reason=err))
        return

    matched, unmatched = match_blocks(window.doc, pkg)
    total_matched = sum(len(hits) for hits in matched)
    name = pkg.get("meta", {}).get("name", "")
    ret = QMessageBox.question(
        window, texts.SHARE_TITLE,
        texts.SHARE_MATCH_TEMPLATE.format(name=name, matched=total_matched, unmatched=unmatched),
    )
    if ret != QMessageBox.StandardButton.Yes:
        return

    filter_dir = window.current_path.parent if window.current_path else None
    try:
        summary = apply_package(window.editor, pkg, matched,
                                config=window.config, filter_dir=filter_dir)
    except WritebackError as exc:
        QMessageBox.warning(window, texts.SHARE_TITLE,
                            texts.SHARE_INVALID_TEMPLATE.format(reason=exc))
        return
    window._on_document_changed()
    msg = texts.SHARE_APPLIED_TEMPLATE.format(
        applied=summary.applied_styles,
        blocks=summary.matched_blocks,
        unmatched=summary.unmatched_pkg,
    )
    if summary.skipped_styles:
        msg += "\n\n" + texts.SHARE_SKIPPED_TEMPLATE.format(
            n=summary.skipped_styles,
            directives="、".join(summary.skipped_directives),
        )
    QMessageBox.information(window, texts.SHARE_TITLE, msg)
