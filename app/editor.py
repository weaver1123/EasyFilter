"""编辑内核：命令模式 + 撤销/重做，全局/按块样式修改。

所有修改以"整行文本替换"为原子操作，记录受影响行号与改动前后快照，
保证可靠撤销与最小 diff。条件行在数据结构层面不可被本模块触碰。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.config import FONT_SIZE_MAX, FONT_SIZE_MIN, VOLUME_MAX, VOLUME_MIN
from app.parser import FilterBlock, FilterDocument, FilterLine, K_HEADER, K_STYLE
from app.styles import Color, Effect, Sound, build_style_line, parse_color, parse_custom_sound, parse_font_size, parse_map_icon, parse_play_effect, parse_sound

# 可全局替换的样式指令
GLOBAL_DIRECTIVES = (
    "SetTextColor",
    "SetBackgroundColor",
    "SetBorderColor",
    "SetFontSize",
    "PlayAlertSoundPositional",
    "PlayAlertSound",
    "PlayEffect",
    "MinimapIcon",
)

SOUND_DIRECTIVES = ("PlayAlertSoundPositional", "PlayAlertSound", "CustomAlertSound")

# 行尾行内注释
_TRAILING_COMMENT = re.compile(r"(\s+#.*)$")


@dataclass
class LineChange:
    lineno: int
    old: str
    new: str
    op: str = "replace"  # replace | insert | delete
    block_index: Optional[int] = None  # insert/delete 时的归属块


@dataclass
class Command:
    description: str
    changes: list[LineChange]
    block_indices: list[int] = field(default_factory=list)
    # 批量应用（apply_grouped）合并时保留子命令，保证撤销在各自坐标帧内进行
    group: list["Command"] = field(default_factory=list)


def _split_trailing_comment(line: str) -> tuple[str, str]:
    """把样式指令行拆为 (代码部分, 行内注释部分)。注释部分含前导空格，不含行尾符。"""
    body = line.rstrip("\r\n")
    m = _TRAILING_COMMENT.search(body)
    if m:
        return body[: m.start()].rstrip(), m.group(1)
    return body.rstrip(), ""


def _leading_indent(line: str) -> str:
    code = line.lstrip()
    return line[: len(line) - len(code)]


def _line_ending(line: str) -> str:
    """提取行尾符：\\r\\n / \\n / \\r / 空（保留多余 \\r，保证字节级往返）。"""
    return line[len(line.rstrip("\r\n")):]


def _doc_line_ending(editor: "StyleEditor") -> str:
    for line in editor.doc.lines:
        if line.text.endswith("\r\n"):
            return "\r\n"
    return "\n"


class StyleEditor:
    """对 FilterDocument 执行样式编辑，维护撤销/重做栈。"""

    def __init__(self, document: FilterDocument):
        self.doc = document
        self._undo_stack: list[Command] = []
        self._redo_stack: list[Command] = []

    # ---- 状态 -----------------------------------------------------------
    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> Optional[Command]:
        if not self._undo_stack:
            return None
        cmd = self._undo_stack.pop()
        self._apply_command(cmd, reverse=True)
        self._redo_stack.append(cmd)
        return cmd

    def redo(self) -> Optional[Command]:
        if not self._redo_stack:
            return None
        cmd = self._redo_stack.pop()
        self._apply_command(cmd, reverse=False)
        self._undo_stack.append(cmd)
        return cmd

    def apply_raw_changes(self, changes: list[LineChange], description: str = "修复") -> int:
        """应用外部收集的行级修改（如体检自动修复），并入撤销栈。"""
        return self._apply(changes, description)

    def apply_grouped(self, fn, description: str = "批量应用") -> int:
        """执行 fn（内部可多次 push 命令），并把期间产生的命令合并为一个撤销步骤。

        fn 返回总修改行数。失败抛异常时不留半成品命令。
        """
        start = len(self._undo_stack)
        try:
            total = fn()
        except Exception:
            # 回滚已应用的命令
            while len(self._undo_stack) > start:
                self.undo()
            raise
        if len(self._undo_stack) > start:
            cmds = self._undo_stack[start:]
            merged_blocks: list[int] = []
            for c in cmds:
                for bi in c.block_indices:
                    if bi not in merged_blocks:
                        merged_blocks.append(bi)
            self._undo_stack[start:] = [
                Command(
                    description=description,
                    changes=[],
                    block_indices=merged_blocks,
                    group=list(cmds),
                )
            ]
        return total

    def recent_command(self, n: int = 0) -> Optional[Command]:
        if not self._undo_stack:
            return None
        return self._undo_stack[-(n + 1)]

    def clear_history(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()

    # ---- 内部 -----------------------------------------------------------
    def _apply_command(self, cmd: Command, reverse: bool) -> None:
        """应用一个命令（含批量合并的组命令）。组命令按子命令逐个处理。"""
        if cmd.group:
            subs = reversed(cmd.group) if reverse else cmd.group
            for sub in subs:
                self._apply_command(sub, reverse)
            return
        for ch in (reversed(cmd.changes) if reverse else cmd.changes):
            self._apply_single(ch, reverse=reverse)

    def _apply_single(self, ch: LineChange, reverse: bool) -> None:
        if ch.op == "replace":
            target = ch.old if reverse else ch.new
            line = self.doc.lines[ch.lineno]
            line.text = target
            line.kind, line.directive = self.doc._classify(target)
            if line.kind == K_HEADER:
                owner = self.doc.block_of_line(ch.lineno)
                if owner is not None:
                    owner.is_show = line.directive == "Show"
        elif ch.op == "insert":
            if reverse:
                self.doc.delete_line(ch.lineno)
            else:
                self.doc.insert_line(ch.lineno, ch.new, block_index=ch.block_index)
        elif ch.op == "delete":
            if reverse:
                self.doc.insert_line(ch.lineno, ch.old, block_index=ch.block_index)
            else:
                self.doc.delete_line(ch.lineno)

    def _apply(self, changes: list[LineChange], description: str, blocks: list[int] | None = None) -> int:
        if not changes:
            return 0
        # 行号均以命令创建时（本命令未应用前）的坐标为准；插入/删除会推挤后续行号。
        # 按行号从大到小依次应用，保证先处理高行号的修改，低行号的插入/删除不再
        # 扰动已完成的高行号操作（撤销时反向从低到高，行号亦逐次还原）。
        ordered = sorted(changes, key=lambda c: c.lineno, reverse=True)
        for ch in ordered:
            self._apply_single(ch, reverse=False)
        cmd = Command(description=description, changes=ordered, block_indices=blocks or [])
        self._undo_stack.append(cmd)
        self._redo_stack.clear()
        return len(changes)

    def _replace_style_line(self, lineno: int, directive: str, value) -> LineChange:
        old = self.doc.lines[lineno].text
        code, comment = _split_trailing_comment(old)
        indent = _leading_indent(old)
        ending = _line_ending(old) or _doc_line_ending(self)
        new = f"{indent}{build_style_line(directive, value)}{comment}{ending}"
        return LineChange(lineno=lineno, old=old, new=new, op="replace")

    def _insert_style_line(self, block: FilterBlock, directive: str, value) -> LineChange:
        """在块末尾（下一个块头之前/文件结尾）插入一条样式行。"""
        pos = len(self.doc.lines)
        for other in self.doc.blocks:
            if other.index > block.index and other.start_lineno < pos:
                pos = other.start_lineno
        indent = "    "
        if block.styles:
            indent = _leading_indent(self.doc.lines[block.styles[-1]].text) or "    "
        ending = _doc_line_ending(self)
        new = f"{indent}{build_style_line(directive, value)}{ending}"
        return LineChange(lineno=pos, old="", new=new, op="insert", block_index=block.index)

    # ---- 查询当前样式 ---------------------------------------------------
    def block_color(self, block: FilterBlock, directive: str) -> Optional[Color]:
        for ln in self.doc.style_lines(block, directive):
            code = _split_trailing_comment(self.doc.lines[ln].text)[0]
            parts = code.split(None, 1)
            if len(parts) == 2:
                c = parse_color(parts[1])
                if c:
                    return c
        return None

    def block_font_size(self, block: FilterBlock) -> Optional[int]:
        for ln in self.doc.style_lines(block, "SetFontSize"):
            code = _split_trailing_comment(self.doc.lines[ln].text)[0]
            parts = code.split(None, 1)
            if len(parts) == 2:
                n = parse_font_size(parts[1])
                if n is not None:
                    return n
        return None

    def block_sound(self, block: FilterBlock) -> Optional[Sound]:
        for directive in SOUND_DIRECTIVES:
            for ln in self.doc.style_lines(block, directive):
                code = _split_trailing_comment(self.doc.lines[ln].text)[0]
                parts = code.split(None, 1)
                if len(parts) == 2:
                    if directive == "CustomAlertSound":
                        s = parse_custom_sound(parts[1])
                    else:
                        s = parse_sound(parts[1])
                    if s:
                        s.positional = directive == "PlayAlertSoundPositional"
                        return s
        return None

    def block_effect(self, block: FilterBlock) -> Effect:
        """读取块的特效设置：光柱颜色 + 小地图图标（未设置时为 None 字段）。"""
        effect = Effect()
        for ln in self.doc.style_lines(block, "PlayEffect"):
            code = _split_trailing_comment(self.doc.lines[ln].text)[0]
            parts = code.split(None, 1)
            if len(parts) == 2:
                color = parse_play_effect(parts[1])
                if color:
                    effect.play_effect = color
                    break
        for ln in self.doc.style_lines(block, "MinimapIcon"):
            code = _split_trailing_comment(self.doc.lines[ln].text)[0]
            parts = code.split(None, 1)
            if len(parts) == 2:
                icon = parse_map_icon(parts[1])
                if icon:
                    effect.map_icon = icon
                    break
        return effect

    # ---- 全局操作 -------------------------------------------------------
    def set_global(self, directive: str, value) -> int:
        """全局替换指定样式指令。返回被修改的行数。"""
        if directive not in GLOBAL_DIRECTIVES:
            raise ValueError(f"不支持全局替换: {directive}")
        changes: list[LineChange] = []
        blocks: list[int] = []
        for block in self.doc.blocks:
            lines = self.doc.style_lines(block, directive)
            for ln in lines:
                changes.append(self._replace_style_line(ln, directive, value))
            if lines:
                blocks.append(block.index)
        return self._apply(changes, f"全局替换 {directive}", blocks)

    def set_global_sound(self, sound: Sound) -> int:
        """全局统一音效：所有音效指令换成指定音效（内置或自定义），并清理 DisableDropSound。"""
        changes: list[LineChange] = []
        blocks: list[int] = []
        for block in self.doc.blocks:
            found = False
            for directive in SOUND_DIRECTIVES:
                for ln in self.doc.style_lines(block, directive):
                    changes.append(self._replace_style_line(ln, "PlayAlertSoundPositional", sound))
                    found = True
            if found:
                blocks.append(block.index)
        total = self._apply(changes, "全局统一音效", blocks)
        total += self._remove_disable_drop_sound([b.index for b in self.doc.blocks], "全局统一音效清理禁用声")
        return total

    def set_global_custom_sound(self, custom_path: str) -> int:
        """全局统一自定义音效（CustomAlertSound）。"""
        return self.set_global_sound(Sound(id=0, kind="custom", custom_path=custom_path))

    def remove_sound_global(self) -> int:
        """全局去音效：所有音效指令替换为 DisableDropSound。"""
        return self._remove_sound([b.index for b in self.doc.blocks], "全局去音效")

    # ---- 按块操作 -------------------------------------------------------
    def set_blocks(self, block_indices: list[int], directive: str, value) -> int:
        """对若干块设置样式：已有该指令则替换全部，否则在块尾插入一条。"""
        if directive not in GLOBAL_DIRECTIVES:
            raise ValueError(f"不支持的样式指令: {directive}")
        changes: list[LineChange] = []
        touched: list[int] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            lines = self.doc.style_lines(block, directive)
            if lines:
                for ln in lines:
                    changes.append(self._replace_style_line(ln, directive, value))
            else:
                changes.append(self._insert_style_line(block, directive, value))
            touched.append(idx)
        return self._apply(changes, f"按块设置 {directive}", touched)

    def set_blocks_sound(self, block_indices: list[int], sound: Sound) -> int:
        """对若干块统一音效（内置或自定义），并清理 DisableDropSound 冲突行。"""
        changes: list[LineChange] = []
        touched: list[int] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            lines = []
            for directive in ("PlayAlertSoundPositional", "PlayAlertSound", "CustomAlertSound"):
                lines.extend(self.doc.style_lines(block, directive))
            if lines:
                for ln in lines:
                    changes.append(self._replace_style_line(ln, "PlayAlertSoundPositional", sound))
            else:
                changes.append(self._insert_style_line(block, "PlayAlertSoundPositional", sound))
            touched.append(idx)
        total = self._apply(changes, "按块设置音效", touched)
        total += self._remove_disable_drop_sound(block_indices, "按块设置音效清理禁用声")
        return total

    def set_blocks_custom_sound(self, block_indices: list[int], custom_path: str) -> int:
        """对若干块设置自定义音效。"""
        return self.set_blocks_sound(block_indices, Sound(id=0, kind="custom", custom_path=custom_path))

    def remove_style_blocks(self, block_indices: list[int], directive: str) -> int:
        """对若干块删除指定样式指令（如清空字号/颜色），支持撤销。"""
        if directive not in GLOBAL_DIRECTIVES:
            raise ValueError(f"不支持的样式指令: {directive}")
        changes: list[LineChange] = []
        touched: list[int] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            lines = self.doc.style_lines(block, directive)
            for ln in lines:
                changes.append(LineChange(
                    ln, self.doc.lines[ln].text, "", "delete", block.index,
                ))
            if lines:
                touched.append(idx)
        # 删除需从大到小，避免行号错位
        changes.sort(key=lambda c: c.lineno, reverse=True)
        return self._apply(changes, f"按块删除 {directive}", touched)

    def remove_sound_blocks(self, block_indices: list[int]) -> int:
        """对若干块去音效。"""
        return self._remove_sound(block_indices, "按块去音效")

    # ---- 显示/隐藏 ------------------------------------------------------
    def toggle_blocks_visibility(self, block_indices: list[int]) -> int:
        """对若干块切换 Show/Hide 块头，保留缩进、行内注释与行尾符，支持撤销。"""
        changes: list[LineChange] = []
        touched: list[int] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            header = self.doc.lines[block.header_lineno]
            old = header.text
            code, comment = _split_trailing_comment(old)
            indent = _leading_indent(old)
            ending = _line_ending(old) or _doc_line_ending(self)
            directive = "Hide" if block.is_show else "Show"
            new = f"{indent}{directive}{comment}{ending}"
            if new == old:
                continue
            changes.append(LineChange(lineno=block.header_lineno, old=old, new=new, op="replace"))
            touched.append(idx)
        return self._apply(changes, "切换显示/隐藏", touched)

    # ---- 音效清理辅助 ---------------------------------------------------
    def _remove_sound(self, block_indices: list[int], description: str) -> int:
        """把若干块的音效指令改为 DisableDropSound；已有 DisableDropSound 时直接删除音效行。"""
        replace_changes: list[LineChange] = []
        delete_changes: list[LineChange] = []
        touched: list[int] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            lines = []
            for directive in SOUND_DIRECTIVES:
                lines.extend(self.doc.style_lines(block, directive))
            if not lines:
                continue
            touched.append(idx)
            if self.doc.style_lines(block, "DisableDropSound"):
                for ln in lines:
                    delete_changes.append(LineChange(
                        ln, self.doc.lines[ln].text, "", "delete", block.index,
                    ))
            else:
                for ln in lines:
                    old = self.doc.lines[ln].text
                    replace_changes.append(LineChange(
                        ln, old,
                        f"{_leading_indent(old)}DisableDropSound{_split_trailing_comment(old)[1]}"
                        f"{_line_ending(old) or _doc_line_ending(self)}",
                        "replace",
                    ))
        total = 0
        if replace_changes:
            total += self._apply(replace_changes, description, touched)
        if delete_changes:
            delete_changes.sort(key=lambda c: c.lineno, reverse=True)
            total += self._apply(delete_changes, description, touched)
        return total

    def _remove_disable_drop_sound(self, block_indices: list[int], description: str) -> int:
        """删除若干块中残留的 DisableDropSound 行（设置音效后不再冲突）。"""
        changes: list[LineChange] = []
        for idx in block_indices:
            if not (0 <= idx < len(self.doc.blocks)):
                continue
            block = self.doc.blocks[idx]
            for ln in self.doc.style_lines(block, "DisableDropSound"):
                changes.append(LineChange(
                    ln, self.doc.lines[ln].text, "", "delete", block.index,
                ))
        if not changes:
            return 0
        changes.sort(key=lambda c: c.lineno, reverse=True)
        return self._apply(changes, description, block_indices)


def clamp_font_size(size: int) -> int:
    return max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, size))


def clamp_volume(volume: int) -> int:
    return max(VOLUME_MIN, min(VOLUME_MAX, volume))
