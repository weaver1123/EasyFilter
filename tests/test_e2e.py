"""端到端测试：完整流程（扫描/导入→编辑→保存→还原）、真实样本往返保真、崩溃保护演练。"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from app.backup import BackupStore
from app.checker import inspect
from app.config import Config
from app.editor import StyleEditor
from app.encoding import encode_filter
from app.importer import ImportError, import_filter_file, scan_filters
from app.parser import parse_filter_file, parse_filter_text
from app.session import clear_session, load_session, save_session
from app.styles import Sound
from app.writeback import WritebackError, save_document

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"

ORIGINAL = (
    "# 头注释\n"
    "Show\n"
    "    BaseType \"Mirror of Kalandra\"\n"
    "    SetTextColor 255 0 0\n"
    "    SetFontSize 40\n"
    "    PlayAlertSoundPositional 5 300\n"
    "Hide\n"
    "    Class \"Map\"\n"
    "    SetBackgroundColor 0 0 0\n"
)


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def _make_game_filter(tmp_path: Path, name="myfilter.filter", content=ORIGINAL) -> Path:
    game = tmp_path / "docs" / "My Games" / "Path of Exile"
    game.mkdir(parents=True)
    target = game / name
    target.write_bytes(content.encode("utf-8"))
    return target


# ---------------------------------------------------------------- 10.1 完整流程
class TestFullFlow:
    def test_scan_import_edit_save_restore(self, config, tmp_path):
        src = _make_game_filter(tmp_path)

        # 1) 扫描
        infos = scan_filters(tmp_path / "docs")
        assert len(infos) == 1
        assert infos[0].name == "myfilter.filter"
        assert infos[0].version == "PoE1"

        # 2) 导入（自动首次备份）
        doc = import_filter_file(src, config)
        assert doc.source_path == str(src)
        assert len(list(config.backups_dir.glob("*.filter"))) == 1

        # 3) 全局换色 + 换音效
        ed = StyleEditor(doc)
        n_color = ed.set_global("SetTextColor", (255, 215, 0, 255))
        n_sound = ed.set_global_sound(Sound(id=9, volume=200))
        assert n_color == 1 and n_sound == 1
        assert inspect(doc).ok

        # 4) 保存（备份 + 原子写回）
        save_document(doc, src, config)
        text = src.read_text(encoding="utf-8")
        assert "SetTextColor 255 215 0" in text
        assert "PlayAlertSoundPositional 9 200" in text

        # 5) 版本还原到导入前
        store = BackupStore(config)
        records = store.list_backups()
        notes = {r.note for r in records}
        assert "导入前原样" in notes
        original = next(r for r in records if r.note == "导入前原样")
        store.restore_safe(original, src)
        assert src.read_bytes() == ORIGINAL.encode("utf-8")
        # 安全还原自动多生成一条"还原前"备份
        assert len(store.list_backups()) == len(records) + 1

    def test_second_import_no_duplicate_backup(self, config, tmp_path):
        src = _make_game_filter(tmp_path)
        import_filter_file(src, config)
        import_filter_file(src, config)
        assert len(list(config.backups_dir.glob("*.filter"))) == 1

    def test_missing_file_import_error(self, config, tmp_path):
        with pytest.raises(ImportError):
            import_filter_file(tmp_path / "nope.filter", config)


# ---------------------------------------------------------------- 10.2 真实样本
class TestRealSamples:
    SAMPLE_FILES = sorted(SAMPLES_DIR.glob("*.filter"))

    @pytest.mark.parametrize("sample", SAMPLE_FILES, ids=lambda p: p.name)
    def test_byte_roundtrip_unchanged(self, sample):
        raw = sample.read_bytes()
        doc = parse_filter_file(sample)
        assert encode_filter(doc.serialize(), doc.encoding) == raw

    @pytest.mark.parametrize("sample", SAMPLE_FILES, ids=lambda p: p.name)
    def test_edit_then_save_parseable(self, sample, config, tmp_path):
        doc = parse_filter_file(sample)
        ed = StyleEditor(doc)
        ed.set_global("SetFontSize", 44)
        out = tmp_path / "edited.filter"
        save_document(doc, out, config)
        re_doc = parse_filter_file(out)
        assert len(re_doc.blocks) == len(doc.blocks)
        assert inspect(re_doc).ok

    @pytest.mark.parametrize("sample", SAMPLE_FILES, ids=lambda p: p.name)
    def test_encoding_preserved(self, sample):
        doc = parse_filter_file(sample)
        raw = sample.read_bytes()
        expected_enc = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else (
            "gbk" if sample.name.startswith("sample_gbk") else "utf-8")
        assert doc.encoding == expected_enc

    def test_poe2_detection_by_content(self):
        doc = parse_filter_file(SAMPLES_DIR / "sample_poe2_crlf.filter")
        from app.importer import detect_version
        assert detect_version(doc) == "PoE2"

    def test_chinese_content_survives(self):
        doc = parse_filter_file(SAMPLES_DIR / "sample_gbk_crlf.filter")
        assert "中文注释" in doc.serialize()
        assert inspect(doc).ok


# ---------------------------------------------------------------- 10.3 崩溃保护
class TestCrashProtection:
    def test_write_failure_readonly_target(self, config, tmp_path):
        src = tmp_path / "ro.filter"
        src.write_bytes(b"original bytes")
        os.chmod(src, stat.S_IREAD)
        doc = parse_filter_text(ORIGINAL, encoding="utf-8")
        try:
            with pytest.raises(WritebackError):
                save_document(doc, src, config)
        finally:
            os.chmod(src, stat.S_IWRITE)
        assert src.read_bytes() == b"original bytes"

    def test_write_failure_dir_as_target(self, config, tmp_path):
        doc = parse_filter_text(ORIGINAL, encoding="utf-8")
        (tmp_path / "adir").mkdir()
        with pytest.raises(WritebackError):
            save_document(doc, tmp_path / "adir", config)

    def test_crash_recovery_via_session(self, config, tmp_path):
        # 模拟：编辑后进程崩溃（只写了 session，没保存文件）
        src = _make_game_filter(tmp_path)
        doc = import_filter_file(src, config)
        StyleEditor(doc).set_global("SetFontSize", 22)
        save_session(config, str(src), dirty=True, text=doc.serialize(),
                     encoding=doc.encoding)
        # 磁盘上是旧内容
        assert "SetFontSize 22" not in src.read_text(encoding="utf-8")

        # 重启后：加载会话，恢复编辑现场
        session = load_session(config)
        assert session is not None and session.dirty
        restored = parse_filter_text(session.text, encoding=session.encoding)
        assert "SetFontSize 22" in restored.serialize()
        clear_session(config)
        assert load_session(config) is None
