"""分组工具单测：BaseType/Class 值拆分、运算符剥离、块标签、槽位分类。"""

from __future__ import annotations

from app.grouping import (
    KIND_CURRENCY,
    KIND_DIVINATION,
    KIND_EQUIPMENT,
    KIND_GEMS,
    KIND_MAPS,
    KIND_OTHER,
    KINDS,
    base_values,
    categorize,
    class_values,
    split_values,
    strip_quotes,
)
from app.mapper import get_mapper
from app.parser import parse_filter_text
from ui.rule_tree import block_label, resolve_block_labels


class TestSplitValues:
    def test_quoted_tokens_kept_whole(self):
        assert split_values('"Waystone (Tier 1)" "Waystone (Tier 2)"') == [
            "Waystone (Tier 1)",
            "Waystone (Tier 2)",
        ]

    def test_single_token(self):
        assert split_values("Unique") == ["Unique"]

    def test_bare_token_plus_quoted(self):
        assert split_values("Rare \"Exalted Orb\"") == ["Rare", "Exalted Orb"]


class TestStripQuotes:
    def test_double_quotes(self):
        assert strip_quotes('"Gloves"') == "Gloves"

    def test_single_quotes(self):
        assert strip_quotes("'Rune'") == "Rune"


class TestBaseValues:
    def test_multiple_base_types(self):
        doc = parse_filter_text('Show\n    BaseType "A" "B" "C"\n')
        assert base_values(doc, doc.blocks[0]) == ["A", "B", "C"]

    def test_operator_stripped(self):
        doc = parse_filter_text('Show\n    BaseType == "Essence of Hysteria"\n')
        assert base_values(doc, doc.blocks[0]) == ["Essence of Hysteria"]

    def test_operator_never_leaks_eq_token(self):
        doc = parse_filter_text('Show\n    BaseType == "Waystone (Tier 1)"\n')
        assert "==" not in base_values(doc, doc.blocks[0])


class TestClassValues:
    def test_multiple_classes_split(self):
        doc = parse_filter_text('Show\n    Class "Gloves" "Boots" "Helmets"\n')
        assert class_values(doc, doc.blocks[0]) == ["Gloves", "Boots", "Helmets"]

    def test_operator_stripped(self):
        doc = parse_filter_text('Show\n    Class = "Waystones"\n')
        assert class_values(doc, doc.blocks[0]) == ["Waystones"]


class TestBlockLabel:
    def test_base_label_uses_authoritative_name(self):
        mapper = get_mapper()
        doc = parse_filter_text('Show\n    BaseType "Ancestral Tiara"\n')
        assert block_label(doc, doc.blocks[0], mapper) == "先祖冠冕"

    def test_multi_base_suffix(self):
        mapper = get_mapper()
        doc = parse_filter_text('Show\n    BaseType "Waystone (Tier 1)" "Waystone (Tier 2)"\n')
        assert block_label(doc, doc.blocks[0], mapper) == "引路石（1阶） 等 2 个"

    def test_multi_class_suffix(self):
        mapper = get_mapper()
        doc = parse_filter_text('Show\n    Class "Gloves" "Boots"\n')
        assert block_label(doc, doc.blocks[0], mapper) == "手套 等 2 个"


def _resolve(text: str) -> dict[int, str]:
    mapper = get_mapper()
    return resolve_block_labels(parse_filter_text(text), mapper)


