"""资源定位单测：非冻结下 resources_dir 指向仓库 resources，且三个消费模块加载正常。

冻结（exe）分支由构建后的无头冒烟覆盖（见 tasks 2.2/4.2）。
"""

from __future__ import annotations

from pathlib import Path

from app.grouping import _item_categories
from app.mapper import CnMapper
from app.paths import resources_dir
from app.theme import ThemeLibrary


def test_resources_dir_points_to_repo_resources():
    expected = Path(__file__).resolve().parent.parent / "resources"
    assert resources_dir() == expected
    assert expected.is_dir()


def test_mapper_loads_real_resource():
    m = CnMapper()
    assert m.load_error is None
    assert m.count > 100


def test_grouping_loads_item_categories():
    cats = _item_categories()
    assert isinstance(cats, dict)
    assert len(cats) > 0


def test_theme_builtin_loads():
    library = ThemeLibrary()
    assert len(library.builtin) > 0
