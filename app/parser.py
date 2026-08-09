""".filter 解析器：逐行块切分 + 行分类，字节级往返保真。

设计要点：
- 每行以"含行尾符的原文"保存（只按 \\n 切分，保留 \\r），序列化时 join 即可
  原样还原，未修改时输出与原文件逐字节一致。
- 行分类：块头(Show/Hide) / 条件(只读) / 样式(可编辑) / 注释 / 空行 / 未知(透传)。
- 条件与样式用指令白名单区分，白名单之外的指令一律归为"未知"透传。
- 解析容错：块外非注释内容记录为问题，其余继续解析，不崩溃。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

# --------------------------------------------------------------------------
# 指令白名单
# --------------------------------------------------------------------------

# 条件指令（只读，玩家不可编辑）
CONDITION_DIRECTIVES = frozenset({
    "BaseType", "Class", "Rarity", "ItemLevel", "AreaLevel", "DropLevel",
    "SocketGroup", "LinkedSockets", "Sockets", "Height", "Width",
    "Identified", "Corrupted", "Mirrored", "ElderItem", "ShaperItem",
    "ShapedItem", "HasInfluence", "StackSize", "GemLevel", "Quality",
    "MapTier", "MapRegion", "HasExplicitMod", "HasEnchantMod",
    "AnyEnchantment", "HasSearingExarchImplicit", "HasEaterOfWorldsImplicit",
    "HasCruciblePassive", "HasTattoo", "HasMatchingBaseType",
    "WaypointAct", "WaypointRegion", "HasEldritchImplicit", "Influence",
})

# 样式指令（可编辑）
STYLE_DIRECTIVES = frozenset({
    "SetTextColor", "SetBackgroundColor", "SetBorderColor", "SetFontSize",
    "PlayAlertSound", "PlayAlertSoundPositional", "CustomAlertSound",
    "DisableDropSound", "SetMapIcon", "SetMinimapIcon", "SetBeam",
    "SetCornerText", "SetTownText", "SetWaypointBeam", "SetTextFont",
    "SetLightRadius", "SetWeather", "PlayEffect", "MinimapIcon",
})

# 已知但不可编辑的指令（透传，如 Continue）
PASSTHROUGH_DIRECTIVES = frozenset({"Continue"})

BLOCK_HEADERS = frozenset({"Show", "Hide"})

# 行类型
K_HEADER = "header"
K_CONDITION = "condition"
K_STYLE = "style"
K_COMMENT = "comment"
K_BLANK = "blank"
K_UNKNOWN = "unknown"
K_PASSTHROUGH = "passthrough"
K_PREAMBLE = "preamble"  # 块外内容


def split_lines(text: str) -> list[str]:
    """按 \\n 切分行并保留行尾符（保留 \\r），保证 join 后逐字节还原。"""
    parts = text.split("\n")
    lines = []
    for i, p in enumerate(parts):
        if i < len(parts) - 1:
            lines.append(p + "\n")
        else:
            lines.append(p)
    return lines


def strip_newline(line: str) -> str:
    if line.endswith("\n"):
        return line[:-1]
    return line


# 条件行比较运算符：BaseType == "X" / Rarity = Unique / Class != "Y"
_STRIP_OPERATOR = re.compile(r"^\s*(?:==|!=|<=|>=|<>|<|>|=)\s*")


def directive_of(line_text: str) -> Optional[str]:
    """取行首 token 作为指令名（忽略行尾注释 `#` 前的空格）。"""
    content = strip_newline(line_text).strip()
    if not content:
        return None
    # 遇到行内注释 `#` 截断（过滤器语法中 # 起注释）
    if "#" in content:
        content = content.split("#", 1)[0].strip()
    if not content:
        return None
    return content.split(None, 1)[0]


@dataclass
class FilterLine:
    text: str            # 原文（含行尾符）
    lineno: int          # 从 0 起
    kind: str            # 行类型
    directive: Optional[str] = None
    block: Optional[int] = None  # 所属块序号（块外为 None）


@dataclass
class FilterBlock:
    index: int
    is_show: bool
    header_lineno: int
    start_lineno: int
    end_lineno: int
    conditions: list[int] = field(default_factory=list)
    styles: list[int] = field(default_factory=list)
    passthrough: list[int] = field(default_factory=list)

    @property
    def kind_label(self) -> str:
        return "显示" if self.is_show else "隐藏"


@dataclass
class ParseIssue:
    lineno: int
    reason: str
    text: str


class FilterDocument:
    """解析产物。编辑操作直接替换 lines[*].text，序列化即写回。"""

    def __init__(self, text: str, encoding: str = "utf-8", source_path: str = ""):
        self.encoding = encoding
        self.source_path = source_path
        self.lines: list[FilterLine] = []
        self.blocks: list[FilterBlock] = []
        self.issues: list[ParseIssue] = []
        self._parse(text)

    # ---- 解析 -----------------------------------------------------------
    def _parse(self, text: str) -> None:
        raw_lines = split_lines(text)
        self.lines = []
        self.blocks = []
        self.issues = []
        current: Optional[FilterBlock] = None

        for i, raw in enumerate(raw_lines):
            kind, directive = self._classify(raw)
            line = FilterLine(
                text=raw, lineno=i, kind=kind, directive=directive,
                block=current.index if current is not None else None,
            )
            self.lines.append(line)

            if kind == K_HEADER:
                current = FilterBlock(
                    index=len(self.blocks),
                    is_show=directive == "Show",
                    header_lineno=i,
                    start_lineno=i,
                    end_lineno=i,
                )
                self.blocks.append(current)
                continue

            if current is None:
                if kind in (K_COMMENT, K_BLANK):
                    continue
                line.kind = K_PREAMBLE
                self.issues.append(
                    ParseIssue(i, "块外内容（第一个 Show/Hide 之前）", strip_newline(raw))
                )
                continue

            if kind == K_CONDITION:
                current.conditions.append(i)
            elif kind == K_STYLE:
                current.styles.append(i)
            elif kind in (K_COMMENT, K_BLANK):
                current.passthrough.append(i)
            elif kind == K_PASSTHROUGH:
                current.passthrough.append(i)
            else:  # K_UNKNOWN
                current.passthrough.append(i)
            current.end_lineno = i

    def _classify(self, raw: str) -> tuple[str, Optional[str]]:
        content = strip_newline(raw)
        stripped = content.strip()
        if not stripped:
            return K_BLANK, None
        if stripped.startswith("#"):
            return K_COMMENT, None
        directive = directive_of(raw)
        if directive is None:
            return K_UNKNOWN, None
        if directive in BLOCK_HEADERS:
            return K_HEADER, directive
        if directive in STYLE_DIRECTIVES:
            return K_STYLE, directive
        if directive in CONDITION_DIRECTIVES:
            return K_CONDITION, directive
        if directive in PASSTHROUGH_DIRECTIVES:
            return K_PASSTHROUGH, directive
        return K_UNKNOWN, directive

    # ---- 查询 -----------------------------------------------------------
    def block_of_line(self, lineno: int) -> Optional[FilterBlock]:
        for b in self.blocks:
            if b.start_lineno <= lineno <= b.end_lineno:
                return b
        return None

    def style_lines(self, block: FilterBlock, directive: str) -> list[int]:
        return [
            ln for ln in block.styles
            if self.lines[ln].directive == directive
        ]

    def condition_items(self, block: FilterBlock) -> list[tuple[str, str]]:
        """返回该块的条件列表 [(指令, 参数)]，参数剥离比较运算符（==/!=/等）。"""
        items = []
        for ln in block.conditions:
            text = strip_newline(self.lines[ln].text)
            content = text.split("#", 1)[0].strip()
            parts = content.split(None, 1)
            if len(parts) == 2:
                value = parts[1].strip()
                # 剥离 BaseType == "X" / Rarity = Unique 等比较运算符，只留参数本体
                value = _STRIP_OPERATOR.sub("", value)
                items.append((parts[0], value))
            elif len(parts) == 1:
                items.append((parts[0], ""))
        return items

    # ---- 行级编辑（供编辑器内核使用） -----------------------------------
    def insert_line(self, index: int, text: str, block_index: Optional[int] = None) -> None:
        """在 index 位置插入一行（含行尾符），并重排后续行号与块引用。

        block_index 指定新行归属的块（编辑器只插入样式行）：该块的
        end_lineno 与 styles 引用一并更新。
        """
        kind, directive = self._classify(text)
        line = FilterLine(text=text, lineno=index, kind=kind, directive=directive,
                          block=block_index)
        self.lines.insert(index, line)
        for i in range(index + 1, len(self.lines)):
            self.lines[i].lineno = i
        for block in self.blocks:
            block.start_lineno = _shift(block.start_lineno, index)
            block.end_lineno = _shift(block.end_lineno, index)
            block.header_lineno = _shift(block.header_lineno, index)
            block.conditions = [_shift(v, index) for v in block.conditions]
            block.styles = [_shift(v, index) for v in block.styles]
            block.passthrough = [_shift(v, index) for v in block.passthrough]
        if block_index is not None and 0 <= block_index < len(self.blocks):
            block = self.blocks[block_index]
            if block.end_lineno < index:
                block.end_lineno = index
            if index not in block.styles:
                block.styles.append(index)
                block.styles.sort()

    def delete_line(self, index: int) -> None:
        """删除 index 位置的行，并重排后续行号与块引用。"""
        owner = self.lines[index].block if 0 <= index < len(self.lines) else None
        self.lines.pop(index)
        for i in range(index, len(self.lines)):
            self.lines[i].lineno = i
        for block in self.blocks:
            block.start_lineno = _unshift(block.start_lineno, index)
            block.end_lineno = _unshift(block.end_lineno, index)
            block.header_lineno = _unshift(block.header_lineno, index)
            block.conditions = [_unshift(v, index) for v in block.conditions if v != index]
            block.styles = [_unshift(v, index) for v in block.styles if v != index]
            block.passthrough = [_unshift(v, index) for v in block.passthrough if v != index]
        if owner is not None and 0 <= owner < len(self.blocks):
            block = self.blocks[owner]
            refs = [block.header_lineno] + block.conditions + block.styles + block.passthrough
            block.end_lineno = max(refs) if refs else block.header_lineno

    # ---- 序列化 ---------------------------------------------------------
    def serialize(self) -> str:
        return "".join(ln.text for ln in self.lines)

    def serialize_bytes(self) -> bytes:
        from app.encoding import encode_filter
        return encode_filter(self.serialize(), self.encoding)


def parse_filter_text(text: str, encoding: str = "utf-8", source_path: str = "") -> FilterDocument:
    return FilterDocument(text, encoding=encoding, source_path=source_path)


def _shift(value: int, index: int) -> int:
    return value + 1 if value >= index else value


def _unshift(value: int, index: int) -> int:
    return value - 1 if value > index else value


def parse_filter_file(path) -> FilterDocument:
    """读取并解析文件。内部使用编码探测，永不因解码失败崩溃。"""
    from app.encoding import read_filter_file
    text, enc, _raw = read_filter_file(path)
    return parse_filter_text(text, encoding=enc, source_path=str(path))