class TestResolveBlockLabels:
    def test_no_dup_unchanged(self):
        labels = _resolve('Show\n    BaseType "Ancestral Tiara"\n')
        assert labels[0] == "先祖冠冕"

    def test_same_name_different_rarity(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Rare\n'
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Magic\n'
        )
        assert labels[0] == "先祖冠冕（稀有）"
        assert labels[1] == "先祖冠冕（魔法）"

    def test_same_name_same_rarity_adds_ilvl(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Rare\n    ItemLevel >= 82\n'
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Rare\n    ItemLevel >= 81\n'
        )
        assert labels[0] == "先祖冠冕（稀有 物等82+）"
        assert labels[1] == "先祖冠冕（稀有 物等81+）"

    def test_rarity_range_suffix(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity <= Rare\n'
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Magic\n'
        )
        assert labels[0] == "先祖冠冕（稀有及以下）"
        assert labels[1] == "先祖冠冕（魔法）"

    def test_same_rarity_and_ilvl_adds_extra(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Rare\n    Quality >= 25\n'
            'Show\n    BaseType "Ancestral Tiara"\n    Rarity = Rare\n    Quality >= 10\n'
        )
        assert labels[0] == "先祖冠冕（稀有 品质25+）"
        assert labels[1] == "先祖冠冕（稀有 品质10+）"

    def test_fully_identical_falls_back_to_block_number(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n'
            'Show\n    BaseType "Ancestral Tiara"\n'
        )
        assert labels[0] == "先祖冠冕（第1块）"
        assert labels[1] == "先祖冠冕（第2块）"

    def test_ilvl_range_display(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel >= 55\n    ItemLevel <= 82\n'
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel >= 81\n'
        )
        assert labels[0] == "先祖冠冕（物等55-82）"
        assert labels[1] == "先祖冠冕（物等81+）"

    def test_ilvl_exact_display(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel = 75\n'
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel >= 80\n'
        )
        assert labels[0] == "先祖冠冕（物等75）"
        assert labels[1] == "先祖冠冕（物等80+）"

    def test_ilvl_min_1_is_ignored(self):
        labels = _resolve(
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel >= 1\n    Sockets >= 3\n'
            'Show\n    BaseType "Ancestral Tiara"\n    ItemLevel >= 1\n    Sockets >= 2\n'
        )
        assert labels[0] == "先祖冠冕（孔3+）"
        assert labels[1] == "先祖冠冕（孔2+）"

    def test_all_labels_unique(self):
        labels = _resolve(
            'Show\n    Class "Helmets"\n    ItemLevel >= 81\n    Rarity = Rare\n'
            'Show\n    Class "Helmets"\n    ItemLevel >= 81\n    Rarity = Rare\n'
            'Show\n    Class "Helmets"\n    ItemLevel >= 81\n    Rarity <= Magic\n'
            'Show\n    Class "Helmets"\n    ItemLevel >= 81\n    Rarity = Magic\n'
        )
        assert len(set(labels.values())) == len(labels)


def _cat(text: str) -> str:
    mapper = get_mapper()
    return categorize(parse_filter_text(text), parse_filter_text(text).blocks[0], mapper)


class TestCategorize:
    def test_gems_kind_exists(self):
        assert KIND_GEMS in KINDS

    def test_currency_by_concrete_item(self):
        assert _cat('Show\n    BaseType "Divine Orb"\n') == KIND_CURRENCY

    def test_equipment_by_concrete_item(self):
        assert _cat('Show\n    BaseType "Ancestral Tiara"\n') == KIND_EQUIPMENT

    def test_equipment_by_concrete_weapon(self):
        assert _cat('Show\n    BaseType "Shrine Sceptre"\n') == KIND_EQUIPMENT

    def test_maps_by_waystone(self):
        assert _cat('Show\n    BaseType "Waystone (Tier 1)"\n') == KIND_MAPS

    def test_gems_by_class(self):
        assert _cat('Show\n    Class "Gems"\n') == KIND_GEMS

    def test_gems_by_concrete_gem(self):
        assert _cat('Show\n    BaseType "Fireball"\n') == KIND_GEMS

    def test_divination_by_name(self):
        assert _cat('Show\n    BaseType "The Doctor"\n') == KIND_DIVINATION

    def test_divination_by_class(self):
        assert _cat('Show\n    Class "Divination Card"\n') == KIND_DIVINATION

    def test_class_map(self):
        assert _cat('Show\n    Class "Map"\n') == KIND_MAPS
        assert _cat('Show\n    Class "Waystones"\n') == KIND_MAPS

    def test_class_currency_with_fragment_base(self):
        doc = parse_filter_text('Show\n    Class "Stackable Currency"\n    BaseType "Uncarved Gemstone"\n')
        assert categorize(doc, doc.blocks[0], get_mapper()) == KIND_CURRENCY

    def test_kalgur_augment_is_currency(self):
        assert _cat('Show\n    Class "Augment"\n    BaseType "Idol of "\n') == KIND_CURRENCY
        assert _cat('Show\n    Class "Augment"\n    BaseType "Rune of "\n') == KIND_CURRENCY

    def test_fragment_without_class(self):
        assert _cat('Show\n    BaseType " Rune"\n') == KIND_CURRENCY

    def test_unconditional_goes_to_other(self):
        assert _cat("Show\n    Rarity Unique\n") == KIND_OTHER

    def test_no_base_or_class_other(self):
        assert _cat("Show\n") == KIND_OTHER

    def test_operator_does_not_break_category(self):
        assert _cat('Show\n    BaseType == "Waystone (Tier 1)"\n') == KIND_MAPS
