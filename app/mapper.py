"""中英映射：加载本地词表，查询中文名，缺失兜底显示原文。

词表为 `resources/cn_mapping.json`（{类别: {英文: 中文}}）。加载失败给出
中文提示但保持工具其余功能可用。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.paths import resources_dir

UNKNOWN_SUFFIX = "（未知物品）"

_resources_dir = resources_dir()


class CnMapper:
    def __init__(self, data: dict | None = None, source: Path | None = None):
        self._flat: dict[str, str] = {}
        self.source = source
        self.load_error: str | None = None
        if data is not None:
            self._flatten(data)
        else:
            self.load()

    def _flatten(self, data: dict) -> None:
        self._flat.clear()
        for category, items in data.items():
            if isinstance(items, dict):
                for en, cn in items.items():
                    self._flat[en.lower()] = cn

    def load(self) -> None:
        path = self.source or _resources_dir / "cn_mapping.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._flatten(data)
            self.load_error = None
        except (OSError, ValueError) as exc:
            self._flat = {}
            self.load_error = f"中英映射词表加载失败：{exc}"

    @property
    def count(self) -> int:
        return len(self._flat)

    def lookup(self, english: str) -> str | None:
        """按英文名查中文。不区分大小写。"""
        if not english:
            return None
        return self._flat.get(english.lower())

    def display(self, english: str) -> str:
        """返回用于展示的中文名；缺失时显示原文并附未知标记。"""
        cn = self.lookup(english)
        if cn:
            return cn
        return f"{english} {UNKNOWN_SUFFIX}"


def get_mapper() -> CnMapper:
    _mapper = CnMapper()
    return _mapper
