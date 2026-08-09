"""解析器单测：往返保真、编码探测、块切分、未知透传、损坏容错。"""

from __future__ import annotations

import pytest

from app.encoding import decode_filter, encode_filter
from app.parser import (
    K_BLANK,
    K_COMMENT,
    K_CONDITION,
    K_HEADER,
    K_PASSTHROUGH,
    K_PREAMBLE,
    K_STYLE,
    K_UNKNOWN,
    FilterDocument,
    parse_filter_text,
)

SAMPLE = (
    "# 示例过滤器\n"
    "\n"
    "Show\n"
    "    BaseType \"Divine Orb\" \"Exalted Orb\"\n"
    "    Rarity Unique\n"
    "    SetTextColor 255 255 255 255\n"
    "    SetBackgroundColor 0 0 0\n"
    "    SetFontSize 40\n"
    "    PlayAlertSoundPositional 5 300\n"
    "    # 行内注释\n"
    "    CustomDirective foo bar\n"
    "\n"
    "Hide\n"
    "    BaseType \"Scroll of Wisdom\"\n"
    "    DisableDropSound\n"
)


class TestRoundTrip:
    def test_byte_roundtrip_unchanged(self):
        raw = SAMPLE.encode("utf-8")
        doc = parse_filter_text(SAMPLE)
        assert doc.serialize() == SAMPLE
        assert doc.serialize_bytes() == raw

    def test_byte_roundtrip_crlf(self):
        text = "Show\r\n    SetTextColor 1 2 3\r\nHide\r\n"
        doc = parse_filter_text(text)
        assert doc.serialize() == text

    def test_roundtrip_with_bom(self):
        raw = b"\xef\xbb\xbf" + SAMPLE.encode("utf-8")
        text, enc = decode_filter(raw)
        assert enc == "utf-8-sig"
        doc = parse_filter_text(text, encoding=enc)
        assert encode_filter(doc.serialize(), enc) == raw

    def test_gbk_roundtrip(self):
        text = "Show\n    # 注释\n    SetTextColor 1 2 3\n"
        raw = text.encode("gbk")
        decoded, enc = decode_filter(raw)
        assert enc == "gbk"
        doc = parse_filter_text(decoded, encoding=enc)
        assert encode_filter(doc.serialize(), enc) == raw


class TestEncoding:
    def test_utf8_bom_detected(self):
        text, enc = decode_filter(b"\xef\xbb\xbfabc")
        assert enc == "utf-8-sig"

    def test_gbk_detected(self):
        raw = "中文注释".encode("gbk")
        text, enc = decode_filter(raw)
        assert enc == "gbk"
        assert text == "中文注释"

    def test_latin1_fallback_never_crashes(self):
        raw = bytes(range(0, 256))
        text, enc = decode_filter(raw)
        assert enc == "latin-1"
        assert len(text) == 256


class TestBlockSplit:
    def test_block_count_and_kinds(self):
        doc = parse_filter_text(SAMPLE)
        assert len(doc.blocks) == 2
        assert doc.blocks[0].is_show is True
        assert doc.blocks[1].is_show is False

    def test_line_classification(self):
        doc = parse_filter_text(SAMPLE)
        kinds = {ln.kind for ln in doc.lines}
        assert K_HEADER in kinds
        assert K_CONDITION in kinds
        assert K_STYLE in kinds
        assert K_COMMENT in kinds
        assert K_BLANK in kinds

    def test_condition_and_style_indices(self):
        doc = parse_filter_text(SAMPLE)
        b0 = doc.blocks[0]
        conds = [doc.lines[ln].text.strip() for ln in b0.conditions]
        styles = [doc.lines[ln].directive for ln in b0.styles]
        assert any("BaseType" in c for c in conds)
        assert "SetTextColor" in styles
        assert "SetFontSize" in styles
        assert "PlayAlertSoundPositional" in styles

    def test_unknown_directive_passthrough(self):
        doc = parse_filter_text(SAMPLE)
        b0 = doc.blocks[0]
        unknown = [ln for ln in b0.passthrough if doc.lines[ln].kind == K_UNKNOWN]
        assert len(unknown) == 1
        assert "CustomDirective" in doc.lines[unknown[0]].text
        assert doc.serialize() == SAMPLE

    def test_continue_is_passthrough(self):
        doc = parse_filter_text("Show\n    Continue\n")
        b0 = doc.blocks[0]
        kinds = {doc.lines[ln].kind for ln in b0.passthrough}
        assert K_PASSTHROUGH in kinds

    def test_style_lines_lookup(self):
        doc = parse_filter_text(SAMPLE)
        b0 = doc.blocks[0]
        found = doc.style_lines(b0, "SetTextColor")
        assert len(found) == 1


class TestTolerance:
    def test_content_outside_block_recorded(self):
        text = "SetTextColor 1 2 3\nShow\n    BaseType \"X\"\n"
        doc = parse_filter_text(text)
        assert len(doc.issues) == 1
        assert doc.issues[0].reason == "块外内容（第一个 Show/Hide 之前）"
        # 透传保留，不影响其余块
        assert doc.serialize() == text
        assert len(doc.blocks) == 1

    def test_truncated_file_no_crash(self):
        text = "Show\n    BaseType \"Divine\"\n    SetTextColor 255 255"
        doc = parse_filter_text(text)
        assert len(doc.blocks) == 1
        assert doc.serialize() == text

    def test_empty_file(self):
        doc = parse_filter_text("")
        assert len(doc.blocks) == 0
        assert doc.serialize() == ""

    def test_only_comments(self):
        text = "# only comments\n# more\n"
        doc = parse_filter_text(text)
        assert len(doc.blocks) == 0
        assert len(doc.issues) == 0
        assert doc.serialize() == text


class TestStyleLookup:
    def test_condition_items(self):
        doc = parse_filter_text(SAMPLE)
        b0 = doc.blocks[0]
        items = doc.condition_items(b0)
        assert ("BaseType", '"Divine Orb" "Exalted Orb"') in items
        assert ("Rarity", "Unique") in items


class TestOperatorStrip:
    def test_eq_stripped(self):
        doc = parse_filter_text('Show\n    BaseType == "Essence of Hysteria"\n')
        items = dict(doc.condition_items(doc.blocks[0]))
        assert items["BaseType"] == '"Essence of Hysteria"'

    def test_ne_stripped(self):
        doc = parse_filter_text('Show\n    BaseType != "Waystone (Tier 1)"\n')
        items = dict(doc.condition_items(doc.blocks[0]))
        assert items["BaseType"] == '"Waystone (Tier 1)"'

    def test_bare_eq_stripped(self):
        doc = parse_filter_text('Show\n    BaseType = "Divine Orb"\n')
        items = dict(doc.condition_items(doc.blocks[0]))
        assert items["BaseType"] == '"Divine Orb"'

    def test_no_operator_value_unchanged(self):
        doc = parse_filter_text('Show\n    BaseType "Divine Orb"\n')
        items = dict(doc.condition_items(doc.blocks[0]))
        assert items["BaseType"] == '"Divine Orb"'
