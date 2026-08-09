"""分享包单测：导出/导入校验/匹配/应用/撤销 round-trip。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Config
from app.editor import StyleEditor
from app.parser import parse_filter_text
from app.share import (
    apply_package,
    decode_package,
    diff_summary,
    encode_package,
    export_package,
    match_blocks,
)

DOC_A = (
    'Show\n    Class "Currency"\n    SetTextColor 255 200 0\n    SetFontSize 40\n'
    "Hide\n    Rarity Normal\n    SetBackgroundColor 20 20 20\n"
)


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def load_doc(text=DOC_A):
    return parse_filter_text(text, encoding="utf-8")


class TestExport:
    def test_export_structure(self, config):
        doc = load_doc()
        pkg = export_package(doc, config, {"name": "我的方案", "author": "甲"})
        assert pkg["format"] == "easyfilter-share"
        assert pkg["meta"]["name"] == "我的方案"
        assert len(pkg["blocks"]) == 2
        assert pkg["blocks"][0]["signature"] == [["Class", '"Currency"']]
        assert ["SetTextColor", "255 200 0"] in pkg["blocks"][0]["styles"]

    def test_summary_none_without_backup(self, config, tmp_path):
        doc = load_doc()
        pkg = export_package(doc, config, {"name": "x"})
        assert pkg["summary"] is None

    def test_summary_with_backup(self, config, tmp_path):
        from app.backup import BackupStore

        target = tmp_path / "f.filter"
        target.write_bytes(DOC_A.encode("utf-8"))
        BackupStore(config).create_backup(target, note="导入前原样")
        # 修改后再导出：两个块都改了文字颜色
        doc = load_doc()
        editor = StyleEditor(doc)
        editor.set_blocks([0], "SetTextColor", (1, 1, 1, 255))
        pkg = export_package(doc, config, {"name": "x"})
        assert pkg["summary"] == {"changed_blocks": 1, "total_blocks": 2}
        # 未修改时统计为 0
        pkg2 = export_package(load_doc(), config, {"name": "x"})
        assert pkg2["summary"]["changed_blocks"] == 0

    def test_encode_decode(self, config):
        doc = load_doc()
        pkg = export_package(doc, config, {"name": "往返"})
        raw = encode_package(pkg)
        got, err = decode_package(raw)
        assert err is None and got["meta"]["name"] == "往返"

    def test_decode_rejects_bad_json(self):
        got, err = decode_package(b"not json")
        assert got is None and "JSON" in err

    def test_decode_rejects_wrong_format(self):
        got, err = decode_package(b'{"format": "other", "blocks": []}')
        assert got is None and "格式" in err

    def test_decode_rejects_missing_blocks(self):
        got, err = decode_package(b'{"format": "easyfilter-share"}')
        assert got is None and "规则块" in err


class TestMatch:
    def test_match_identical_doc(self, config):
        doc1 = load_doc()
        doc2 = load_doc()
        pkg = export_package(doc1, config, {"name": "x"})
        matched, unmatched = match_blocks(doc2, pkg)
        assert len(matched) == 2 and unmatched == 0
        assert matched[0] == [0] and matched[1] == [1]

    def test_match_after_styles_change(self, config):
        doc1 = load_doc()
        doc2 = load_doc()
        editor = StyleEditor(doc2)
        editor.set_blocks([0], "SetTextColor", (1, 2, 3, 255))
        pkg = export_package(doc1, config, {"name": "x"})
        matched, unmatched = match_blocks(doc2, pkg)
        assert len(matched) == 2 and unmatched == 0

    def test_match_unmatched_reported(self, config):
        doc1 = load_doc()
        doc2 = parse_filter_text("Show\n    Rarity Unique\n    SetFontSize 20\n")
        pkg = export_package(doc1, config, {"name": "x"})
        matched, unmatched = match_blocks(doc2, pkg)
        assert matched == [] and unmatched == 2


class TestApply:
    def test_apply_then_undo(self, config):
        src = load_doc()
        target = parse_filter_text(
            'Show\n    Class "Currency"\n    SetTextColor 1 1 1\n    SetFontSize 20\n'
        )
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        summary = apply_package(editor, pkg, matched)
        assert summary.matched_blocks == 1
        text = target.serialize()
        assert "SetTextColor 255 200 0" in text
        assert "SetFontSize 40" in text
        # 单次撤销恢复全部
        editor.undo()
        assert "SetTextColor 255 200 0" not in target.serialize()
        assert "SetFontSize 20" in target.serialize()

    def test_apply_inserts_missing_style(self, config):
        src = parse_filter_text("Show\n    Class \"Currency\"\n    SetFontSize 40\n")
        target = parse_filter_text("Show\n    Class \"Currency\"\n    SetTextColor 9 9 9\n")
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        apply_package(editor, pkg, matched)
        text = target.serialize()
        assert "SetFontSize 40" in text
        assert "SetTextColor 9 9 9" in text  # 不覆盖未匹配的样式

    def test_apply_custom_sound(self, config):
        src = parse_filter_text("Show\n    Class \"Currency\"\n    CustomAlertSound Sounds/a.wav\n")
        target = parse_filter_text("Show\n    Class \"Currency\"\n")
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        apply_package(editor, pkg, matched)
        assert 'CustomAlertSound "Sounds/a.wav"' in target.serialize()

    def test_apply_skip_unknown_directive(self, config):
        src = parse_filter_text("Show\n    Class \"Currency\"\n    SetCornerText 左上\n")
        target = parse_filter_text("Show\n    Class \"Currency\"\n")
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        summary = apply_package(editor, pkg, matched)
        assert summary.skipped_styles >= 1
        assert "SetCornerText" in summary.skipped_directives

    def test_apply_no_match_noop(self, config):
        src = parse_filter_text("Show\n    Rarity Unique\n    SetFontSize 40\n")
        target = parse_filter_text("Show\n    Class \"Currency\"\n")
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, unmatched = match_blocks(target, pkg)
        summary = apply_package(editor, pkg, matched)
        assert unmatched == 1 and summary.matched_blocks == 0
        assert editor.recent_command() is None

    def test_conditions_untouched(self, config):
        src = load_doc()
        target = load_doc()
        pkg = export_package(src, config, {"name": "x"})
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        conditions_before = list(target.blocks[0].conditions)
        apply_package(editor, pkg, matched)
        assert list(target.blocks[0].conditions) == conditions_before
        assert target.blocks[0].conditions == src.blocks[0].conditions


class TestRoundTrip:
    def test_export_import_apply_undo(self, config, tmp_path):
        pkg_file = tmp_path / "scheme.easyfilter"
        src = load_doc()
        pkg_file.write_bytes(encode_package(export_package(src, config, {"name": "回环"})))
        raw = pkg_file.read_bytes()
        pkg, err = decode_package(raw)
        assert err is None
        target = load_doc()
        editor = StyleEditor(target)
        matched, _ = match_blocks(target, pkg)
        summary = apply_package(editor, pkg, matched)
        assert summary.applied_styles >= 2
        editor.undo()
        assert target.serialize() == load_doc().serialize()
