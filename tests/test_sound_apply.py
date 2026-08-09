"""高层应用（主题/分享包/配置码）自定义音效校验与物化单测。

回归 bug：应用含自定义音效的主题/方案后保存必失败「自定义音效缺失」——
应用前必须先校验/物化，缺失时给出中文原因并在写文档前拦截。
"""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.config import Config
from app.editor import StyleEditor
from app.intent import StyleIntent
from app.mapper import CnMapper
from app.parser import parse_filter_text
from app.sound_deploy import ensure_custom_sound
from app.soundlib import SoundLibrary
from app.styles import Sound
from app.theme import Theme, apply_theme, materialize_theme_sounds
from app.writeback import WritebackError, save_document
from app.share import apply_package, export_package, match_blocks


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def _make_wav(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 8000)
    return path


def _import(config, tmp_path, filename: str):
    src = _make_wav(tmp_path / "sounds" / filename)
    lib = SoundLibrary(config)
    entry, err = lib.add_from_path(src)
    assert err is None
    return lib


def _theme_with_sound(rel: str) -> Theme:
    intent = StyleIntent(sound=Sound(id=0, kind="custom", custom_path=rel))
    return Theme(name="带音效主题", slots={"currency": intent})


class TestEnsureCustomSound:
    def test_existing_in_filter_dir_returned(self, config, tmp_path):
        (tmp_path / "Sounds").mkdir(parents=True, exist_ok=True)
        _make_wav(tmp_path / "Sounds" / "a.wav")
        snd = Sound(id=0, kind="custom", custom_path="Sounds/a.wav")
        out = ensure_custom_sound(config, tmp_path, snd)
        assert out.custom_path == "Sounds/a.wav"

    def test_from_library_copies_to_filter_dir(self, config, tmp_path):
        _import(config, tmp_path, "b.wav")
        snd = Sound(id=0, kind="custom", custom_path="Sounds/b.wav")
        out = ensure_custom_sound(config, tmp_path, snd)
        assert out.custom_path == "Sounds/b.wav"
        assert (tmp_path / "Sounds" / "b.wav").exists()

    def test_missing_raises(self, config, tmp_path):
        snd = Sound(id=0, kind="custom", custom_path="Sounds/missing.wav")
        with pytest.raises(WritebackError) as ei:
            ensure_custom_sound(config, tmp_path, snd)
        assert "缺失" in str(ei.value)

    def test_builtin_passthrough(self, config, tmp_path):
        snd = Sound(id=5, volume=100)
        assert ensure_custom_sound(config, tmp_path, snd) is snd


class TestThemeApplySound:
    def test_apply_materializes_and_save_ok(self, config, tmp_path):
        _import(config, tmp_path, "ding.wav")
        doc = parse_filter_text('Show\n    BaseType "Mirror of Kalandra"\n', encoding="utf-8")
        editor = StyleEditor(doc)
        theme = _theme_with_sound("Sounds/ding.wav")
        result = apply_theme(editor, theme, CnMapper(), config=config, filter_dir=tmp_path)
        assert result.applied_lines >= 1
        assert 'CustomAlertSound "Sounds/ding.wav"' in doc.serialize()
        assert (tmp_path / "Sounds" / "ding.wav").exists()
        target = tmp_path / "f.filter"
        save_document(doc, target, config)
        assert "CustomAlertSound" in target.read_text(encoding="utf-8")

    def test_apply_missing_sound_blocks_without_edits(self, config, tmp_path):
        doc = parse_filter_text('Show\n    BaseType "Mirror of Kalandra"\n', encoding="utf-8")
        editor = StyleEditor(doc)
        theme = _theme_with_sound("Sounds/missing.wav")
        with pytest.raises(WritebackError):
            apply_theme(editor, theme, CnMapper(), config=config, filter_dir=tmp_path)
        assert editor.recent_command() is None, "失败时不应残留半成品编辑"
        assert "CustomAlertSound" not in doc.serialize()

    def test_apply_without_config_keeps_old_behavior(self, config, tmp_path):
        doc = parse_filter_text('Show\n    BaseType "Mirror of Kalandra"\n', encoding="utf-8")
        editor = StyleEditor(doc)
        theme = _theme_with_sound("Sounds/ding.wav")
        result = apply_theme(editor, theme, CnMapper())
        assert result.applied_lines >= 1
        assert 'CustomAlertSound "Sounds/ding.wav"' in doc.serialize()

    def test_materialize_theme_sounds_does_not_mutate(self, config, tmp_path):
        _import(config, tmp_path, "c.wav")
        theme = _theme_with_sound("Sounds/c.wav")
        out = materialize_theme_sounds(theme, config, tmp_path)
        assert out is not theme
        assert theme.slots["currency"].sound.custom_path == "Sounds/c.wav"
        assert out.slots["currency"].sound.custom_path == "Sounds/c.wav"
        assert (tmp_path / "Sounds" / "c.wav").exists()


class TestShareApplySound:
    def test_apply_materializes_and_save_ok(self, config, tmp_path):
        _import(config, tmp_path, "share.wav")
        src = parse_filter_text(
            'Show\n    Class "Currency"\n    CustomAlertSound Sounds/share.wav\n',
            encoding="utf-8",
        )
        pkg = export_package(src, config, {"name": "方案"})
        target = parse_filter_text('Show\n    Class "Currency"\n')
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        summary = apply_package(editor, pkg, matched, config=config, filter_dir=tmp_path)
        assert summary.matched_blocks == 1
        assert 'CustomAlertSound "Sounds/share.wav"' in target.serialize()
        assert (tmp_path / "Sounds" / "share.wav").exists()
        save_document(target, tmp_path / "f.filter", config)

    def test_apply_missing_sound_blocks_before_edit(self, config, tmp_path):
        src = parse_filter_text(
            'Show\n    Class "Currency"\n    CustomAlertSound Sounds/ghost.wav\n',
            encoding="utf-8",
        )
        pkg = export_package(src, config, {"name": "方案"})
        target = parse_filter_text('Show\n    Class "Currency"\n')
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        with pytest.raises(WritebackError):
            apply_package(editor, pkg, matched, config=config, filter_dir=tmp_path)
        assert editor.recent_command() is None
        assert "CustomAlertSound" not in target.serialize()

    def test_apply_without_config_keeps_old_behavior(self, config, tmp_path):
        src = parse_filter_text(
            'Show\n    Class "Currency"\n    CustomAlertSound Sounds/share.wav\n',
            encoding="utf-8",
        )
        pkg = export_package(src, config, {"name": "方案"})
        target = parse_filter_text('Show\n    Class "Currency"\n')
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        apply_package(editor, pkg, matched)
        assert 'CustomAlertSound "Sounds/share.wav"' in target.serialize()
