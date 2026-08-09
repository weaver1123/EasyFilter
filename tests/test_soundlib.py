"""音效库与自定义音效单测：校验、CRUD、编辑器写回、保存物化。"""

from __future__ import annotations

import struct
import wave
from pathlib import Path

import pytest

from app.config import Config
from app.editor import StyleEditor
from app.parser import parse_filter_text
from app.soundlib import (
    SoundLibrary,
    inspect_audio,
    inspect_mp3,
    inspect_wav,
)
from app.writeback import WritebackError, save_document


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def make_wav(path: Path, seconds: float = 0.5, rate: int = 44100) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return path


def make_mp3(path: Path, frames: int = 20) -> Path:
    header = (0x7FF << 21) | (3 << 19) | (1 << 17) | (1 << 16) | (9 << 12)
    framelen = 144 * 128 * 1000 // 44100
    body = struct.pack(">I", header) + b"\x00" * (framelen - 4)
    path.write_bytes(body * frames)
    return path


class TestBuiltinNames:
    def test_builtin_sound_number(self):
        from app.soundlib import builtin_sound_number, is_builtin_sound_name

        assert builtin_sound_number("内置音效1") == 1
        assert builtin_sound_number("内置音效10") == 10
        assert builtin_sound_number("内置音效0") is None
        assert builtin_sound_number("内置音效11") is None
        assert builtin_sound_number("用户导入音效") is None
        assert is_builtin_sound_name("内置音效5") is True
        assert is_builtin_sound_name("叮") is False


class TestInspect:
    def test_wav_ok(self, tmp_path):
        p = make_wav(tmp_path / "a.wav", seconds=1.0)
        dur, err = inspect_wav(p)
        assert err is None and dur == pytest.approx(1.0, abs=0.02)

    def test_wav_broken(self, tmp_path):
        p = tmp_path / "bad.wav"
        p.write_bytes(b"NOTWAVE")
        dur, err = inspect_wav(p)
        assert dur is None and "WAV" in err

    def test_mp3_ok(self, tmp_path):
        p = make_mp3(tmp_path / "a.mp3", frames=20)
        dur, err = inspect_mp3(p)
        assert err is None and dur == pytest.approx(20 * 1152 / 44100, rel=0.1)

    def test_mp3_broken(self, tmp_path):
        p = tmp_path / "bad.mp3"
        p.write_bytes(b"ID3" + b"\x00" * 20 + b"AAAA")
        dur, err = inspect_mp3(p)
        assert dur is None and err

    def test_unsupported_ext(self, tmp_path):
        p = tmp_path / "a.ogg"
        p.write_bytes(b"OggS")
        dur, err = inspect_audio(p)
        assert dur is None and "仅支持" in err

    def test_missing_file(self, tmp_path):
        dur, err = inspect_audio(tmp_path / "none.wav")
        assert dur is None and err


class TestSoundLibrary:
    def test_add_and_list(self, config, tmp_path):
        wav = make_wav(tmp_path / "ding.wav")
        lib = SoundLibrary(config)
        entry, err = lib.add_from_path(wav, name="叮")
        assert err is None
        assert entry.name == "叮"
        assert lib.get(entry.id).filename == entry.filename
        assert lib.file_for(entry).exists()

    def test_add_over_limit(self, config, tmp_path):
        config.settings.set("sound_duration_max_s", 0.1)
        wav = make_wav(tmp_path / "long.wav", seconds=1.0)
        lib = SoundLibrary(config)
        entry, err = lib.add_from_path(wav)
        assert entry is None and "上限" in err

    def test_add_size_limit(self, config, tmp_path):
        config.settings.set("sound_size_max_mb", 0.0001)
        wav = make_wav(tmp_path / "big.wav", seconds=1.0)
        lib = SoundLibrary(config)
        entry, err = lib.add_from_path(wav)
        assert entry is None and "大小" in err

    def test_add_broken_rejected(self, config, tmp_path):
        bad = tmp_path / "bad.wav"
        bad.write_bytes(b"NOPE")
        lib = SoundLibrary(config)
        entry, err = lib.add_from_path(bad)
        assert entry is None and err

    def test_remove(self, config, tmp_path):
        wav = make_wav(tmp_path / "a.wav")
        lib = SoundLibrary(config)
        e, _ = lib.add_from_path(wav)
        assert lib.remove(e.id)
        assert lib.get(e.id) is None
        assert lib.remove(e.id) is False

    def test_persistence(self, config, tmp_path):
        wav = make_wav(tmp_path / "a.wav")
        lib = SoundLibrary(config)
        e, _ = lib.add_from_path(wav, name="持久")
        lib2 = SoundLibrary(config)
        assert lib2.get(e.id) is not None
        assert lib2.get(e.id).name == "持久"

    def test_import_keeps_ext(self, config, tmp_path):
        mp3 = make_mp3(tmp_path / "a.mp3")
        lib = SoundLibrary(config)
        e, err = lib.add_from_path(mp3)
        assert err is None and e.filename.endswith(".mp3")


