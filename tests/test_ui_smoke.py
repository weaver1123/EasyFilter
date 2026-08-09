"""主窗口冒烟测试：加载文档、选择、编辑、撤销，界面状态联动。"""

from __future__ import annotations

import wave
from pathlib import Path

from app.config import Config
from app.mapper import CnMapper
from app.parser import parse_filter_text
from app.soundlib import SoundLibrary
from app.styles import Sound
from ui import texts
from ui.main_window import MainWindow

SAMPLE = """\
Show
    BaseType "Mirror of Kalandra"
    SetTextColor 255 0 0
    SetFontSize 40

Hide
    Class "Map"
    SetBackgroundColor 0 0 0
"""


def _win(tmp_path, qapp):
    cfg = Config(tmp_path / "data")
    win = MainWindow(cfg, CnMapper())
    return win


def _wav(path: Path) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x00" * 2205)
    return path


def test_deploy_custom_sound_auto_copies_to_sounds_folder(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    lib = SoundLibrary(win.config)
    entry, err = lib.add_from_path(_wav(tmp_path / "boom.wav"))
    assert err is None
    win._set_document(parse_filter_text("Show\n    BaseType \"x\"\n", encoding="utf-8"),
                      tmp_path / "filters" / "My.filter")
    out = win._deploy_custom_sound(
        Sound(id=0, kind="custom", custom_path=f"Sounds/{entry.filename}"))
    assert out is not None and out.kind == "custom"
    assert (tmp_path / "filters" / "Sounds" / entry.filename).exists(), \
        "选择自定义音效应自动复制到过滤器目录的 Sounds 文件夹"


def test_main_window_build(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    assert win._actions
    assert texts.TOOLBAR_UNDO in win._actions
    assert texts.TOOLBAR_REDO in win._actions
    assert not win._actions[texts.TOOLBAR_UNDO].isEnabled()
    assert win.editor_view.isHidden()


def test_main_window_open_document(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    win.show()
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._open_document(doc, tmp_path / "My.filter", "未知")
    assert win.doc is doc
    assert not win.dirty
    assert win.editor_view.isVisible()
    # 树已填充
    assert win.rule_tree.topLevelItemCount() >= 1


def test_main_window_select_then_edit_and_undo(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")

    # 选择第一个块
    first_group = win.rule_tree.topLevelItem(0)
    first_group.child(0).setSelected(True)
    indices = win.rule_tree.selected_block_indices()
    assert indices == [0]
    # 编辑面板已加载样式
    assert win.editor_panel.font_widget.value() == 40
    assert win.editor_panel.color_text.color() == (255, 0, 0, 255)

    # 通过编辑内核修改并广播
    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    assert win.dirty
    assert win.windowTitle().startswith("*")
    assert win._actions[texts.TOOLBAR_UNDO].isEnabled()

    # 撤销恢复
    win.undo()
    assert win.editor.block_font_size(win.doc.blocks[0]) == 40
    assert not win.dirty or win.editor.can_redo
    win.redo()
    assert win.editor.block_font_size(win.doc.blocks[0]) == 20


def test_editor_panel_clear_font_removes_directive(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    first_group = win.rule_tree.topLevelItem(0)
    first_group.child(0).setSelected(True)
    assert win.editor_panel.font_widget.value() == 40
    win.editor_panel.font_widget._clear()
    assert win.editor.block_font_size(win.doc.blocks[0]) is None
    assert "SetFontSize" not in win.doc.serialize()
    assert win.editor_panel.font_widget.value() is None


def test_editor_panel_clear_color_removes_directive(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    first_group = win.rule_tree.topLevelItem(0)
    first_group.child(0).setSelected(True)
    assert win.editor_panel.color_text.color() == (255, 0, 0, 255)
    win.editor_panel.color_text._clear()
    assert win.editor.block_color(win.doc.blocks[0], "SetTextColor") is None
    assert "SetTextColor 255 0 0" not in win.doc.serialize()
    assert win.editor_panel.color_text.color() is None


def test_document_change_reloads_tree_preserves_selection(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    # 在块 0 插入新行 → 触发 reload，选中应保留
    win.editor.set_blocks([0], "SetBackgroundColor", (1, 2, 3, 255))
    win._on_document_changed()
    assert win.rule_tree.selected_block_indices() == [0], "文档变化后选中保留"


def test_rule_tree_search_filters_blocks(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    total = sum(win.rule_tree.topLevelItem(gi).childCount() for gi in range(win.rule_tree.topLevelItemCount()))
    assert total >= 2

    def visible_items():
        out = []
        for gi in range(win.rule_tree.topLevelItemCount()):
            group = win.rule_tree.topLevelItem(gi)
            for ci in range(group.childCount()):
                if not group.child(ci).isHidden():
                    out.append(group.child(ci))
        return out

    win.rule_search.setText("卡兰德")
    assert visible_items(), "搜索后应仍有匹配项"
    win.rule_search.setText("不存在的关键词xyz")
    assert not visible_items(), "无匹配时不应显示任何块"
    win.rule_search.setText("")
    assert len(visible_items()) == total, "清空搜索应恢复全部显示"


def test_preview_revert_emits_document_change_reloads_tree(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    win.preview_panel.compare_btn.setChecked(True)
    assert win.preview_panel.revert_btn.isEnabled()
    win.preview_panel._on_revert()
    assert win.editor.block_font_size(win.doc.blocks[0]) == 40
    assert win.rule_tree.selected_block_indices() == [0], "回退后规则树应同步刷新并保留选中"


def test_preview_locate_scrolls_tree(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    win.preview_panel.update_for_selection([1])
    win.preview_panel._on_locate()
    assert win.rule_tree.selected_block_indices() == [1], "预览定位应选中规则树对应块"


def test_main_window_health_check_clean_no_dialog(qapp, tmp_path, monkeypatch):
    win = _win(tmp_path, qapp)
    dialogs = []
    monkeypatch.setattr("ui.main_window.QMessageBox.information",
                        lambda *a, **k: dialogs.append(("info", a)))
    doc = parse_filter_text(SAMPLE, encoding="utf-8")
    win._set_document(doc, tmp_path / "My.filter")
    assert dialogs == [], "干净文档不应弹体检对话框"


def test_save_current_block_partial_commit(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    target = tmp_path / "My.filter"
    win._open_document(parse_filter_text(SAMPLE, encoding="utf-8"), target, "未知")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    # 同时修改两个块
    win.editor.set_blocks([0], "SetFontSize", 20)
    win.editor.set_blocks([1], "SetTextColor", (1, 2, 3, 255))
    win._on_document_changed()
    assert win.dirty

    # 只选中第一个块并局部保存
    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    win.save_current_block()

    text = target.read_text(encoding="utf-8")
    assert "SetFontSize 20" in text, "当前块的改动应写入磁盘"
    assert "SetTextColor 1 2 3" not in text, "其他块的改动不应写入"
    assert win.dirty, "其他块仍与磁盘不同，应保持未保存标记"


def test_save_current_block_clears_dirty_when_only_block_edited(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    target = tmp_path / "My.filter"
    win._open_document(parse_filter_text(SAMPLE, encoding="utf-8"), target, "未知")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    assert win.dirty

    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    win.save_current_block()

    assert not win.dirty, "唯一改动已写入，应不再标记未保存"


def test_revert_current_block_restores_selected_only(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    target = tmp_path / "My.filter"
    win._open_document(parse_filter_text(SAMPLE, encoding="utf-8"), target, "未知")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    win.editor.set_blocks([0], "SetFontSize", 20)
    win.editor.set_blocks([1], "SetTextColor", (1, 2, 3, 255))
    win._on_document_changed()
    assert win.dirty

    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    win.revert_current_block()

    assert win.editor.block_font_size(win.doc.blocks[0]) == 40, "块0 应恢复到上次保存值"
    assert win.editor.block_color(win.doc.blocks[1], "SetTextColor") == (1, 2, 3, 255), \
        "块1 的改动不应被撤销"
    assert win.dirty, "块1 仍与磁盘不同，应保持未保存标记"


def test_revert_current_block_clears_dirty_when_all_edits_reverted(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    target = tmp_path / "My.filter"
    win._open_document(parse_filter_text(SAMPLE, encoding="utf-8"), target, "未知")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    assert win.dirty

    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    win.revert_current_block()

    assert not win.dirty, "全部改动已恢复到保存状态，不应再标记未保存"
    assert not win.editor.can_undo


def test_revert_current_block_no_selection_keeps_doc(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    target = tmp_path / "My.filter"
    win._open_document(parse_filter_text(SAMPLE, encoding="utf-8"), target, "未知")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    before = win.doc.serialize()
    win.revert_current_block()
    assert win.doc.serialize() == before


def test_editor_panel_bottom_buttons_wired(qapp, tmp_path):
    win = _win(tmp_path, qapp)
    panel = win.editor_panel
    # 按钮存在、与信号相连
    assert panel.save_block_btn.text() == texts.SAVE_BLOCK_BTN
    assert panel.revert_block_btn.text() == texts.REVERT_BLOCK_BTN
    assert panel.custom_sound_deploy == win._deploy_custom_sound
    # 初始无选择时禁用
    assert not panel.save_block_btn.isEnabled()
    assert not panel.revert_block_btn.isEnabled()
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"), tmp_path / "My.filter")
    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    assert panel.save_block_btn.isEnabled()
    assert panel.revert_block_btn.isEnabled()


def test_editor_panel_sound_interactions(qapp, tmp_path):
    from app.styles import Sound

    win = _win(tmp_path, qapp)
    doc = parse_filter_text(
        "Show\n    BaseType \"Divine Orb\"\n    DisableDropSound\n"
        "Hide\n    Class \"Map\"\n",
        encoding="utf-8",
    )
    win._set_document(doc, tmp_path / "My.filter")
    panel = win.editor_panel

    # 选中第一个块（无音效，只有 DisableDropSound）→ 面板显示“无音效”
    win.rule_tree.topLevelItem(0).child(0).setSelected(True)
    win._on_selection(win.rule_tree.selected_block_indices())
    sw = panel.sound_widget
    assert sw.sound() is None, "无音效块应显示“无音效”"

    # 给第一个块设置音效（无音效 + DisableDropSound → 应清理 DisableDropSound）
    win.editor.set_blocks_sound([0], Sound(id=2, volume=100))
    win._on_document_changed()
    assert sw.sound() is not None and sw.sound().id == 2
    assert "内置音效 2" in sw.status_label.text()
    assert "DisableDropSound" not in doc.serialize(), "设置音效后不应残留 DisableDropSound"

    # 撤销音效 → 恢复到保存时的原音效（无音效）
    sw.revert_btn.click()
    assert win.editor.block_sound(doc.blocks[0]) is None
    assert sw.sound() is None

    # 清除音效 → 文档写入 DisableDropSound，面板回到“无音效”
    win.editor.set_blocks_sound([0], Sound(id=3, volume=100))
    win._on_document_changed()
    sw.remove_btn.click()
    assert win.editor.block_sound(doc.blocks[0]) is None
    assert doc.serialize().count("DisableDropSound") == 1
    assert sw.sound() is None


class _FakeEvent:
    def __init__(self):
        self.accepted = False
        self.ignored = False

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


def test_unsaved_exit_cancel(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"), tmp_path / "My.filter")
    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    assert win.dirty
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Cancel)
    ev = _FakeEvent()
    win.closeEvent(ev)
    assert ev.ignored, "用户取消时应阻止退出"
    assert ev.accepted is False


def test_unsaved_exit_discard(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    win = _win(tmp_path, qapp)
    win._set_document(parse_filter_text(SAMPLE, encoding="utf-8"), tmp_path / "My.filter")
    win.editor.set_blocks([0], "SetFontSize", 20)
    win._on_document_changed()
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.No)
    ev = _FakeEvent()
    win.closeEvent(ev)
    assert ev.accepted, "选择不保存时应允许退出"
    # 会话被清理，避免下次启动提示恢复
    from app.session import load_session
    assert load_session(win.config) is None
