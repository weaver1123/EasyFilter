"""统一资源定位：兼容源码与 PyInstaller 冻结两种运行方式。

源码运行：resources 位于仓库根（本项目根 / resources）。
冻结运行（exe）：--add-data 将 resources 打进 sys._MEIPASS（onedir 下即
_internal/），故按 sys.frozen 分支返回。
"""

from __future__ import annotations

import sys
from pathlib import Path


def resources_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "resources"
    return Path(__file__).resolve().parent.parent / "resources"