class TestBundledSeeding:
    def _fake_resources(self, tmp_path, monkeypatch, files):
        import app.soundlib as sl

        sounds = tmp_path / "sounds"
        sounds.mkdir(exist_ok=True)
        for f in files:
            make_mp3(sounds / f)
        monkeypatch.setattr(sl, "resources_dir", lambda: tmp_path)
        return sl

    def test_seed_imports_missing(self, config, tmp_path, monkeypatch):
        sl = self._fake_resources(
            tmp_path, monkeypatch,
            ["snd_293323cb361e.mp3", "snd_e20a05aab174.mp3"],
        )
        assert sl.seed_builtin_sounds(config) == 2
        names = {e.name for e in SoundLibrary(config).list_entries()}
        assert names == {"内置音效1", "内置音效2"}

    def test_seed_idempotent(self, config, tmp_path, monkeypatch):
        sl = self._fake_resources(tmp_path, monkeypatch, ["snd_293323cb361e.mp3"])
        assert sl.seed_builtin_sounds(config) == 1
        assert sl.seed_builtin_sounds(config) == 0

    def test_seed_respects_disabled_setting(self, config, tmp_path, monkeypatch):
        config.settings.set("builtin_sound_enabled", False)
        sl = self._fake_resources(tmp_path, monkeypatch, ["snd_293323cb361e.mp3"])
        assert sl.seed_builtin_sounds(config) == 0

    def test_seed_skips_existing(self, config, tmp_path, monkeypatch):
        sl = self._fake_resources(tmp_path, monkeypatch, ["snd_293323cb361e.mp3"])
        assert sl.seed_builtin_sounds(config) == 1
        assert sl.seed_builtin_sounds(config) == 0

    def test_load_dedupes_builtin(self, config, tmp_path):
        import json

        libdir = config.sounds_dir
        libdir.mkdir(parents=True)
        idx = libdir / "library.json"
        base = {"filename": "snd_x.mp3", "duration_s": 1.0, "size": 100, "source": ""}
        idx.write_text(
            json.dumps([
                dict(base, id="a", name="内置音效5"),
                dict(base, id="b", name="内置音效5"),
                dict(base, id="c", name="用户音效"),
            ], ensure_ascii=False),
            encoding="utf-8",
        )
        lib = SoundLibrary(config)
        assert [(e.id, e.name) for e in lib.list_entries()] == [
            ("a", "内置音效5"), ("c", "用户音效")]
        raw = json.loads(idx.read_text(encoding="utf-8"))
        assert [e["id"] for e in raw] == ["a", "c"]


class TestCustomSoundEditor:
    def test_block_sound_parses_custom(self):
        doc = parse_filter_text("Show\n    CustomAlertSound Sounds/x.wav\n")
        ed = StyleEditor(doc)
        s = ed.block_sound(doc.blocks[0])
        assert s is not None and s.kind == "custom"
        assert s.custom_path == "Sounds/x.wav"

    def test_set_blocks_custom_sound(self):
        doc = parse_filter_text("Show\n    SetTextColor 1 1 1\n")
        ed = StyleEditor(doc)
        ed.set_blocks_custom_sound([0], "Sounds/y.wav")
        text = doc.serialize()
        assert 'CustomAlertSound "Sounds/y.wav"' in text
        ed.undo()
        assert "CustomAlertSound" not in doc.serialize()

    def test_set_blocks_custom_replaces_builtin(self):
        doc = parse_filter_text("Show\n    PlayAlertSoundPositional 5 100\n")
        ed = StyleEditor(doc)
        ed.set_blocks_custom_sound([0], "Sounds/z.wav")
        text = doc.serialize()
        assert 'CustomAlertSound "Sounds/z.wav"' in text
        assert "PlayAlertSoundPositional" not in text

    def test_set_global_custom_sound(self):
        doc = parse_filter_text(
            "Show\n    PlayAlertSound 5\nHide\n    PlayAlertSoundPositional 9 100\n"
        )
        ed = StyleEditor(doc)
        n = ed.set_global_custom_sound("Sounds/g.wav")
        assert n == 2
        assert doc.serialize().count('CustomAlertSound "Sounds/g.wav"') == 2


class TestWritebackMaterialize:
    def test_save_copies_sound(self, config, tmp_path):
        src = make_wav(tmp_path / "ding.wav")
        lib = SoundLibrary(config)
        entry, _ = lib.add_from_path(src, name="叮")
        rel = f"Sounds/{entry.filename}"
        doc = parse_filter_text(f"Show\n    CustomAlertSound {rel}\n")
        target = tmp_path / "f.filter"
        save_document(doc, target, config)
        assert (tmp_path / rel).exists()
        assert (tmp_path / rel).read_bytes() == src.read_bytes()

    def test_save_existing_sound_skips(self, config, tmp_path):
        rel = "Sounds/exists.wav"
        (tmp_path / "Sounds").mkdir()
        (tmp_path / rel).write_bytes(b"already")
        doc = parse_filter_text(f"Show\n    CustomAlertSound {rel}\n")
        target = tmp_path / "f.filter"
        save_document(doc, target, config)
        assert (tmp_path / rel).read_bytes() == b"already"

    def test_save_missing_sound_blocks(self, config, tmp_path):
        doc = parse_filter_text("Show\n    CustomAlertSound Sounds/gone.wav\n")
        target = tmp_path / "f.filter"
        with pytest.raises(WritebackError, match="缺失"):
            save_document(doc, target, config)
        assert not target.exists()

    def test_save_unsafe_path_blocks(self, config, tmp_path):
        doc = parse_filter_text("Show\n    CustomAlertSound ../../evil.wav\n")
        target = tmp_path / "f.filter"
        with pytest.raises(WritebackError, match="不合法"):
            save_document(doc, target, config)

    def test_save_plain_filter_unaffected(self, config, tmp_path):
        doc = parse_filter_text("Show\n    SetTextColor 1 2 3\n")
        target = tmp_path / "f.filter"
        save_document(doc, target, config)
        assert target.read_text(encoding="utf-8") == "Show\n    SetTextColor 1 2 3\n"
