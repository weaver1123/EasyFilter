"""v2 UI 冒烟测试：音效库对话框、解读面板、分享入口、自定义音效流。"""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.config import Config
from app.editor import StyleEditor
from app.mapper import CnMapper
from app.parser import parse_filter_text
from app.soundlib import SoundLibrary
from app.styles import Sound
from ui import texts
from ui.main_window import MainWindow

SAMPLE = """\
Show
    BaseType "Mirror of Kalandra"
    SetTextColor 255 0 0
    SetFontSize 40

Hide
    Class "Map"
    SetBackgroundColor 0 0 0
"""


def _win(tmp_path, qapp):
    cfg = Config(tmp_path / "data")
    win = MainWindow(cfg, CnMapper())
    return win


def _make_wav(tmp_path) -> Path:
    p = tmp_path / "ding.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00" * 22050)
    return p


class TestSoundWidgetCustom:
    def test_custom_flow(self, qapp, tmp_path, monkeypatch):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        entry, _ = lib.add_from_path(_make_wav(tmp_path), name="叮")
        rel = f"Sounds/{entry.filename}"
        editor = StyleEditor(parse_filter_text("Show\n    SetTextColor 1 1 1\n"))
        from widgets.sound_widget import SoundWidget

        sw = SoundWidget(config=cfg)
        sw.set_custom(Sound(id=0, kind="custom", custom_path=rel))
        assert sw.is_custom()
        assert sw.sound().custom_path == rel
        # 清除自定义回到无音效
        sw.set_custom(None)
        assert not sw.is_custom()
        assert sw.sound() is None

    def test_builtin_combo_lists_only_1_to_10(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        lib.add_from_path(_make_wav(tmp_path), name="内置音效1")
        lib.add_from_path(_make_wav(tmp_path), name="内置音效10")
        lib.add_from_path(_make_wav(tmp_path), name="用户导入音效")
        from widgets.sound_widget import SoundWidget

        sw = SoundWidget(config=cfg)
        names = [sw.builtin_combo.itemText(i) for i in range(sw.builtin_combo.count())]
        assert texts.SOUND_NO_SOUND in names
        assert "内置音效1" in names
        assert "内置音效10" in names
        assert "用户导入音效" not in names, "用户导入的音效应走自定义音效选择"
        assert sw.builtin_combo.count() == 3

    def test_builtin_combo_select_library_emits_custom_and_previews(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        entry, _ = lib.add_from_path(_make_wav(tmp_path), name="内置音效1")
        from widgets.sound_widget import SoundWidget

        sw = SoundWidget(config=cfg)
        got = []
        sw.builtinRequested.connect(got.append)
        idx = sw.builtin_combo.findText("内置音效1")
        sw.builtin_combo.setCurrentIndex(idx)
        assert len(got) == 1
        snd = got[0]
        assert snd.kind == "custom", "音效库条目应按自定义音效写入"
        assert snd.custom_path == f"Sounds/{entry.filename}"
        assert sw.is_custom()
        assert not sw.volume_slider.isEnabled(), "自定义音效不支持音量滑杆"
        sw.preview()
        p = sw._media_player.source()
        assert p.isLocalFile(), "应播放音效库中的真实音频文件"
        assert Path(p.toLocalFile()).exists()

    def test_editor_panel_builtin_library_writes_custom_alert(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        entry, _ = lib.add_from_path(_make_wav(tmp_path), name="内置音效1")
        editor = StyleEditor(parse_filter_text("Show\n    SetTextColor 1 1 1\n"))
        from ui.editor_panel import EditorPanel

        panel = EditorPanel(editor, CnMapper(), config=cfg)
        panel.set_selection([0])
        panel._on_builtin_sound(Sound(id=0, kind="custom", custom_path=f"Sounds/{entry.filename}"))
        text = editor.doc.serialize()
        assert f'CustomAlertSound "Sounds/{entry.filename}"' in text

    def test_editor_panel_pick_uses_library(self, qapp, tmp_path, monkeypatch):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        entry, _ = lib.add_from_path(_make_wav(tmp_path), name="叮")
        rel = f"Sounds/{entry.filename}"
        editor = StyleEditor(parse_filter_text("Show\n    SetTextColor 1 1 1\n"))
        from ui.editor_panel import EditorPanel

        panel = EditorPanel(editor, CnMapper(), config=cfg)
        panel.set_selection([0])
        monkeypatch.setattr(
            "ui.sound_library_dialog.pick_custom_sound",
            lambda *a, **k: Sound(id=0, kind="custom", custom_path=rel),
        )
        panel.sound_widget.customRequested.emit()
        text = editor.doc.serialize()
        assert f'CustomAlertSound "{rel}"' in text


class TestSoundLibraryDialog:
    def test_list_and_pick(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        entry, _ = lib.add_from_path(_make_wav(tmp_path), name="叮")
        from ui.sound_library_dialog import SoundLibraryDialog

        dlg = SoundLibraryDialog(cfg, pick_mode=True)
        assert dlg.list_widget.count() == 1
        dlg.list_widget.setCurrentRow(0)
        dlg._on_pick()
        assert dlg.selected_entry.id == entry.id

    def test_pick_dialog_hides_builtin_sounds(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        lib.add_from_path(_make_wav(tmp_path), name="内置音效1")
        lib.add_from_path(_make_wav(tmp_path), name="用户导入音效")
        from ui.sound_library_dialog import SoundLibraryDialog

        dlg = SoundLibraryDialog(cfg, pick_mode=True)
        items = [dlg.list_widget.item(i).text() for i in range(dlg.list_widget.count())]
        assert any("用户导入音效" in t for t in items)
        assert not any("内置音效1" in t for t in items), "自定义音效选择中不应列出内置音效"

    def test_manage_dialog_shows_builtin_sounds(self, qapp, tmp_path):
        cfg = Config(tmp_path / "data")
        lib = SoundLibrary(cfg)
        lib.add_from_path(_make_wav(tmp_path), name="内置音效1")
        lib.add_from_path(_make_wav(tmp_path), name="用户导入音效")
        from ui.sound_library_dialog import SoundLibraryDialog

        dlg = SoundLibraryDialog(cfg, pick_mode=False)
        items = [dlg.list_widget.item(i).text() for i in range(dlg.list_widget.count())]
        assert any("内置音效1" in t for t in items), "音效库管理仍应显示内置音效"
        assert any("用户导入音效" in t for t in items)


class TestShareUI:
    def test_toolbar_entries(self, qapp, tmp_path):
        win = _win(tmp_path, qapp)
        assert texts.TOOLBAR_SOUNDLIB in win._actions
        assert texts.TOOLBAR_SHARE in win._actions

    def test_share_and_config_toolbar_visible(self, qapp, tmp_path):
        win = _win(tmp_path, qapp)
        for label in (texts.TOOLBAR_SHARE, texts.TOOLBAR_CONFIG):
            act = win._actions[label]
            assert act is not None
            assert act.isVisible(), f"{label} 应在工具栏显示"
        assert not hasattr(win, "show_macros"), "宏功能已移除，不应再注册入口"

    def test_export_via_share_dialog_function(self, qapp, tmp_path, monkeypatch):
        win = _win(tmp_path, qapp)
        doc = parse_filter_text(SAMPLE, encoding="utf-8")
        win._set_document(doc, tmp_path / "My.filter")
        out = tmp_path / "s.easyfilter"

        import ui.share_dialog as sd
        from PyQt6.QtWidgets import QDialog, QPushButton

        def fake_exec(dlg):
            for btn in dlg.findChildren(QPushButton):
                if btn.text() == "导出":
                    btn.click()
                    break
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QDialog, "exec", fake_exec)
        monkeypatch.setattr(
            sd.QFileDialog, "getSaveFileName",
            lambda *a, **k: (str(out), ""),
        )
        dialogs = []
        monkeypatch.setattr(
            sd.QMessageBox, "information",
            lambda *a, **k: dialogs.append(a[1]),
        )
        sd.export_share_package(win)
        assert out.exists()
        assert b"easyfilter-share" in out.read_bytes()

    def test_import_via_share_dialog_function(self, qapp, tmp_path, monkeypatch):
        from app.share import encode_package, export_package

        win = _win(tmp_path, qapp)
        doc = parse_filter_text(SAMPLE, encoding="utf-8")
        win._set_document(doc, tmp_path / "My.filter")
        pkg_file = tmp_path / "s.easyfilter"
        pkg_file.write_bytes(encode_package(export_package(doc, win.config, {"name": "方案"})))

        import ui.share_dialog as sd
        from PyQt6.QtWidgets import QMessageBox

        monkeypatch.setattr(
            sd.QFileDialog, "getOpenFileName",
            lambda *a, **k: (str(pkg_file), ""),
        )
        monkeypatch.setattr(
            sd.QMessageBox, "question",
            lambda *a, **k: QMessageBox.StandardButton.Yes,
        )
        info = []
        monkeypatch.setattr(
            sd.QMessageBox, "information",
            lambda *a, **k: info.append(a[2] if len(a) > 2 else a[1]),
        )
        sd.import_share_package(win)
        assert any("已应用" in m for m in info)
