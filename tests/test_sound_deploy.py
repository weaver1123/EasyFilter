"""自定义音效落地（复制到原始音效文件夹并计算相对引用路径）单测。"""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.config import Config
from app.sound_deploy import deploy_custom_sound
from app.soundlib import SoundLibrary
from app.writeback import WritebackError


def _make_wav(path: Path, seconds: float = 1.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * int(8000 * seconds))
    return path


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


@pytest.fixture
def entry_imported(config, tmp_path):
    src = _make_wav(tmp_path / "snd" / "alert.wav")
    lib = SoundLibrary(config)
    entry, err = lib.add_from_path(src)
    assert err is None
    return entry


class TestDeployCustomSound:
    def test_copies_to_sounds_folder(self, config, entry_imported, tmp_path):
        filter_dir = tmp_path / "filters"
        filter_dir.mkdir()
        fn = entry_imported.filename
        rel, used = deploy_custom_sound(config, filter_dir, fn, filter_dir / "Sounds")
        assert used == filter_dir / "Sounds"
        assert (used / fn).exists()
        assert rel == f"Sounds/{fn}"

    def test_folder_equals_filter_dir(self, config, entry_imported, tmp_path):
        filter_dir = tmp_path / "filters"
        filter_dir.mkdir()
        fn = entry_imported.filename
        rel, used = deploy_custom_sound(config, filter_dir, fn, filter_dir)
        assert rel == fn
        assert (filter_dir / fn).exists()

    def test_subfolder_relative_path(self, config, entry_imported, tmp_path):
        filter_dir = tmp_path / "filters"
        filter_dir.mkdir()
        fn = entry_imported.filename
        sub = filter_dir / "Assets" / "Audio"
        rel, used = deploy_custom_sound(config, filter_dir, fn, sub)
        assert rel == f"Assets/Audio/{fn}"
        assert (sub / fn).exists()

    def test_outside_folder_falls_back_to_sounds(self, config, entry_imported, tmp_path):
        filter_dir = tmp_path / "filters"
        filter_dir.mkdir()
        fn = entry_imported.filename
        outside = tmp_path / "elsewhere"
        rel, used = deploy_custom_sound(config, filter_dir, fn, outside)
        assert used == filter_dir / "Sounds"
        assert rel == f"Sounds/{fn}"
        assert (filter_dir / "Sounds" / fn).exists()

    def test_missing_in_library_raises(self, config, tmp_path):
        filter_dir = tmp_path / "filters"
        filter_dir.mkdir()
        with pytest.raises(WritebackError):
            deploy_custom_sound(config, filter_dir, "ghost.wav", filter_dir / "Sounds")
