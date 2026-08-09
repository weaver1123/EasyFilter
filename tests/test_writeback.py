"""写回安全与导入体检单测：原子写回、自检拦截、自动修复、写回失败处理。"""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.backup import BackupStore
from app.checker import collect_fixes, has_fixable_issues, inspect
from app.config import Config
from app.editor import StyleEditor
from app.parser import parse_filter_text
from app.soundlib import SoundLibrary
from app.styles import Sound
from app.writeback import WritebackError, atomic_write, build_partial_document, save_document


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def make_doc(text="Show\n    SetTextColor 255 255 255\n    SetFontSize 40\n"):
    return parse_filter_text(text, encoding="utf-8")


def _make_wav(path: Path, seconds: float = 1.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * int(8000 * seconds))
    return path


class TestAtomicWrite:
    def test_writes_content(self, tmp_path):
        target = tmp_path / "out.filter"
        atomic_write(target, b"hello")
        assert target.read_bytes() == b"hello"

    def test_overwrite(self, tmp_path):
        target = tmp_path / "out.filter"
        atomic_write(target, b"v1")
        atomic_write(target, b"v2")
        assert target.read_bytes() == b"v2"

    def test_no_temp_left_behind(self, tmp_path):
        target = tmp_path / "out.filter"
        atomic_write(target, b"x")
        temps = list(tmp_path.glob(".easyfilter_*"))
        assert temps == []


