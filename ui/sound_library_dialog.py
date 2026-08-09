"""音效库管理/选择对话框：列表、导入、试听、删除、选用。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.soundlib import SoundLibrary, is_builtin_sound_name
from app.styles import Sound
from ui import texts


def _referenced_anywhere(library: SoundLibrary, editor, filename: str) -> bool:
    from app.editor import StyleEditor

    if editor is None:
        return False
    doc = getattr(editor, "doc", None)
    if doc is None:
        return False
    for block in doc.blocks:
        s = StyleEditor(doc).block_sound(block)
        if s and s.kind == "custom" and Path(s.custom_path).name == filename:
            return True
    return False


class SoundLibraryDialog(QDialog):
    """pick_mode=True 时显示「选用」按钮并返回选中音效。"""

    def __init__(self, config, parent=None, pick_mode: bool = False, editor=None):
        super().__init__(parent)
        self.config = config
        self.library = SoundLibrary(config)
        self.pick_mode = pick_mode
        self.editor = editor
        self.selected_entry = None
        self._player = QMediaPlayer(self)
        self._audio_output = QAudioOutput(self)
        self._player.setAudioOutput(self._audio_output)
        self._player.mediaStatusChanged.connect(self._on_media_status)

        self.setWindowTitle(texts.SOUNDLIB_PICK_TITLE if pick_mode else texts.SOUNDLIB_TITLE)
        self.resize(520, 360)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._on_pick())

        row = QHBoxLayout()
        self.import_btn = QPushButton(texts.SOUNDLIB_IMPORT)
        self.preview_btn = QPushButton(texts.SOUNDLIB_PREVIEW)
        self.delete_btn = QPushButton(texts.SOUNDLIB_DELETE)
        self.pick_btn = QPushButton(texts.SOUNDLIB_PICK)
        self.pick_btn.setVisible(pick_mode)
        self.close_btn = QPushButton(texts.SOUNDLIB_CLOSE)
        for b in (self.import_btn, self.preview_btn, self.delete_btn):
            row.addWidget(b)
        if pick_mode:
            row.addWidget(self.pick_btn)
        row.addStretch(1)
        row.addWidget(self.close_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.list_widget)
        layout.addLayout(row)

        self.import_btn.clicked.connect(self._on_import)
        self.preview_btn.clicked.connect(self._on_preview)
        self.delete_btn.clicked.connect(self._on_delete)
        self.pick_btn.clicked.connect(self._on_pick)
        self.close_btn.clicked.connect(self.reject)
        self.pick_btn.setEnabled(False)

        self._reload()

    # ---- 列表 -----------------------------------------------------------
    def _entries(self):
        entries = self.library.list_entries()
        if not self.pick_mode:
            return entries
        return [e for e in entries if not is_builtin_sound_name(e.name)]

    def _reload(self):
        self.list_widget.clear()
        entries = self._entries()
        for e in entries:
            self.list_widget.addItem(
                texts.SOUNDLIB_ENTRY.format(
                    name=e.name,
                    time=_duration_text(e.duration_s),
                    size=_size_text(e.size),
                )
            )
        self.list_widget.setEnabled(bool(entries))
        if not entries:
            self.list_widget.addItem(texts.SOUNDLIB_EMPTY)
        if self.pick_mode:
            self.pick_btn.setEnabled(bool(entries))
            self.list_widget.setCurrentRow(0 if entries else -1)

    def _current_entry(self):
        entries = self._entries()
        row = self.list_widget.currentRow()
        if not entries or row < 0 or row >= len(entries):
            return None
        return entries[row]

    # ---- 动作 -----------------------------------------------------------
    def _on_import(self):
        path, _ = QFileDialog.getOpenFileName(
            self, texts.SOUNDLIB_IMPORT, "", texts.SOUNDLIB_IMPORT_FILTER
        )
        if not path:
            return
        entry, err = self.library.add_from_path(Path(path))
        if err:
            QMessageBox.warning(self, texts.SOUNDLIB_TITLE,
                                texts.SOUNDLIB_IMPORT_FAIL.format(reason=err))
            return
        QMessageBox.information(self, texts.SOUNDLIB_TITLE,
                                texts.SOUNDLIB_IMPORTED.format(name=entry.name))
        self._reload()

    def _on_preview(self):
        entry = self._current_entry()
        if entry is None:
            return
        fp = self.library.file_for(entry)
        if not fp.exists():
            return
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(str(fp)))
        self._player.play()

    def _on_delete(self):
        entry = self._current_entry()
        if entry is None:
            return
        extra = ""
        if _referenced_anywhere(self.library, self.editor, entry.filename):
            extra = "\n\n" + texts.SOUNDLIB_DELETE_REFERENCED
        ret = QMessageBox.question(
            self, texts.SOUNDLIB_TITLE,
            texts.SOUNDLIB_DELETE_CONFIRM.format(name=entry.name) + extra,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        self.library.remove(entry.id)
        self._reload()

    def _on_pick(self):
        entry = self._current_entry()
        if entry is None:
            return
        self.selected_entry = entry
        self.accept()

    def _on_media_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._release_player()

    def _release_player(self):
        # 播放中销毁 QMediaPlayer 在 Windows 上可能死锁 GUI 线程，
        # 因此对话框关闭前必须显式停止并释放音源。
        self._player.stop()
        self._player.setSource(QUrl())

    def done(self, result):
        self._release_player()
        super().done(result)


def _duration_text(seconds: float) -> str:
    if seconds < 1:
        return f"{int(seconds * 1000)} 毫秒"
    return f"{seconds:.1f} 秒"


def _size_text(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def manage_sound_library(config, parent=None, editor=None) -> None:
    dlg = SoundLibraryDialog(config, parent=parent, pick_mode=False, editor=editor)
    dlg.exec()


def pick_custom_sound(config, parent=None, editor=None) -> Optional[Sound]:
    """打开选择对话框，返回自定义音效 Sound；取消返回 None。"""
    dlg = SoundLibraryDialog(config, parent=parent, pick_mode=True, editor=editor)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    entry = dlg.selected_entry
    if entry is None:
        return None
    return Sound(id=0, kind="custom", custom_path=f"Sounds/{entry.filename}")
