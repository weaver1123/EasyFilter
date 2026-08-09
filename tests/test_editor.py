"""编辑内核单测：全局替换、多选批量、条件只读、撤销/重做、序列化正确性。"""

from __future__ import annotations

import pytest

from app.editor import StyleEditor, clamp_font_size
from app.parser import parse_filter_text
from app.styles import MapIcon, Sound

SAMPLE = (
    "# 注释头\n"
    "\n"
    "Show\n"
    "    BaseType \"Divine Orb\"\n"
    "    SetTextColor 255 255 255\n"
    "    SetBackgroundColor 20 20 20\n"
    "    SetFontSize 40\n"
    "    PlayAlertSoundPositional 5 300\n"
    "Hide\n"
    "    BaseType \"Scroll of Wisdom\"\n"
    "    SetTextColor 128 128 128\n"
    "    PlayAlertSound 3\n"
)


def make_editor():
    doc = parse_filter_text(SAMPLE)
    return StyleEditor(doc), doc


class TestGlobalReplace:
    def test_global_color(self):
        ed, doc = make_editor()
        n = ed.set_global("SetTextColor", (255, 215, 0, 255))
        assert n == 2
        out = doc.serialize()
        assert "SetTextColor 255 215 0" in out
        assert "SetTextColor 128 128 128" not in out

    def test_global_font_size(self):
        ed, doc = make_editor()
        ed.set_global("SetFontSize", 32)
        assert "SetFontSize 32" in doc.serialize()
        assert "SetFontSize 40" not in doc.serialize()

    def test_global_sound(self):
        ed, doc = make_editor()
        ed.set_global_sound(Sound(id=8, volume=100))
        out = doc.serialize()
        assert "PlayAlertSoundPositional 8 100" in out
        assert "PlayAlertSound 3" not in out
        assert "PlayAlertSoundPositional 5 300" not in out

    def test_global_remove_sound(self):
        ed, doc = make_editor()
        ed.remove_sound_global()
        out = doc.serialize()
        assert "DisableDropSound" in out
        assert "PlayAlertSound" not in out

    def test_impact_count(self):
        ed, doc = make_editor()
        n = ed.set_global("SetTextColor", (1, 2, 3, 255))
        assert n == 2


class TestPerBlock:
    def test_replace_existing(self):
        ed, doc = make_editor()
        ed.set_blocks([0], "SetBackgroundColor", (255, 0, 0, 255))
        assert "SetBackgroundColor 255 0 0" in doc.serialize()

    def test_insert_missing_directive(self):
        ed, doc = make_editor()
        ed.set_blocks([1], "SetBackgroundColor", (0, 0, 255, 255))
        out = doc.serialize()
        # 背景色行被插入到 Hide 块内
        assert "SetBackgroundColor 0 0 255" in out
        b1 = doc.blocks[1]
        found = doc.style_lines(b1, "SetBackgroundColor")
        assert len(found) == 1
        # 往返保真：仅新增一行
        assert out.count("SetBackgroundColor") == 2

    def test_multiselect_batch(self):
        ed, doc = make_editor()
        ed.set_blocks([0, 1], "SetTextColor", (0, 255, 0, 255))
        out = doc.serialize()
        assert out.count("SetTextColor 0 255 0") == 2

    def test_condition_readonly(self):
        ed, doc = make_editor()
        before = doc.serialize()
        # 条件区不可被任何编辑器操作触及：仅样式操作后条件行仍不变
        ed.set_global("SetTextColor", (9, 9, 9, 255))
        after = doc.serialize()
        assert 'BaseType "Divine Orb"' in after
        assert 'BaseType "Scroll of Wisdom"' in after
        assert before.count("BaseType") == after.count("BaseType")


