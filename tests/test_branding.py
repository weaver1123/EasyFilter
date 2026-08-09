"""品牌与官方分发（v4）：版本单一来源、标题栏、关于对话框、日志首行。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import APP_VERSION, Config
from app.logging_util import setup_logging
from app.mapper import CnMapper
from app.parser import parse_filter_text
from ui import texts
from ui.about_dialog import AboutDialog
from ui.main_window import MainWindow

SAMPLE = """\
Show
    BaseType "Mirror of Kalandra"
    SetTextColor 255 0 0

Hide
    Class "Map"
"""


def _win(tmp_path, qapp):
    cfg = Config(tmp_path / "data")
    return MainWindow(cfg, CnMapper())


# ------------------------------------------------------------------ 版本单一来源


def test_version_label_derived_from_config():
    assert texts.APP_VERSION_LABEL == f"v{APP_VERSION}"


def test_no_hardcoded_version_outside_config():
    root = Path(__file__).resolve().parent.parent
    for rel in ("ui/texts.py", "ui/main_window.py", "ui/about_dialog.py",
                "app/logging_util.py"):
        src = (root / rel).read_text(encoding="utf-8")
        assert "0.1.0" not in src, f"{rel} 不应硬编码版本号（应派生自 app.config.APP_VERSION）"


def test_about_template_has_version_placeholder():
    assert "{version}" in texts.ABOUT_TEMPLATE
    assert "v0.1.0" not in texts.ABOUT_TEMPLATE


# ------------------------------------------------------------------ 标题栏


def test_title_no_document(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    assert win.windowTitle() == f"EasyFilter v{APP_VERSION}"


def test_title_with_document(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"),
                      tmp_path / "My.filter")
    assert win.windowTitle() == f"My.filter - EasyFilter v{APP_VERSION}"


def test_title_dirty_marker(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"),
                      tmp_path / "My.filter")
    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    assert win.dirty
    assert win.windowTitle().startswith("*")


def test_title_follows_version_change(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("ui.main_window.APP_VERSION", "9.9.9")
    win = _win(tmp_path, qapp)
    assert win.windowTitle() == "EasyFilter v9.9.9"
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"),
                      tmp_path / "My.filter")
    assert win.windowTitle() == f"My.filter - EasyFilter v9.9.9"


# ------------------------------------------------------------------ 关于对话框


def test_about_dialog_declarations(qapp):
    dlg = AboutDialog()
    text = dlg.about_text()
    assert f"版本：v{APP_VERSION}" in text
    for keyword in ("非官方", "纯本地", "禁止", "官方渠道", "更新指引"):
        assert keyword in text, f"关于文本缺少声明：{keyword}"
    assert texts.OFFICIAL_CHANNEL in text
    assert texts.ANTI_REPACK_TEXT in text


def test_about_dialog_follows_version_change(qapp, monkeypatch):
    monkeypatch.setattr("ui.about_dialog.APP_VERSION", "9.9.9")
    dlg = AboutDialog()
    assert "版本：v9.9.9" in dlg.about_text()


def test_main_window_about_button_wired(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    assert texts.ABOUT_BTN in win._actions


# ------------------------------------------------------------------ 日志首行


def test_log_boot_header_has_version(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("app.logging_util._configured", False)
    logs = tmp_path / "logs"
    setup_logging(logs)
    content = (logs / "app.log").read_text(encoding="utf-8")
    assert f"EasyFilter v{APP_VERSION} 启动" in content
