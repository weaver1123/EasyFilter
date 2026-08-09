"""中英映射单测：命中、未命中、资源损坏容错。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.mapper import CnMapper, UNKNOWN_SUFFIX

VALID = {"currency": {"Divine Orb": "神圣石"}, "maps": {"Beach Map": "海滩图"}}


class TestLookup:
    def test_hit(self):
        m = CnMapper(data=VALID)
        assert m.lookup("Divine Orb") == "神圣石"
        assert m.lookup("divine orb") == "神圣石"  # 不区分大小写

    def test_miss(self):
        m = CnMapper(data=VALID)
        assert m.lookup("Nonexistent Item") is None

    def test_display_hit(self):
        m = CnMapper(data=VALID)
        assert m.display("Divine Orb") == "神圣石"

    def test_display_miss(self):
        m = CnMapper(data=VALID)
        out = m.display("Totally Unknown")
        assert out.startswith("Totally Unknown")
        assert UNKNOWN_SUFFIX in out

    def test_real_resource_loads(self):
        m = CnMapper()
        assert m.load_error is None
        assert m.count > 100
        assert m.lookup("Divine Orb") == "神圣石"


class TestAuthoritativeNames:
    """重建后的 poe2 段应以官方译名替代分组标签。"""

    def test_waystone_tier(self):
        m = CnMapper()
        assert m.lookup("Waystone (Tier 1)") == "引路石（1阶）"
        assert m.lookup("Waystone (Tier 15)") == "引路石（15阶）"

    def test_base_equipment(self):
        m = CnMapper()
        assert m.lookup("Ancestral Tiara") == "先祖冠冕"  # 旧映射误为「高物等装备」
        assert m.lookup("Solar Amulet") == "日曜项链"
        assert m.lookup("Grinning Mask") == "狞笑面罩"

    def test_special_missing_items(self):
        m = CnMapper()
        assert m.lookup("Scarab") == "圣甲虫"
        assert m.lookup("Thaumaturgic Flux") == "秘术溶剂"

    def test_pattern_fragments(self):
        m = CnMapper()
        assert m.lookup(" Idol") == "雕像（任意）"
        assert m.lookup("Idol of ") == "雕像（任意）"
        assert m.lookup("Essence of") == "精华（任意）"


class TestCorruptResource:
    def test_missing_file(self, tmp_path):
        m = CnMapper(source=tmp_path / "nope.json")
        assert m.load_error is not None
        assert m.count == 0
        # 不崩溃，仍可查询（全 miss）
        assert m.display("Anything") != "Anything"  # 带未知标记

    def test_invalid_json(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        m = CnMapper(source=bad)
        assert m.load_error is not None
        assert m.count == 0