class TestSoundCleanup:
    def test_set_blocks_sound_removes_disable(self):
        ed = StyleEditor(parse_filter_text("Show\n    DisableDropSound\n    PlayAlertSound 3\n"))
        n = ed.set_blocks_sound([0], Sound(id=8, volume=100))
        out = ed.doc.serialize()
        assert "DisableDropSound" not in out
        assert "PlayAlertSoundPositional 8 100" in out
        assert n == 2

    def test_set_blocks_sound_on_disable_only_inserts(self):
        ed = StyleEditor(parse_filter_text("Show\n    DisableDropSound\n"))
        ed.set_blocks_sound([0], Sound(id=6, volume=80))
        out = ed.doc.serialize()
        assert "DisableDropSound" not in out
        assert "PlayAlertSoundPositional 6 80" in out

    def test_global_sound_replaces_custom(self):
        ed = StyleEditor(parse_filter_text("Show\n    CustomAlertSound Sounds/x.wav\n"))
        ed.set_global_sound(Sound(id=7, volume=90))
        out = ed.doc.serialize()
        assert "CustomAlertSound" not in out
        assert "PlayAlertSoundPositional 7 90" in out

    def test_global_sound_removes_disable(self):
        ed = StyleEditor(parse_filter_text(
            "Show\n    DisableDropSound\nHide\n    PlayAlertSound 3\n"))
        ed.set_global_sound(Sound(id=5, volume=100))
        out = ed.doc.serialize()
        assert "DisableDropSound" not in out
        assert out.count("PlayAlertSoundPositional 5 100") == 1

    def test_remove_sound_no_duplicate_disable(self):
        ed = StyleEditor(parse_filter_text("Show\n    DisableDropSound\n    PlayAlertSound 3\n"))
        ed.remove_sound_blocks([0])
        out = ed.doc.serialize()
        assert out.count("DisableDropSound") == 1

    def test_undo_redo_after_disable_cleanup(self):
        ed = StyleEditor(parse_filter_text("Show\n    DisableDropSound\n"))
        ed.set_blocks_sound([0], Sound(id=3, volume=100))
        assert "DisableDropSound" not in ed.doc.serialize()
        ed.undo()
        assert "DisableDropSound" in ed.doc.serialize()
        ed.undo()
        assert ed.doc.serialize() == "Show\n    DisableDropSound\n"
        ed.redo()
        ed.redo()
        out = ed.doc.serialize()
        assert "DisableDropSound" not in out
        assert "PlayAlertSoundPositional 3 100" in out


class TestUndoRedo:
    def test_undo_redo_global(self):
        ed, doc = make_editor()
        ed.set_global("SetTextColor", (1, 2, 3, 255))
        assert "SetTextColor 1 2 3" in doc.serialize()
        ed.undo()
        assert doc.serialize() == SAMPLE
        ed.redo()
        assert "SetTextColor 1 2 3" in doc.serialize()

    def test_undo_insert(self):
        ed, doc = make_editor()
        ed.set_blocks([1], "SetBackgroundColor", (0, 0, 255, 255))
        assert "SetBackgroundColor 0 0 255" in doc.serialize()
        ed.undo()
        assert doc.serialize() == SAMPLE
        ed.redo()
        out = doc.serialize()
        assert "SetBackgroundColor 0 0 255" in out
        assert out.count("SetBackgroundColor") == 2

    def test_undo_remove_sound(self):
        ed, doc = make_editor()
        ed.remove_sound_global()
        assert "DisableDropSound" in doc.serialize()
        ed.undo()
        assert doc.serialize() == SAMPLE


