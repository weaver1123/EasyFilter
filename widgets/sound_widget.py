"""音效控件：内置音效下拉 + 音量滑杆 + 自定义音效 + 试听 + 清除音效 + 撤销音效。

内置音效下拉：仅列出音效库中的「内置音效1-10」，选中即按 CustomAlertSound
写入并可试听真实音频；其它音效库条目（用户自导入）通过「自定义音效…」选用。
自定义音效：音频文件，PoE 语法不支持携带音量，故选中时禁用音量滑杆。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.config import BUILTIN_SOUND_IDS, VOLUME_MAX, VOLUME_MIN
from app.soundlib import SoundEntry, builtin_sound_number
from app.styles import Sound
from ui import texts
from widgets.tone import ensure_tone_file


class SoundWidget(QWidget):
    """音效设置。customRequested / removeRequested / revertRequested / builtinRequested。

    customRequested：点「自定义音效…」（选取/替换音频文件）；
    builtinRequested(Sound | None)：内置下拉/音量变化时发出（None 表示选「无音效」）；
    removeRequested：点「清除音效」（删除音效指令）；
    revertRequested：点「撤销音效」（恢复保存时的原音效）。
    """

    customRequested = pyqtSignal()
    removeRequested = pyqtSignal()
    revertRequested = pyqtSignal()
    builtinRequested = pyqtSignal(object)

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self._config = config
        self._custom: Sound | None = None
        self._builtin: Sound | None = None
        self._loading = False
        self.filter_dir: Path | None = None
        self._media_player = QMediaPlayer(self)
        self._audio_output = QAudioOutput(self)
        self._media_player.setAudioOutput(self._audio_output)
        self._media_player.errorOccurred.connect(self._on_media_error)
        self._media_player.mediaStatusChanged.connect(self._on_media_status)

        self.status_label = QLabel(texts.SOUND_NO_SOUND)
        self.status_label.setWordWrap(True)

        # 内置音效（仅音效库内置音效1-10）+ 音量滑杆 0-300
        self.builtin_combo = QComboBox()
        self.builtin_combo.addItem(texts.SOUND_NO_SOUND)
        for sid in BUILTIN_SOUND_IDS:
            self.builtin_combo.addItem(texts.SOUND_BUILTIN_ITEM.format(id=sid), sid)
        self._library_entries: list[SoundEntry] = []
        if self._config is not None:
            try:
                from app.soundlib import SoundLibrary
                numbered: list[tuple[int, SoundEntry]] = []
                for e in SoundLibrary(self._config).list_entries():
                    n = builtin_sound_number(e.name)
                    if n is not None:
                        numbered.append((n, e))
                numbered.sort()
                self._library_entries = [e for _, e in numbered]
            except Exception:
                self._library_entries = []
        for entry in self._library_entries:
            self.builtin_combo.addItem(entry.name, entry)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(VOLUME_MIN, VOLUME_MAX)
        self.volume_slider.setValue(100)
        self.volume_slider.setEnabled(False)
        self.volume_value = QLabel("100")
        builtin_row = QHBoxLayout()
        builtin_row.addWidget(QLabel(texts.SOUND_BUILTIN))
        builtin_row.addWidget(self.builtin_combo, 1)
        builtin_row.addWidget(QLabel(texts.SOUND_VOLUME))
        builtin_row.addWidget(self.volume_slider, 1)
        builtin_row.addWidget(self.volume_value)

        row = QHBoxLayout()
        self.custom_btn = QPushButton(texts.SOUND_CUSTOM_BTN)
        self.preview_btn = QPushButton(texts.SOUND_PREVIEW_BTN)
        self.remove_btn = QPushButton(texts.EDITOR_REMOVE_SOUND)
        self.revert_btn = QPushButton(texts.SOUND_REVERT_BTN)
        self.custom_btn.clicked.connect(self.customRequested.emit)
        self.preview_btn.clicked.connect(self.preview)
        self.remove_btn.clicked.connect(self.removeRequested.emit)
        self.revert_btn.clicked.connect(self.revertRequested.emit)
        for b in (self.custom_btn, self.preview_btn, self.remove_btn, self.revert_btn):
            row.addWidget(b)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status_label)
        layout.addLayout(builtin_row)
        layout.addLayout(row)

        self.builtin_combo.currentIndexChanged.connect(self._on_combo_changed)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)

    # ---- 状态 -----------------------------------------------------------
    def is_custom(self) -> bool:
        return self._custom is not None

    def set_filter_dir(self, path: Path | None):
        """设置过滤器文件所在目录，供自定义音效试听解析相对路径。"""
        self.filter_dir = path

    def sound(self) -> Sound | None:
        if self._custom is not None:
            return self._custom
        if self._builtin is not None:
            return self._builtin
        return None

    def set_sound(self, snd: Sound | None):
        if snd is None:
            self._set_none()
        elif snd.kind == "custom":
            self.set_custom(snd)
        else:
            self._set_builtin(snd)

    def set_custom(self, snd: Sound | None):
        self._custom = snd
        self._builtin = None
        self._loading = True
        try:
            idx = 0
            if snd is not None:
                name = Path(snd.custom_path).name
                for i, entry in enumerate(self._library_entries, start=1):
                    if entry.filename == name:
                        idx = i
                        break
            self.builtin_combo.setCurrentIndex(idx)
            self.volume_slider.setEnabled(False)
        finally:
            self._loading = False
        if snd is None:
            self.status_label.setText(texts.SOUND_NO_SOUND)
        else:
            self.status_label.setText(
                texts.SOUND_CUSTOM_LABEL.format(name=snd.custom_path))

    def _set_builtin(self, snd: Sound):
        self._custom = None
        self._builtin = snd
        self._loading = True
        try:
            idx = self.builtin_combo.findData(snd.id)
            self.builtin_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.volume_slider.setValue(snd.volume if snd.has_volume and snd.volume else 100)
            self.volume_slider.setEnabled(True)
        finally:
            self._loading = False
        self.status_label.setText(
            texts.SOUND_BUILTIN_LABEL.format(id=snd.id, vol=snd.volume))

    def _set_none(self):
        self._custom = None
        self._builtin = None
        self._loading = True
        try:
            self.builtin_combo.setCurrentIndex(0)
            self.volume_slider.setEnabled(False)
        finally:
            self._loading = False
        self.status_label.setText(texts.SOUND_NO_SOUND)

    # ---- 内置音效联动 ---------------------------------------------------
    def _on_combo_changed(self, idx: int):
        if self._loading:
            return
        data = self.builtin_combo.currentData()
        if isinstance(data, SoundEntry):
            self.volume_slider.setEnabled(False)
            self._emit_library()
        elif data is not None:
            self.volume_slider.setEnabled(True)
            self._emit_builtin()
        else:
            self.volume_slider.setEnabled(False)
            self._builtin = None
            self.status_label.setText(texts.SOUND_NO_SOUND)
            self.builtinRequested.emit(None)

    def _on_volume_changed(self, value: int):
        self.volume_value.setText(str(value))
        if self._loading or not isinstance(self.builtin_combo.currentData(), int):
            return
        self._emit_builtin()

    def _emit_builtin(self):
        sid = self.builtin_combo.currentData()
        if not isinstance(sid, int):
            return
        snd = Sound(id=sid,
                    volume=self.volume_slider.value(),
                    has_volume=True, positional=True)
        self._builtin = snd
        self.status_label.setText(texts.SOUND_BUILTIN_LABEL.format(id=sid, vol=snd.volume))
        self.builtinRequested.emit(snd)

    def _emit_library(self):
        """选中音效库条目：按自定义音效（CustomAlertSound）写入，试听真实音频。"""
        entry = self.builtin_combo.currentData()
        if not isinstance(entry, SoundEntry):
            return
        snd = Sound(id=0, kind="custom",
                    custom_path=f"Sounds/{entry.filename}")
        self._custom = snd
        self._builtin = None
        self.status_label.setText(texts.SOUND_CUSTOM_LABEL.format(name=entry.name))
        self.builtinRequested.emit(snd)

    # ---- 试听 -----------------------------------------------------------
    def preview(self):
        if self._custom is not None:
            fp = self._resolve_custom(self._custom.custom_path)
            if fp is None:
                QMessageBox.information(
                    self, texts.APP_TITLE,
                    texts.SOUND_PREVIEW_MISSING.format(name=self._custom.custom_path))
                return
            self._audio_output.setVolume(1.0)
            self._play_file(fp)
            return
        if self._builtin is not None:
            path = Path(tempfile.gettempdir()) / f"easyfilter_preview_{self._builtin.id}.wav"
            ensure_tone_file(path, self._builtin.id, self._builtin.volume)
            self._audio_output.setVolume(min(1.0, self._builtin.volume / 300.0))
            self._play_file(path)
            return
        QMessageBox.information(self, texts.APP_TITLE, texts.SOUND_PREVIEW_NONE)

    def _resolve_custom(self, rel_path: str) -> Path | None:
        """按优先级解析自定义音效文件：过滤器目录相对路径 → 文件名 → 原始音效文件夹 → 音效库。"""
        name = Path(rel_path).name
        candidates: list[Path] = []
        if self.filter_dir is not None:
            candidates.append(self.filter_dir / rel_path)
            candidates.append(self.filter_dir / name)
        original_dir = self._original_sound_folder()
        if original_dir is not None:
            candidates.append(original_dir / name)
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        from app.soundlib import SoundLibrary

        lib = SoundLibrary(self._config)
        for e in lib.list_entries():
            if e.filename == name:
                fp = lib.file_for(e)
                if fp.is_file():
                    return fp
        return None

    def _original_sound_folder(self) -> Path | None:
        if self._config is None:
            return None
        raw = (self._config.settings or {}).get("custom_sound_folder")
        if not raw:
            return None
        path = Path(raw).expanduser()
        if path.is_dir():
            return path
        return None

    def _play_file(self, fp: Path):
        self._media_player.stop()
        self._media_player.setSource(QUrl.fromLocalFile(str(fp)))
        self._media_player.play()

    def _on_media_status(self, status):
        # 播放结束后释放音源，避免 Windows 下 QMediaPlayer 残留活动流导致卡死。
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._media_player.stop()
            self._media_player.setSource(QUrl())

    def _on_media_error(self, error, error_string):
        if not self.isVisible():
            return
        if error == QMediaPlayer.Error.NoError:
            return
        QMessageBox.warning(
            self, texts.APP_TITLE,
            texts.SOUND_PLAY_FAIL.format(reason=error_string or str(error)))
