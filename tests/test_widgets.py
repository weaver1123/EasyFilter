"""GUI 控件单元测试：字号 / 颜色 / 音效 / 物品卡 / 规则树 / 编辑面板 / 预览面板。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from app.config import BUILTIN_SOUND_IDS, Config
from app.editor import StyleEditor
from app.mapper import CnMapper
from app.parser import parse_filter_text
from app.soundlib import SoundLibrary
from app.styles import Sound
from ui import texts
from widgets.color_widget import ColorWidget, hex_to_rgba, rgba_to_hex
from widgets.effect_widget import EffectWidget
from widgets.font_size_widget import FontSizeWidget
from widgets.item_card import ItemCard
from widgets.sound_widget import SoundWidget
from widgets.tone import synth_wav_bytes

SAMPLE = """\
# 测试过滤器
Show
    BaseType "Mirror of Kalandra"
    SetTextColor 255 0 0
    SetFontSize 40
    PlayAlertSoundPositional 3 100

Hide
    Class "Map"
    SetBackgroundColor 0 0 0

Show
    BaseType "The Doctor"
    SetBorderColor 200 200 200
"""


def _doc():
    return parse_filter_text(SAMPLE, encoding="utf-8")


def _write_sample_wav(path: Path) -> Path:
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x00" * 2205)
    return path


def _mapper() -> CnMapper:
    return CnMapper()


# ---------------------------------------------------------------- 试听合成
def test_synth_wav_is_valid_riff():
    data = synth_wav_bytes(1, 100)
    assert data[:4] == b"RIFF"
    assert data[8:12] == b"WAVE"
    assert len(data) > 44


def test_synth_wav_id_changes_length_and_volume_changes_amplitude():
    small = synth_wav_bytes(1, 100)
    large = synth_wav_bytes(41, 100)
    assert len(small) != len(large)
    loud = synth_wav_bytes(1, 300)
    quiet = synth_wav_bytes(1, 0)
    assert max(abs(int.from_bytes(loud[44:46], "little", signed=True)),
               abs(int.from_bytes(loud[46:48], "little", signed=True))) > \
        max(abs(int.from_bytes(quiet[44:46], "little", signed=True)),
            abs(int.from_bytes(quiet[46:48], "little", signed=True)))


# ---------------------------------------------------------------- 字号控件
def test_font_size_widget_clamps_and_links(qapp):
    from app.config import FONT_SIZE_MAX

    w = FontSizeWidget()
    w.set_value(FONT_SIZE_MAX + 10)
    assert w.value() == FONT_SIZE_MAX
    w.set_value(0)
    assert w.value() == 1
    w.set_value(24)
    assert w.spin.value() == 24
    assert w.slider.value() == 24


def test_font_size_widget_preset_emits(qapp):
    w = FontSizeWidget()
    got = []
    w.valueChanged.connect(got.append)
    w.set_value(40, emit=True)
    assert got == [40]


def test_font_size_widget_clear(qapp):
    w = FontSizeWidget()
    w.set_value(40)
    assert w.value() == 40
    cleared = []
    w.clearRequested.connect(lambda: cleared.append(True))
    w._clear()
    assert cleared == [True]
    assert w.value() is None, "清空后应处于「无字号」状态"
    assert not w.spin.isEnabled()
    got = []
    w.valueChanged.connect(got.append)
    w.set_value(24, emit=True)
    assert w.value() == 24
    assert w.spin.isEnabled()
    assert got == [24]


# ---------------------------------------------------------------- 颜色控件
def test_color_widget_set_and_hex(qapp):
    cw = ColorWidget("文字颜色")
    cw.set_current((255, 0, 128, 255), emit=False)
    assert cw.color() == (255, 0, 128, 255)
    assert cw.hex_input.text() == "#FF0080"


def test_color_widget_clear_emits_none(qapp):
    cw = ColorWidget("文字颜色")
    cw.set_current((255, 0, 0, 255))
    got = []
    cw.colorChanged.connect(got.append)
    cw._clear()
    assert got == [None], "清除颜色应发出 colorChanged(None)"
    assert cw.color() is None
    assert cw.hex_input.text() == ""


def test_hex_roundtrip():
    assert rgba_to_hex((12, 34, 56, 255)) == "#0C2238"
    assert hex_to_rgba("#0C2238") == (12, 34, 56, 255)
    assert hex_to_rgba("0C223880") == (12, 34, 56, 128)
    assert hex_to_rgba("zzz") is None


def test_color_widget_transparent(qapp):
    cw = ColorWidget("背景颜色", allow_transparent=True)
    cw.set_current((0, 0, 0, 255), emit=False)
    cw._pick_transparent(True)
    assert cw.color()[3] == 0


def test_color_widget_preset_emits(qapp):
    cw = ColorWidget("文字颜色")
    got = []
    cw.colorChanged.connect(got.append)
    cw.set_current((200, 100, 255, 255), emit=True)
    assert got == [(200, 100, 255, 255)]


# ---------------------------------------------------------------- 音效控件
def test_sound_widget_set_and_get(qapp):
    sw = SoundWidget()
    sw.set_sound(Sound(id=5, volume=180))
    s = sw.sound()
    assert s.id == 5 and s.volume == 180
    assert "内置音效 5" in sw.status_label.text()


def test_sound_widget_none_state(qapp):
    sw = SoundWidget()
    sw.set_sound(None)
    assert sw.sound() is None
    assert sw.status_label.text() == texts.SOUND_NO_SOUND


def test_sound_widget_buttons_emit_signals(qapp):
    sw = SoundWidget()
    custom = []
    removed = []
    reverted = []
    sw.customRequested.connect(lambda: custom.append(True))
    sw.removeRequested.connect(lambda: removed.append(True))
    sw.revertRequested.connect(lambda: reverted.append(True))
    sw.custom_btn.click()
    sw.remove_btn.click()
    sw.revert_btn.click()
    assert custom and removed and reverted


def test_sound_widget_buttons_labels(qapp):
    sw = SoundWidget()
    assert sw.remove_btn.text() == texts.EDITOR_REMOVE_SOUND
    assert sw.revert_btn.text() == texts.SOUND_REVERT_BTN
    assert sw.custom_btn.text() == texts.SOUND_CUSTOM_BTN
    assert hasattr(sw, "volume_slider"), "内置音效应支持音量滑杆"
    assert hasattr(sw, "builtin_combo"), "内置音效应支持下拉选择"


def test_sound_widget_builtin_combo_emptied(qapp):
    sw = SoundWidget()
    assert not BUILTIN_SOUND_IDS, "内置音效应已全部删除"
    assert sw.builtin_combo.count() == 1, "内置音效下拉应只剩「无音效」"
    assert sw.builtin_combo.currentData() is None
    assert not sw.volume_slider.isEnabled()


def test_sound_widget_volume_slider_disabled_without_builtin(qapp):
    sw = SoundWidget()
    got = []
    sw.builtinRequested.connect(got.append)
    sw.volume_slider.setValue(200)
    assert sw.volume_value.text() == "200"
    assert got == [], "无内置音效可选时不应触发内置音效请求"
    assert sw.sound() is None


def test_sound_widget_custom_state(qapp):
    sw = SoundWidget()
    sw.set_custom(Sound(id=0, kind="custom", custom_path="Sounds/x.wav"))
    assert sw.is_custom()
    assert sw.sound().custom_path == "Sounds/x.wav"
    assert "Sounds/x.wav" in sw.status_label.text()
    sw.set_custom(None)
    assert not sw.is_custom()
    assert sw.sound() is None


def test_sound_widget_preview_writes_tone_file(qapp):
    sw = SoundWidget()
    sw.set_sound(Sound(id=1, volume=100))
    sw.preview()
    p = sw._media_player.source()
    assert p.isLocalFile(), "试听应使用本地 wav 文件"
    written = Path(p.toLocalFile())
    assert written.exists()
    assert written.read_bytes()[:4] == b"RIFF"


def test_sound_widget_preview_custom_resolves_filter_dir(qapp, tmp_path):
    sound_dir = tmp_path / "Sounds"
    sound_dir.mkdir()
    wav = _write_sample_wav(sound_dir / "custom_sound.wav")
    sw = SoundWidget(config=Config(data_dir=tmp_path / "data"))
    sw.set_filter_dir(tmp_path)
    sw.set_custom(Sound(id=0, kind="custom", custom_path="Sounds/custom_sound.wav"))
    sw.preview()
    p = sw._media_player.source()
    assert p.isLocalFile()
    assert Path(p.toLocalFile()) == wav, "应优先播放过滤器目录中的原始音频文件"


def test_sound_widget_preview_custom_falls_back_to_library(qapp, tmp_path):
    cfg = Config(data_dir=tmp_path / "data")
    lib = SoundLibrary(cfg)
    entry, err = lib.add_from_path(_write_sample_wav(tmp_path / "lib_sound.wav"))
    assert err is None
    sw = SoundWidget(config=cfg)
    sw.set_custom(Sound(id=0, kind="custom", custom_path=f"Sounds/{entry.filename}"))
    sw.preview()
    p = sw._media_player.source()
    assert p.isLocalFile()
    assert Path(p.toLocalFile()).exists(), "库中无过滤器目录文件时回退到音效库"


def test_sound_widget_preview_custom_resolves_basename_in_filter_dir(qapp, tmp_path):
    wav = _write_sample_wav(tmp_path / "custom_sound.wav")
    sw = SoundWidget(config=Config(data_dir=tmp_path / "data"))
    sw.set_filter_dir(tmp_path)
    sw.set_custom(Sound(id=0, kind="custom", custom_path="Sounds/custom_sound.wav"))
    sw.preview()
    p = sw._media_player.source()
    assert p.isLocalFile()
    assert Path(p.toLocalFile()) == wav, "Sounds 子目录缺失时回退到过滤器目录同名的文件"


def test_sound_widget_preview_custom_resolves_original_folder(qapp, tmp_path):
    original_dir = tmp_path / "original_sounds"
    original_dir.mkdir()
    wav = _write_sample_wav(original_dir / "custom_sound.wav")
    cfg = Config(data_dir=tmp_path / "data")
    cfg.settings.set("custom_sound_folder", str(original_dir))
    sw = SoundWidget(config=cfg)
    sw.set_filter_dir(tmp_path)
    sw.set_custom(Sound(id=0, kind="custom", custom_path="Sounds/custom_sound.wav"))
    sw.preview()
    p = sw._media_player.source()
    assert p.isLocalFile()
    assert Path(p.toLocalFile()) == wav, "应回退到原始音效文件夹中的同名文件"


# ---------------------------------------------------------------- 物品卡
def test_item_card_set_and_render(qapp):
    card = ItemCard()
    card.set_card("崇高石", (255, 215, 0, 255), 32,
                  bg_color=(40, 40, 40, 255), border_color=(255, 255, 255, 255))
    pix = card.grab()
    assert not pix.isNull()


def test_item_card_beam_render(qapp):
    card = ItemCard()
    card.set_card("崇高石", (255, 215, 0, 255), 32, beam_color=(255, 70, 70, 255))
    pix = card.grab()
    assert not pix.isNull()


# ---------------------------------------------------------------- 特效控件
def test_effect_widget_defaults_none(qapp):
    w = EffectWidget()
    assert w.beam() is None
    assert w.icon() is None


def test_effect_widget_set_effect_and_get(qapp):
    from app.styles import Effect, MapIcon

    w = EffectWidget()
    w.set_effect(Effect(play_effect="Red", map_icon=MapIcon(size=1, color="Pink", shape="Star")))
    assert w.beam() == "Red"
    assert w.icon() == MapIcon(size=1, color="Pink", shape="Star")
    assert "Pink" in w.icon_status.text()


def test_effect_widget_beam_pick_emits(qapp):
    w = EffectWidget()
    got = []
    w.beamChanged.connect(got.append)
    w._pick_beam("Orange")
    assert got == ["Orange"]
    assert w.beam() == "Orange"
    w._pick_beam(None)
    assert got == ["Orange", None]
    assert w.beam() is None


def test_effect_widget_icon_combo_emits(qapp):
    from app.styles import MapIcon

    w = EffectWidget()
    got = []
    w.iconChanged.connect(got.append)
    w.size_combo.setCurrentIndex(2)  # 大小 1
    assert got and got[-1] == MapIcon(size=1, color=w.color_combo.currentData(),
                                      shape=w.shape_combo.currentData())
    w.size_combo.setCurrentIndex(0)  # 无
    assert got[-1] is None


def test_effect_widget_icon_none_button(qapp):
    w = EffectWidget()
    got = []
    w.iconChanged.connect(got.append)
    w.size_combo.setCurrentIndex(3)
    got.clear()
    w._pick_icon_none()
    assert got == [None]
    assert w.icon() is None


# ---------------------------------------------------------------- 规则树
def test_rule_tree_populates_and_selects(qapp):
    from ui.rule_tree import RuleTree

    tree = RuleTree()
    got = []
    tree.blocksSelected.connect(got.append)
    tree.set_document(_doc(), _mapper())
    assert tree.topLevelItemCount() >= 1
    total = 0
    for gi in range(tree.topLevelItemCount()):
        total += tree.topLevelItem(gi).childCount()
    assert total == 3
    # 全选后取回块序号
    for gi in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(gi)
        for ci in range(group.childCount()):
            group.child(ci).setSelected(True)
    assert tree.selected_block_indices() == [0, 1, 2]
    assert got, "选择变化应发出 blocksSelected"


def test_categorize_groups(qapp):
    from app.grouping import KIND_CURRENCY, KIND_DIVINATION, KIND_MAPS, categorize

    mapper = _mapper()
    doc = _doc()
    assert categorize(doc, doc.blocks[0], mapper) == KIND_CURRENCY  # Mirror of Kalandra
    assert categorize(doc, doc.blocks[1], mapper) == KIND_MAPS  # Class "Map"
    assert categorize(doc, doc.blocks[2], mapper) == KIND_DIVINATION  # The Doctor


def test_rule_tree_single_column_and_groups(qapp):
    from ui.rule_tree import RuleTree

    doc = _doc()
    tree = RuleTree()
    tree.set_document(doc, _mapper())
    assert tree.columnCount() == 1
    assert tree.isHeaderHidden()
    first = tree.topLevelItem(0).child(0)
    assert first.data(0, Qt.ItemDataRole.UserRole) == 0
    bg = first.parent().background(0).color()
    assert bg.name().lower() == "#d0d0d0", "分组标签应有灰色底色"


def test_rule_tree_reload_preserves_selection_and_scrolls(qapp):
    from ui.rule_tree import RuleTree

    tree = RuleTree()
    tree.set_document(_doc(), _mapper())
    item = tree.topLevelItem(0).child(0)
    item.setSelected(True)
    assert tree.selected_block_indices() == [0]
    tree.reload()
    assert tree.selected_block_indices() == [0], "reload 后应保留选中"


def test_rule_tree_scroll_to_block(qapp):
    from ui.rule_tree import RuleTree

    tree = RuleTree()
    tree.set_document(_doc(), _mapper())
    got = []
    tree.blocksSelected.connect(got.append)
    tree.scroll_to_block(2)
    assert tree.selected_block_indices() == [2]
    assert tree.currentItem() is not None
    assert tree.currentItem().data(0, Qt.ItemDataRole.UserRole) == 2
    assert got, "scroll_to_block 应发出选中信号"


# ---------------------------------------------------------------- 编辑面板
def test_editor_panel_loads_selection(qapp):
    from ui.editor_panel import EditorPanel

    panel = EditorPanel(StyleEditor(_doc()), _mapper())
    panel.set_selection([0])
    assert panel.font_widget.value() == 40
    assert panel.color_text.color() == (255, 0, 0, 255)
    # 无选中时复位
    panel.set_selection([])


def test_editor_panel_effect_loads_and_applies(qapp):
    from ui.editor_panel import EditorPanel

    editor = StyleEditor(parse_filter_text(
        "Show\n    BaseType \"Divine Orb\"\n    PlayEffect Red\n    MinimapIcon 0 Red Star\n"))
    panel = EditorPanel(editor, _mapper())
    panel.set_selection([0])
    assert panel.effect_widget.beam() == "Red"
    assert panel.effect_widget.icon() is not None
    # 修改光柱颜色 → 编辑器写回
    panel._on_beam("Orange")
    assert "PlayEffect Orange" in editor.doc.serialize()
    panel._on_beam(None)
    assert "PlayEffect" not in editor.doc.serialize()


def test_editor_panel_section_titles(qapp):
    from PyQt6.QtWidgets import QLabel

    from ui.editor_panel import EditorPanel

    panel = EditorPanel(StyleEditor(_doc()), _mapper())
    layout = panel.layout()
    titles = []
    for i in range(layout.count()):
        frame = layout.itemAt(i).widget()
        if frame is None:
            continue
        for j in range(frame.layout().count()):
            w = frame.layout().itemAt(j).widget()
            if isinstance(w, QLabel) and "font-weight: bold" in w.styleSheet():
                titles.append(w.text())
    for expected in (texts.EDITOR_FONT_SIZE, texts.EDITOR_TEXT_COLOR,
                     texts.EDITOR_BG_COLOR, texts.EDITOR_BORDER_COLOR,
                     texts.EDITOR_SOUND, texts.EDITOR_EFFECT):
        assert expected in titles, f"功能块缺少醒目名称：{expected}"


# ---------------------------------------------------------------- 预览面板
def test_preview_panel_renders_cards(qapp):
    from ui.preview_panel import PreviewPanel

    panel = PreviewPanel(StyleEditor(_doc()), _mapper())
    panel.update_for_selection([0])
    assert panel.cards_layout.count() >= 1


def test_preview_panel_beam_from_play_effect(qapp):
    from app.styles import Effect
    from ui.preview_panel import PreviewPanel

    editor = StyleEditor(parse_filter_text(
        "Show\n    BaseType \"Divine Orb\"\n    PlayEffect Red\n"))
    panel = PreviewPanel(editor, _mapper())
    panel.update_for_selection([0])
    editor.set_blocks([0], "PlayEffect", "Orange")
    state = panel._card_state(0, "示例")
    assert state["beam"] == (255, 155, 45, 255)


def test_preview_panel_shows_conditions(qapp):
    from ui.preview_panel import PreviewPanel

    panel = PreviewPanel(StyleEditor(_doc()), _mapper())
    panel.update_for_selection([0])
    assert panel.cond_list.count() >= 1
    assert panel.cond_list.isVisibleTo(panel)
    panel.update_for_selection([])
    assert panel.cond_list.count() == 0


def test_preview_panel_compare_and_revert(qapp):
    from ui.preview_panel import PreviewPanel

    editor = StyleEditor(_doc())
    panel = PreviewPanel(editor, _mapper())
    panel.update_for_selection([0])
    editor.set_blocks([0], "SetFontSize", 20)
    panel.compare_btn.setChecked(True)
    assert panel.revert_btn.isEnabled()
    panel._on_revert()
    assert editor.block_font_size(editor.doc.blocks[0]) == 40
    assert panel.compare_btn.isChecked() is False


def test_preview_panel_line_label_and_locate(qapp):
    from ui.preview_panel import PreviewPanel

    doc = _doc()
    panel = PreviewPanel(StyleEditor(doc), _mapper())
    panel.update_for_selection([0])
    assert str(doc.blocks[0].header_lineno + 1) in panel.line_label.text()
    assert panel.locate_btn.isEnabled()
    got = []
    panel.locateRequested.connect(got.append)
    panel._on_locate()
    assert got == [0]
    panel.update_for_selection([0, 1])
    assert not panel.locate_btn.isEnabled(), "多选时不应定位单个块"