class TestBatchLineNumberIntegrity:
    """回归 bug7：批处理里插入行会使后续替换/删除的行号失效，导致块头被误改。

    行号以命令创建时的坐标为基准，必须按行号从大到小应用，撤销从低到高。
    """

    def test_set_blocks_sound_mixed_replace_insert_keeps_structure(self):
        text = (
            "Show # 甲\n"
            "    BaseType \"A\"\n"
            "    CustomAlertSound Sounds/a.wav\n"
            "Show # 乙\n"
            "    BaseType \"B\"\n"
            "Show # 丙\n"
            "    BaseType \"C\"\n"
            "    CustomAlertSound Sounds/c.wav 300\n"
        )
        doc = parse_filter_text(text)
        ed = StyleEditor(doc)
        ed.set_blocks_sound([0, 1, 2], Sound(id=5, volume=100))
        out = doc.serialize()
        # 三块均得到统一音效，原有自定义音效被替换
        assert out.count("PlayAlertSoundPositional 5 100") == 3
        assert "CustomAlertSound" not in out
        # 块头保留、块数与重新解析一致
        assert "Show # 甲" in out and "Show # 乙" in out and "Show # 丙" in out
        re_doc = parse_filter_text(out)
        assert len(re_doc.blocks) == 3
        # 撤销后逐字节还原
        ed.undo()
        assert doc.serialize() == text

    def test_set_blocks_mixed_replace_insert_keeps_structure(self):
        text = (
            "Show\n    BaseType \"A\"\n    SetTextColor 1 1 1\n"
            "Show\n    BaseType \"B\"\n"
            "Show\n    BaseType \"C\"\n    SetTextColor 2 2 2\n"
        )
        doc = parse_filter_text(text)
        ed = StyleEditor(doc)
        ed.set_blocks([0, 1, 2], "SetTextColor", (9, 9, 9, 255))
        out = doc.serialize()
        assert out.count("SetTextColor 9 9 9") == 3
        assert len(parse_filter_text(out).blocks) == 3
        ed.undo()
        assert doc.serialize() == text

    def test_grouped_command_undo_redo_structural(self):
        doc = parse_filter_text(
            "Show\n    BaseType \"A\"\n    CustomAlertSound Sounds/a.wav\n"
            "Show\n    BaseType \"B\"\n"
        )
        ed = StyleEditor(doc)
        orig = doc.serialize()

        def _run() -> int:
            total = ed.set_blocks_sound([0, 1], Sound(id=4, volume=80))
            return total

        ed.apply_grouped(_run, "批量")
        out = doc.serialize()
        assert out.count("PlayAlertSoundPositional 4 80") == 2
        assert len(parse_filter_text(out).blocks) == 2
        # 合并命令仍可单步撤销/重做，且跨命令的行号各自有效
        ed.undo()
        assert doc.serialize() == orig
        ed.redo()
        re_doc = parse_filter_text(doc.serialize())
        assert len(re_doc.blocks) == 2
        assert re_doc.serialize().count("PlayAlertSoundPositional 4 80") == 2


class TestSerialization:
    def test_inline_comment_preserved(self):
        text = "Show\n    SetTextColor 255 255 255 # 白色\n"
        ed = StyleEditor(parse_filter_text(text))
        ed.set_global("SetTextColor", (255, 215, 0, 255))
        out = ed.doc.serialize()
        assert "# 白色" in out
        assert "SetTextColor 255 215 0" in out

    def test_indent_preserved(self):
        text = "Show\n        SetTextColor 1 2 3\n"
        ed = StyleEditor(parse_filter_text(text))
        ed.set_global("SetTextColor", (4, 5, 6, 255))
        assert "        SetTextColor 4 5 6" in ed.doc.serialize()

    def test_crlf_preserved(self):
        text = "Show\r\n    SetTextColor 1 2 3\r\n"
        ed = StyleEditor(parse_filter_text(text))
        ed.set_global("SetTextColor", (9, 9, 9, 255))
        assert ed.doc.serialize() == "Show\r\n    SetTextColor 9 9 9\r\n"

    def test_block_references_stay_consistent_after_edit(self):
        ed, doc = make_editor()
        ed.set_blocks([1], "SetBackgroundColor", (1, 1, 1, 255))
        ed.set_blocks([0], "SetFontSize", 22)
        # 所有行号连续
        linenos = [ln.lineno for ln in doc.lines]
        assert linenos == list(range(len(doc.lines)))
        # 每个块的行号引用都在自身范围内
        for b in doc.blocks:
            refs = [b.header_lineno] + b.conditions + b.styles + b.passthrough
            assert all(b.start_lineno <= r <= b.end_lineno for r in refs)
        # 往返保真：只有改动处不同，行数 = 原行数 + 1（仅新增一行背景色）
        assert len(doc.lines) == len(SAMPLE.split("\n")) + 1

    def test_remove_style_blocks_deletes_directive(self):
        ed, doc = make_editor()
        b0 = doc.blocks[0]
        assert ed.block_font_size(b0) == 40
        n = ed.remove_style_blocks([0], "SetFontSize")
        assert n == 1
        assert ed.block_font_size(b0) is None
        assert "SetFontSize" not in doc.serialize()
        # 其余指令保留
        assert "SetTextColor 255 255 255" in doc.serialize()

    def test_remove_style_blocks_multiple_directives(self):
        ed, doc = make_editor()
        ed.set_blocks([0, 1], "SetBackgroundColor", (1, 1, 1, 255))
        n = ed.remove_style_blocks([0, 1], "SetBackgroundColor")
        assert n == 2
        for b in doc.blocks:
            assert ed.block_color(b, "SetBackgroundColor") is None
        # 行号仍连续、块引用自洽
        assert [ln.lineno for ln in doc.lines] == list(range(len(doc.lines)))

    def test_remove_style_blocks_undo_restores(self):
        ed, doc = make_editor()
        before = doc.serialize()
        ed.remove_style_blocks([0], "SetFontSize")
        ed.undo()
        assert doc.serialize() == before
        assert ed.block_font_size(doc.blocks[0]) == 40


