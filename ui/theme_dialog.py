"""主题对话框：主题库列表 + 详情预览 + 应用/保存当前风格/重命名/删除/导入导出。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.grouping import KINDS
from app.intent import StyleIntent
from app.sound_deploy import ensure_custom_sound
from app.theme import Theme, ThemeLibrary, apply_theme, plan_theme, theme_from_dict, theme_to_dict
from app.writeback import WritebackError
from ui import texts
from widgets.color_widget import rgba_to_hex

_SLOT_LABELS = {
    "currency": texts.TREE_GROUP_CURRENCY,
    "maps": texts.TREE_GROUP_MAPS,
    "divination": texts.TREE_GROUP_DIVINATION,
    "equipment": texts.TREE_GROUP_EQUIPMENT,
    "gems": texts.TREE_GROUP_GEMS,
    "other": texts.TREE_GROUP_OTHER,
}


def _slot_label(kind: str) -> str:
    return _SLOT_LABELS.get(kind, kind)


def _color_text(c) -> str:
    r, g, b, a = c
    hexs = rgba_to_hex(c)
    return f"{hexs}（{r},{g},{b},{a}）" if a < 255 else f"{hexs}"


def _sound_text(sound) -> str:
    if sound.kind == "custom":
        return f"自定义：{sound.custom_path}"
    vol = f"，音量 {sound.volume}" if sound.has_volume and sound.volume else ""
    return f"内置 {sound.id}{vol}"


def _effect_text(effect) -> str:
    parts = []
    if effect.play_effect is not None:
        parts.append(f"{effect.play_effect}色光柱")
    if effect.map_icon is not None:
        parts.append(f"小地图图标 {effect.map_icon.to_text()}")
    return "；".join(parts)


def describe_intent(intent: StyleIntent) -> list[str]:
    """把槽位意图渲染为中文描述行。"""
    out = []
    if intent.text_color is not None:
        out.append(f"文字颜色：{_color_text(intent.text_color)}")
    if intent.bg_color is not None:
        out.append(f"背景颜色：{_color_text(intent.bg_color)}")
    if intent.border_color is not None:
        out.append(f"边框颜色：{_color_text(intent.border_color)}")
    if intent.font_size is not None:
        out.append(f"字体大小：{intent.font_size}")
    if intent.sound is not None:
        out.append(f"音效：{_sound_text(intent.sound)}")
    if intent.effect is not None:
        out.append(f"特效：{_effect_text(intent.effect)}")
    return out


def _consensus_intent(editor, blocks) -> StyleIntent:
    """取一块槽位内所有块的统一风格（值一致才设置，否则留空）。"""
    intent = StyleIntent()
    fields = {
        "text_color": ("SetTextColor", editor.block_color),
        "bg_color": ("SetBackgroundColor", editor.block_color),
        "border_color": ("SetBorderColor", editor.block_color),
        "font_size": ("SetFontSize", editor.block_font_size),
        "sound": ("sound", editor.block_sound),
        "effect": ("effect", editor.block_effect),
    }
    for field, (directive, getter) in fields.items():
        values = []
        for block in blocks:
            if directive in ("sound", "effect"):
                values.append(getter(block))
            else:
                values.append(getter(block, directive))
        present = [v for v in values if v is not None]
        if present and all(present[0] == v for v in present):
            if field == "effect":
                eff = present[0]
                if eff.play_effect is None and eff.map_icon is None:
                    continue
            setattr(intent, field, present[0])
    return intent


class ThemeDialog(QDialog):
    """主题库管理对话框。"""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.library = ThemeLibrary(window.config)
        self.setWindowTitle(texts.THEME_TITLE)
        self.resize(760, 460)
        self._build_ui()
        self._reload()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda *_a: self._show_detail())

        label = QLabel(texts.THEME_LIST_LABEL)
        left_box = QVBoxLayout()
        left_box.addWidget(label)
        left_box.addWidget(self.list, 1)

        btn_row = QHBoxLayout()
        self.apply_btn = QPushButton(texts.THEME_BTN_APPLY)
        self.apply_btn.clicked.connect(self._apply)
        self.save_btn = QPushButton(texts.THEME_BTN_SAVE)
        self.save_btn.clicked.connect(self._save_current)
        btn_row.addWidget(self.apply_btn)
        btn_row.addWidget(self.save_btn)

        row2 = QHBoxLayout()
        self.rename_btn = QPushButton(texts.THEME_BTN_RENAME)
        self.rename_btn.clicked.connect(self._rename)
        self.delete_btn = QPushButton(texts.THEME_BTN_DELETE)
        self.delete_btn.clicked.connect(self._delete)
        self.import_btn = QPushButton(texts.THEME_BTN_IMPORT)
        self.import_btn.clicked.connect(self._do_import)
        self.export_btn = QPushButton(texts.THEME_BTN_EXPORT)
        self.export_btn.clicked.connect(self._do_export)
        row2.addWidget(self.rename_btn)
        row2.addWidget(self.delete_btn)
        row2.addStretch(1)
        row2.addWidget(self.import_btn)
        row2.addWidget(self.export_btn)

        left_box.addLayout(btn_row)
        left_box.addLayout(row2)

        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        right_box = QVBoxLayout()
        right_box.addWidget(QLabel(texts.THEME_DETAIL_LABEL))
        right_box.addWidget(self.detail, 1)

        close_btn = QPushButton(texts.THEME_BTN_CLOSE)
        close_btn.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        middle = QHBoxLayout()
        middle.addLayout(left_box, 2)
        middle.addLayout(right_box, 3)
        layout.addLayout(middle, 1)
        layout.addWidget(close_btn, 0, alignment=Qt.AlignmentFlag.AlignRight)

    # ------------------------------------------------------------------ 数据
    def _reload(self):
        self.list.clear()
        self._themes = self.library.list_themes()
        for theme in self._themes:
            item = QListWidgetItem(theme.name + ("  [内置]" if self.library.is_builtin(theme.name) else ""))
            item.setData(256, theme.name)
            self.list.addItem(item)
        if self._themes:
            self.list.setCurrentRow(0)

    def _current_theme(self):
        item = self.list.currentItem()
        if item is None:
            return None
        return self.library.get(item.data(256))

    def _show_detail(self):
        theme = self._current_theme()
        self.detail.clear()
        if theme is None:
            return
        lines = [f"主题：{theme.name}", f"作者：{theme.author or '-'}", f"说明：{theme.description or '-'}", ""]
        has = False
        for kind in KINDS:
            intent = theme.slot(kind)
            if intent.is_empty():
                continue
            lines.append(f"【{_slot_label(kind)}】")
            lines.extend("  " + s for s in describe_intent(intent))
            has = True
        if not theme.global_intent.is_empty():
            lines.append(f"【{texts.THEME_GLOBAL_LABEL}】")
            lines.extend("  " + s for s in describe_intent(theme.global_intent))
            has = True
        if not has:
            lines.append("（此主题没有绑定任何槽位样式）")
        self.detail.setPlainText("\n".join(lines))

    # ------------------------------------------------------------------ 动作
    def _apply(self):
        if self.window.doc is None:
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_NO_DOC)
            return
        theme = self._current_theme()
        if theme is None:
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_NO_SELECT)
            return
        try:
            plan = plan_theme(self.window.doc, theme, self.window.mapper)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_APPLY_ERROR.format(reason=exc))
            return
        hit = sum(len(v) for v in plan.per_slot.values())
        ret = QMessageBox.question(
            self, texts.THEME_TITLE,
            texts.THEME_APPLY_TEMPLATE.format(name=theme.name, hit=hit, miss=plan.unmatched),
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        filter_dir = self.window.current_path.parent if self.window.current_path else None
        try:
            result = apply_theme(self.window.editor, theme, self.window.mapper,
                                 config=self.window.config, filter_dir=filter_dir)
        except WritebackError as exc:
            QMessageBox.warning(self, texts.THEME_TITLE,
                                texts.THEME_APPLY_ERROR.format(reason=exc))
            return
        self.window._on_document_changed()
        QMessageBox.information(
            self, texts.THEME_TITLE,
            texts.THEME_APPLIED_TEMPLATE.format(
                name=theme.name, lines=result.applied_lines,
                blocks=result.affected_blocks, miss=result.unmatched),
        )

    def _save_current(self):
        if self.window.doc is None:
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_NO_DOC)
            return
        from app.theme import resolve_slots

        slots = resolve_slots(self.window.doc, self.window.mapper)
        theme = Theme(name="新建主题")
        any_style = False
        for kind in KINDS:
            blocks = [self.window.doc.blocks[i] for i in slots.get(kind, [])]
            if not blocks:
                continue
            intent = _consensus_intent(self.window.editor, blocks)
            if not intent.is_empty():
                theme.slots[kind] = intent
                any_style = True
        if not any_style:
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_SAVE_EMPTY)
            return
        if self.window.current_path is not None:
            filter_dir = self.window.current_path.parent
            for intent in theme.slots.values():
                if intent.sound is None or intent.sound.kind != "custom":
                    continue
                try:
                    ensure_custom_sound(self.window.config, filter_dir, intent.sound)
                except WritebackError as exc:
                    QMessageBox.warning(self, texts.THEME_TITLE,
                                        texts.THEME_INVALID.format(reason=exc))
                    return
        name, ok = QInputDialog.getText(self, texts.THEME_TITLE, texts.THEME_SAVE_PROMPT,
                                        text=theme.name)
        if not ok or not name.strip():
            return
        theme.name = name.strip()
        try:
            self.library.save(theme)
        except OSError as exc:
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_INVALID.format(reason=exc))
            return
        self._reload()
        QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_SAVED.format(name=theme.name))

    def _rename(self):
        theme = self._current_theme()
        if theme is None:
            return
        if self.library.is_builtin(theme.name):
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_BUILTIN_RO)
            return
        new_name, ok = QInputDialog.getText(self, texts.THEME_TITLE, texts.THEME_RENAME_PROMPT,
                                            text=theme.name)
        if not ok or not new_name.strip() or new_name.strip() == theme.name:
            return
        if not self.library.rename(theme.name, new_name.strip()):
            return
        self._reload()
        QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_RENAMED)

    def _delete(self):
        theme = self._current_theme()
        if theme is None:
            return
        if self.library.is_builtin(theme.name):
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_BUILTIN_RO)
            return
        ret = QMessageBox.question(self, texts.THEME_TITLE,
                                   texts.THEME_DELETE_CONFIRM.format(name=theme.name))
        if ret != QMessageBox.StandardButton.Yes:
            return
        if self.library.remove(theme.name):
            self._reload()
            QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_DELETED)

    def _do_import(self):
        path, _ = QFileDialog.getOpenFileName(self, texts.THEME_TITLE, "", texts.THEME_IMPORT_FILTER)
        if not path:
            return
        try:
            import json

            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_INVALID.format(reason=exc))
            return
        theme, err = theme_from_dict(data)
        if theme is None:
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_INVALID.format(reason=err))
            return
        try:
            self.library.save(theme)
        except OSError as exc:
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_INVALID.format(reason=exc))
            return
        self._reload()
        QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_SAVED.format(name=theme.name))

    def _do_export(self):
        theme = self._current_theme()
        if theme is None:
            return
        start = f"{theme.name}.json"
        path, _ = QFileDialog.getSaveFileName(self, texts.THEME_TITLE, start, texts.THEME_EXPORT_FILTER)
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".json")
        import json

        try:
            target.write_text(json.dumps(theme_to_dict(theme), ensure_ascii=False, indent=2),
                              encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, texts.THEME_TITLE, texts.THEME_INVALID.format(reason=exc))
            return
        QMessageBox.information(self, texts.THEME_TITLE, texts.THEME_EXPORTED.format(path=target))


def manage_themes(window) -> None:
    dialog = ThemeDialog(window)
    dialog.exec()