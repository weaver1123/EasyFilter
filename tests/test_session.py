"""会话持久化测试：自动保存 / 恢复 / 清理 / 损坏容错。"""

from __future__ import annotations

import json
from pathlib import Path

from app.config import Config
from app.session import clear_session, load_session, save_session


def _config(tmp_path: Path) -> Config:
    return Config(tmp_path / "data")


def test_save_and_load_roundtrip(tmp_path):
    cfg = _config(tmp_path)
    save_session(cfg, "C:/My/Filters/a.filter", True,
                 "Show\n    BaseType \"X\"\n", "utf-8")
    session = load_session(cfg)
    assert session is not None
    assert session.dirty
    assert "BaseType" in session.text
    assert session.source_path == "C:/My/Filters/a.filter"


def test_clear_removes_files(tmp_path):
    cfg = _config(tmp_path)
    save_session(cfg, "a.filter", True, "text", "utf-8")
    assert load_session(cfg) is not None
    clear_session(cfg)
    assert load_session(cfg) is None
    assert not (cfg.state_dir / "autosave.filter").exists()


def test_no_session_returns_none(tmp_path):
    assert load_session(_config(tmp_path)) is None


def test_corrupt_session_cleared(tmp_path):
    cfg = _config(tmp_path)
    cfg.ensure_dirs()
    (cfg.state_dir / "autosave.filter").write_text("text", encoding="utf-8")
    (cfg.state_dir / "session.json").write_text("{bad json", encoding="utf-8")
    assert load_session(cfg) is None
    assert not (cfg.state_dir / "session.json").exists()


def test_non_dirty_session_preserved(tmp_path):
    cfg = _config(tmp_path)
    save_session(cfg, "b.filter", False, "text", "utf-8")
    session = load_session(cfg)
    assert session is not None and not session.dirty


def test_encoding_preserved(tmp_path):
    cfg = _config(tmp_path)
    save_session(cfg, "c.filter", True, "内容", "gbk")
    session = load_session(cfg)
    assert session is not None
    assert session.encoding == "gbk"
    assert "内容" in session.text