class TestHelpers:
    def test_clamp_font_size(self):
        from app.config import FONT_SIZE_MAX

        assert clamp_font_size(0) == 1
        assert clamp_font_size(999) == FONT_SIZE_MAX
        assert clamp_font_size(32) == 32

    def test_query_current_styles(self):
        ed, doc = make_editor()
        b0 = doc.blocks[0]
        assert ed.block_color(b0, "SetTextColor") == (255, 255, 255, 255)
        assert ed.block_font_size(b0) == 40
        s = ed.block_sound(b0)
        assert s is not None and s.id == 5 and s.volume == 300


class TestEffect:
    TEXT = (
        "Show\n"
        "    BaseType \"Divine Orb\"\n"
        "    PlayEffect Red\n"
        "    MinimapIcon 0 Red Star\n"
        "Show\n"
        "    BaseType \"Mirror of Kalandra\"\n"
    )

    def test_block_effect_reads(self):
        ed = StyleEditor(parse_filter_text(self.TEXT))
        eff = ed.block_effect(ed.doc.blocks[0])
        assert eff.play_effect == "Red"
        assert eff.map_icon == MapIcon(size=0, color="Red", shape="Star")
        empty = ed.block_effect(ed.doc.blocks[1])
        assert empty.play_effect is None and empty.map_icon is None

    def test_set_blocks_effect_replaces(self):
        ed = StyleEditor(parse_filter_text(self.TEXT))
        ed.set_blocks([0], "PlayEffect", "Orange")
        ed.set_blocks([0], "MinimapIcon", MapIcon(size=1, color="Yellow", shape="Star"))
        out = ed.doc.serialize()
        assert "PlayEffect Orange" in out
        assert "PlayEffect Red" not in out
        assert "MinimapIcon 1 Yellow Star" in out
        assert "MinimapIcon 0 Red Star" not in out

    def test_set_blocks_effect_inserts_missing(self):
        ed = StyleEditor(parse_filter_text(self.TEXT))
        ed.set_blocks([1], "PlayEffect", "Pink")
        out = ed.doc.serialize()
        assert "PlayEffect Pink" in out
        assert len(parse_filter_text(out).blocks) == 2

    def test_remove_effect_directive(self):
        ed = StyleEditor(parse_filter_text(self.TEXT))
        n = ed.remove_style_blocks([0], "PlayEffect")
        assert n == 1
        eff = ed.block_effect(ed.doc.blocks[0])
        assert eff.play_effect is None
        assert eff.map_icon == MapIcon(size=0, color="Red", shape="Star")
        ed.undo()
        assert ed.block_effect(ed.doc.blocks[0]).play_effect == "Red"

    def test_global_effect(self):
        ed = StyleEditor(parse_filter_text(
            "Show\n    PlayEffect Red\n    MinimapIcon 0 Red Star\n"
            "Show\n    PlayEffect Blue\n    MinimapIcon 1 Blue Circle\n"))
        n = ed.set_global("PlayEffect", "Yellow")
        assert n == 2
        out = ed.doc.serialize()
        assert out.count("PlayEffect Yellow") == 2
        assert "PlayEffect Red" not in out
        assert "PlayEffect Blue" not in out

    def test_undo_redo_effect(self):
        ed = StyleEditor(parse_filter_text(self.TEXT))
        before = ed.doc.serialize()
        ed.set_blocks([1], "PlayEffect", "Green")
        assert "PlayEffect Green" in ed.doc.serialize()
        ed.undo()
        assert ed.doc.serialize() == before
        ed.redo()
        assert "PlayEffect Green" in ed.doc.serialize()


