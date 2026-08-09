"""中文解读单测：逐行翻译、整块结论、未知指令、示例反推。"""

from __future__ import annotations

import pytest

from app.explain import explain_block, infer_example_names
from app.mapper import CnMapper
from app.parser import parse_filter_text

MAPPER = CnMapper({"currency": {"divine orb": "神圣石"}, "items": {"exalted orb": "崇高石"}})


def make_doc(text: str):
    return parse_filter_text(text, encoding="utf-8")


class TestExplainLines:
    def test_condition_translated(self):
        doc = make_doc('Show\n    Class "Currency"\n    Rarity Unique\n')
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        by = {l.directive: l for l in ex.lines}
        assert by["Class"].value_cn == "Currency"
        assert by["Rarity"].value_cn == "传说"

    def test_style_translated(self):
        doc = make_doc("Show\n    SetTextColor 255 200 0\n    SetFontSize 40\n    PlayAlertSoundPositional 5 100\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        by = {l.directive: l for l in ex.lines}
        assert by["SetTextColor"].value_cn == "RGB(255,200,0)"
        assert by["SetFontSize"].value_cn == "40 号"
        assert "ID 5" in by["PlayAlertSoundPositional"].value_cn

    def test_custom_sound_path(self):
        doc = make_doc("Show\n    CustomAlertSound Sounds/divine.wav\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        by = {l.directive: l for l in ex.lines}
        assert by["CustomAlertSound"].value_cn == "Sounds/divine.wav"
        assert "播放自定义音频" in by["CustomAlertSound"].note

    def test_unknown_directive_marked(self):
        doc = make_doc("Show\n    NotARealDirective foo\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        unk = [l for l in ex.lines if not l.known]
        assert len(unk) == 1 and unk[0].directive == "NotARealDirective"


class TestConclusion:
    def test_show_conclusion(self):
        doc = make_doc("Show\n    Rarity Unique\n    SetTextColor 255 200 0\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        assert "显示" in ex.conclusion
        assert "传说" in ex.conclusion

    def test_hide_conclusion(self):
        doc = make_doc("Hide\n    DisableDropSound\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        assert "隐藏" in ex.conclusion
        assert "静音" in ex.conclusion

    def test_empty_block_conclusion(self):
        doc = make_doc("Show\n")
        ex = explain_block(doc, doc.blocks[0], MAPPER)
        assert "显示" in ex.conclusion


class TestExampleInference:
    def test_base_type(self):
        doc = make_doc('Show\n    BaseType "Divine Orb"\n')
        names = infer_example_names(doc, doc.blocks[0])
        assert names == ["Divine Orb"]

    def test_class_fallback(self):
        doc = make_doc('Show\n    Class "Maps"\n')
        names = infer_example_names(doc, doc.blocks[0])
        assert names == ["Maps"]

    def test_generic_fallback(self):
        doc = make_doc("Show\n    Rarity Unique\n")
        names = infer_example_names(doc, doc.blocks[0])
        assert names == ["示例传奇装备"]

    def test_cap(self):
        doc = make_doc('Show\n    BaseType "A" "B" "C" "D" "E" "F" "G"\n')
        names = infer_example_names(doc, doc.blocks[0], max_cards=3)
        assert names == ["A", "B", "C"]