class TestSave:
    def test_save_creates_backup_first(self, config, tmp_path):
        doc = make_doc()
        target = tmp_path / "f.filter"
        target.write_bytes(b"Show\n    SetTextColor 1 1 1\n")
        save_document(doc, target, config)
        backups = list(config.backups_dir.glob("*.filter"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == b"Show\n    SetTextColor 1 1 1\n"
        # 目标已更新
        assert "SetTextColor 255 255 255" in target.read_text(encoding="utf-8")

    def test_save_updates_source_path(self, config, tmp_path):
        doc = make_doc()
        target = tmp_path / "f.filter"
        save_document(doc, target, config)
        assert doc.source_path == str(target)

    def test_self_check_blocks_write_on_structural_break(self, config, tmp_path):
        # 人为破坏文档内部结构（行号错乱）——用插入非法行头模拟
        doc = make_doc("Show\n    SetTextColor 255 255 255\n")
        # 直接注入一个 Show 头行会改变块数，自检应拦截
        from app.parser import FilterLine
        doc.lines.insert(1, FilterLine(text="Show\n", lineno=1, kind="header", directive="Show"))
        target = tmp_path / "f.filter"
        with pytest.raises(WritebackError):
            save_document(doc, target, config)
        # 原文件未被创建/覆盖
        assert not target.exists() or target.read_bytes() == b""

    def test_save_as(self, config, tmp_path):
        doc = make_doc()
        t1 = tmp_path / "a.filter"
        t2 = tmp_path / "b.filter"
        save_document(doc, t1, config)
        save_document_as = save_document  # save_document_as 复用同一实现
        save_document_as(doc, t2, config)
        assert t1.exists() and t2.exists()

    def test_write_failure_file_in_use(self, config, tmp_path, monkeypatch):
        doc = make_doc()
        target = tmp_path / "f.filter"
        target.write_bytes(b"original")
        import app.writeback as wb

        def boom(target, data):
            raise PermissionError(13, "Access denied", str(target))

        monkeypatch.setattr(wb, "atomic_write", boom)
        with pytest.raises(WritebackError) as ei:
            save_document(doc, target, config)
        assert "保存失败" in str(ei.value)
        # 原文件未被破坏
        assert target.read_bytes() == b"original"


class TestBomFidelity:
    """BOM 保真：原文件带 BOM 则往返逐字节一致；PoE2 目录保存强制补 BOM。"""

    def test_bom_roundtrip_byte_identical(self, config, tmp_path):
        raw = b"\xef\xbb\xbfShow\n    SetTextColor 255 255 255\n"
        target = tmp_path / "f.filter"
        target.write_bytes(raw)
        from app.encoding import read_filter_file

        text, enc, _ = read_filter_file(target)
        assert enc == "utf-8-sig"
        doc = parse_filter_text(text, encoding=enc)
        save_document(doc, target, config)
        assert target.read_bytes() == raw

    def test_poe2_save_forces_bom(self, config, tmp_path):
        # PoE2 目录下保存：即使源文档无 BOM，写回也必须带 BOM（游戏加载要求）
        poe2_dir = tmp_path / "My Games" / "Path of Exile 2"
        poe2_dir.mkdir(parents=True)
        target = poe2_dir / "f.filter"
        doc = make_doc("Show\n    SetFontSize 40\n")
        assert doc.encoding == "utf-8"
        save_document(doc, target, config)
        assert target.read_bytes().startswith(b"\xef\xbb\xbf")
        assert doc.encoding == "utf-8-sig"

    def test_poe1_save_keeps_no_bom(self, config, tmp_path):
        poe1_dir = tmp_path / "My Games" / "Path of Exile"
        poe1_dir.mkdir(parents=True)
        target = poe1_dir / "f.filter"
        doc = make_doc("Show\n    SetFontSize 40\n")
        save_document(doc, target, config)
        assert not target.read_bytes().startswith(b"\xef\xbb\xbf")
        assert doc.encoding == "utf-8"

    def test_poe2_bom_preserved_on_resave(self, config, tmp_path):
        poe2_dir = tmp_path / "My Games" / "Path of Exile 2"
        poe2_dir.mkdir(parents=True)
        target = poe2_dir / "f.filter"
        raw = b"\xef\xbb\xbfShow\n    SetFontSize 40\n"
        target.write_bytes(raw)
        from app.encoding import read_filter_file

        text, enc, _ = read_filter_file(target)
        doc = parse_filter_text(text, encoding=enc)
        save_document(doc, target, config)
        assert target.read_bytes() == raw


class TestBuildPartialDocument:
    def _docs(self):
        text = (
            "Show\n"
            "    SetTextColor 255 0 0\n"
            "Hide\n"
            "    SetTextColor 0 0 255\n"
        )
        base = parse_filter_text(text, encoding="utf-8")
        live = parse_filter_text(text, encoding="utf-8")
        ed = StyleEditor(live)
        ed.set_blocks([0], "SetFontSize", 20)
        ed.set_blocks([1], "SetFontSize", 30)
        return base, live

    def test_selected_block_updated_others_kept(self):
        base, live = self._docs()
        partial = build_partial_document(base, live, {0})
        out = partial.serialize()
        assert "SetFontSize 20" in out          # 块0 写入当前编辑
        assert "SetFontSize 30" not in out      # 块1 未写入
        assert out == (
            "Show\n"
            "    SetTextColor 255 0 0\n"
            "    SetFontSize 20\n"
            "Hide\n"
            "    SetTextColor 0 0 255\n"
        )

    def test_none_selected_keeps_base(self):
        base, live = self._docs()
        partial = build_partial_document(base, live, set())
        assert partial.serialize() == base.serialize()
        assert "SetFontSize" not in partial.serialize()

    def test_inserted_style_line_kept_for_selected(self):
        base = parse_filter_text("Show\n    SetTextColor 1 1 1\n")
        live = parse_filter_text("Show\n    SetTextColor 1 1 1\n")
        StyleEditor(live).set_blocks_sound([0], __import__("app.styles", fromlist=["Sound"]).Sound(id=5, volume=100))
        partial = build_partial_document(base, live, {0})
        assert "PlayAlertSoundPositional 5 100" in partial.serialize()
        assert partial.serialize().startswith("Show\n")

    def test_structure_mismatch_rejected(self):
        base = parse_filter_text("Show\n    SetTextColor 1 1 1\n")
        live = parse_filter_text("Show\n    SetTextColor 1 1 1\nShow\n    SetFontSize 5\n")
        with pytest.raises(WritebackError):
            build_partial_document(base, live, {0})

    def test_roundtrip_reparse_ok(self):
        base, live = self._docs()
        partial = build_partial_document(base, live, {1})
        assert len(partial.blocks) == len(base.blocks)


class TestSoundBaseline:
    """基线感知的音效物化：未改动音效区不校验、不复制；改动过的才物化。"""

    @staticmethod
    def _custom_doc(path: str):
        return parse_filter_text(
            f"Show\n    SetTextColor 255 255 255\n    CustomAlertSound {path}\n",
            encoding="utf-8",
        )

    @staticmethod
    def _import(config, tmp_path, filename: str):
        src = _make_wav(tmp_path / "sounds" / filename)
        lib = SoundLibrary(config)
        entry, err = lib.add_from_path(src)
        assert err is None
        return lib

    def test_unchanged_sound_missing_file_does_not_block_save(self, config, tmp_path):
        # 音效区未改动：即使自定义音效文件缺失且库中也没有，也不拦截保存
        doc = self._custom_doc("Sounds/missing.wav")
        baseline = parse_filter_text(doc.serialize(), encoding="utf-8")
        target = tmp_path / "f.filter"
        save_document(doc, target, config, baseline=baseline)
        assert target.exists()
        assert "CustomAlertSound Sounds/missing.wav" in target.read_text(encoding="utf-8")

    def test_changed_sound_is_materialized(self, config, tmp_path):
        self._import(config, tmp_path, "new.wav")
        base = self._custom_doc("Sounds/old.wav")
        live = self._custom_doc("Sounds/new.wav")
        target = tmp_path / "f.filter"
        save_document(live, target, config, baseline=base)
        assert (tmp_path / "Sounds" / "new.wav").exists()

    def test_materialize_without_baseline_still_blocks(self, config, tmp_path):
        # 不传 baseline 保持旧行为：缺失且库中无此文件仍拦截
        doc = self._custom_doc("Sounds/missing.wav")
        target = tmp_path / "f.filter"
        with pytest.raises(WritebackError):
            save_document(doc, target, config)

    def test_only_changed_blocks_are_checked(self, config, tmp_path):
        self._import(config, tmp_path, "new.wav")
        base = parse_filter_text(
            "Show\n    CustomAlertSound Sounds/old.wav\n"
            "Hide\n    CustomAlertSound Sounds/new.wav\n"
        )
        live = parse_filter_text(base.serialize(), encoding="utf-8")
        ed = StyleEditor(live)
        ed.set_blocks_sound([0], Sound(id=0, kind="custom", custom_path="Sounds/new.wav"))
        target = tmp_path / "f.filter"
        save_document(live, target, config, baseline=base)
        assert (tmp_path / "Sounds" / "new.wav").exists()
        assert not (tmp_path / "Sounds" / "old.wav").exists()


class TestHealthCheck:
    def test_ok_filter(self):
        doc = make_doc()
        result = inspect(doc)
        assert result.ok is True
        assert result.summary() == "✅ 此过滤器可正常使用"

    def test_glued_directive_detected(self):
        doc = parse_filter_text("Show\n    SetTextColor255 0 0\n")
        result = inspect(doc)
        assert result.ok is False
        assert "缺少空格" in result.issues[0].message
        assert result.issues[0].fixable is True

    def test_invalid_style_args(self):
        doc = parse_filter_text("Show\n    SetFontSize abc\n")
        result = inspect(doc)
        assert result.ok is False
        assert "参数不合法" in result.issues[0].message

    def test_auto_fix_undoable(self):
        text = "Show\n    SetTextColor255 0 0\n    SetFontSize40\n"
        doc = parse_filter_text(text)
        assert has_fixable_issues(doc)
        ed = StyleEditor(doc)
        changes = collect_fixes(doc)
        n = ed.apply_raw_changes(changes, "体检自动修复")
        assert n == 2
        fixed = doc.serialize()
        assert "SetTextColor 255 0 0" in fixed
        assert "SetFontSize 40" in fixed
        # 修复后重新体检通过
        assert inspect(doc).ok is True
        # 可撤销
        ed.undo()
        assert doc.serialize() == text
        # 可重做
        ed.redo()
        assert inspect(doc).ok is True

    def test_fix_preserves_bytes_fidelity_elsewhere(self):
        text = "# 头注释\nShow\n    SetTextColor255 0 0 # 红\n"
        doc = parse_filter_text(text)
        ed = StyleEditor(doc)
        ed.apply_raw_changes(collect_fixes(doc), "自动修复")
        out = doc.serialize()
        assert out.startswith("# 头注释\nShow\n    SetTextColor 255 0 0 # 红\n")