class TestToggleVisibility:
    def test_toggle_show_to_hide(self):
        ed, doc = make_editor()
        b0 = doc.blocks[0]
        assert b0.is_show
        n = ed.toggle_blocks_visibility([0])
        assert n == 1
        assert not doc.blocks[0].is_show
        assert doc.lines[b0.header_lineno].text.startswith("Hide")
        out = doc.serialize()
        assert out.startswith("# 注释头\n\nHide\n")
        assert "SetTextColor 255 255 255" in out

    def test_toggle_hide_to_show(self):
        ed, doc = make_editor()
        ed.toggle_blocks_visibility([1])
        assert doc.blocks[1].is_show
        assert doc.lines[doc.blocks[1].header_lineno].text.startswith("Show")

    def test_toggle_multiselect(self):
        ed, doc = make_editor()
        ed.toggle_blocks_visibility([0, 1])
        assert not doc.blocks[0].is_show and doc.blocks[1].is_show
        out = doc.serialize()
        assert out.count("\nShow") == 1 and out.count("\nHide") == 1

    def test_preserves_indent_comment_and_ending(self):
        text = "    Show # 甲\n        BaseType \"A\"\n"
        ed = StyleEditor(parse_filter_text(text))
        ed.toggle_blocks_visibility([0])
        assert ed.doc.serialize() == "    Hide # 甲\n        BaseType \"A\"\n"
        assert not ed.doc.blocks[0].is_show

    def test_crlf_preserved(self):
        text = "Show\r\n    BaseType \"A\"\r\nHide\r\n"
        ed = StyleEditor(parse_filter_text(text))
        ed.toggle_blocks_visibility([0])
        assert ed.doc.serialize() == "Hide\r\n    BaseType \"A\"\r\nHide\r\n"
        ed.toggle_blocks_visibility([0])
        assert ed.doc.serialize() == text

    def test_undo_redo_restores_state_and_text(self):
        ed, doc = make_editor()
        before = doc.serialize()
        ed.toggle_blocks_visibility([0])
        assert not doc.blocks[0].is_show
        ed.undo()
        assert doc.serialize() == before
        assert doc.blocks[0].is_show
        ed.redo()
        assert not doc.blocks[0].is_show
        assert doc.lines[doc.blocks[0].header_lineno].text.startswith("Hide")

    def test_toggle_same_state_keeps_structure(self):
        ed, doc = make_editor()
        ed.toggle_blocks_visibility([0])
        ed.toggle_blocks_visibility([0])
        assert doc.serialize() == SAMPLE
        assert len(parse_filter_text(doc.serialize()).blocks) == 2


class TestCrlfFidelity:
    """行尾保真：`\\r\\r\\n` 编辑往返不得产生三重 CR，且保持字节级一致。"""

    def test_split_comment_excludes_line_ending(self):
        from app.editor import _split_trailing_comment

        code, comment = _split_trailing_comment("    PlayEffect Red # 光柱\r\r\n")
        assert code == "    PlayEffect Red"
        assert comment == " # 光柱"

    def test_replace_preserves_crlf_no_triple_cr(self):
        text = "Show\r\n    PlayEffect Red # 光柱\r\r\nHide\r\n"
        ed = StyleEditor(parse_filter_text(text, encoding="utf-8"))
        ed.set_blocks([0], "PlayEffect", "Orange")
        out = ed.doc.serialize()
        assert "\r\r\r\n" not in out
        assert out == "Show\r\n    PlayEffect Orange # 光柱\r\r\nHide\r\n"

    def test_replace_undo_redo_byte_exact(self):
        text = "Show\r\n    PlayEffect Red # 光柱\r\r\nHide\r\n"
        ed = StyleEditor(parse_filter_text(text, encoding="utf-8"))
        ed.set_blocks([0], "PlayEffect", "Orange")
        ed.undo()
        assert ed.doc.serialize() == text
        ed.redo()
        assert "\r\r\r\n" not in ed.doc.serialize()
        assert ed.doc.serialize() == "Show\r\n    PlayEffect Orange # 光柱\r\r\nHide\r\n"

    def test_color_line_comment_with_crlf(self):
        text = "Show\r\n    SetTextColor 255 255 255 # 白\r\r\nHide\n"
        ed = StyleEditor(parse_filter_text(text, encoding="utf-8"))
        assert ed.block_color(ed.doc.blocks[0], "SetTextColor") is not None
        ed.set_blocks([0], "SetTextColor", (1, 2, 3, 255))
        out = ed.doc.serialize()
        assert "\r\r\r\n" not in out
        assert "    SetTextColor 1 2 3 # 白\r\r\n" in out

    def test_plain_crlf_unchanged(self):
        text = "Show\r\n    SetFontSize 40\r\nHide\r\n"
        ed = StyleEditor(parse_filter_text(text, encoding="utf-8"))
        ed.set_blocks([0], "SetFontSize", 30)
        assert ed.doc.serialize() == "Show\r\n    SetFontSize 30\r\nHide\r\n"
