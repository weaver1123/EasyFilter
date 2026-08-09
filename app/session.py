"""会话持久化：异常退出恢复 + 未保存修改保护。

编辑期间把当前文档快照写入 state/autosave.filter 与 session.json。
正常关闭时清除。启动时若检测到 session.json 且标记 dirty，提示玩家恢复。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import Config


@dataclass
class SessionData:
    source_path: str
    saved_at: datetime
    dirty: bool
    text: str
    encoding: str

    def describe(self) -> str:
        return (
            f"上次编辑的文件：{Path(self.source_path).name}\n"
            f"修改时间：{self.saved_at.strftime('%Y-%m-%d %H:%M:%S')}"
        )


def save_session(config: Config, source_path: str, dirty: bool, text: str, encoding: str) -> None:
    config.ensure_dirs()
    auto = config.state_dir / "autosave.filter"
    meta = config.state_dir / "session.json"
    auto.write_text(text, encoding=encoding)
    meta.write_text(json.dumps({
        "source_path": source_path,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "dirty": dirty,
        "encoding": encoding,
    }, ensure_ascii=False), encoding="utf-8")


def clear_session(config: Config) -> None:
    for name in ("autosave.filter", "session.json"):
        try:
            (config.state_dir / name).unlink(missing_ok=True)
        except OSError:
            pass


def load_session(config: Config) -> Optional[SessionData]:
    """返回上次会话；不存在或损坏返回 None（损坏时自动清理）。"""
    auto = config.state_dir / "autosave.filter"
    meta = config.state_dir / "session.json"
    if not (auto.exists() and meta.exists()):
        return None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        text = auto.read_text(encoding=data.get("encoding", "utf-8"))
        return SessionData(
            source_path=data.get("source_path", ""),
            saved_at=datetime.fromisoformat(data["saved_at"]),
            dirty=bool(data.get("dirty", False)),
            text=text,
            encoding=data.get("encoding", "utf-8"),
        )
    except (OSError, ValueError, KeyError):
        clear_session(config)
        return None
