"""导入体检：语法检测 → 中文结论 → 可撤销的自动修复。

对玩家只呈现中文结论（✅ 可正常使用 / ⚠️ 有 N 处问题）。自动修复对
"已知可修问题"（如指令与参数粘连缺空格）做最小修复，修复经编辑内核
命令栈执行，可一键撤销。复杂问题不自动改，仅提示建议更换过滤器源。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.config import FONT_SIZE_MAX, FONT_SIZE_MIN
from app.editor import LineChange
from app.parser import FilterDocument, strip_newline
from app.styles import parse_color, parse_custom_sound, parse_font_size, parse_map_icon, parse_play_effect, parse_sound

# 常见可修问题：指令与参数粘连缺空格，如 "SetTextColor255 0 0"
_GLUED_RE = re.compile(r"^(\s*)([A-Za-z]+)(\d)")

# 合法且无参数的形式：整行即指令本身
NO_ARG_STYLES = frozenset({
    "SetMapIcon", "SetMinimapIcon", "SetBeam", "SetWaypointBeam",
    "DisableDropSound",
})


@dataclass
class HealthIssue:
    lineno: int
    message: str
    fixable: bool = False


@dataclass
class HealthResult:
    ok: bool
    issues: list[HealthIssue] = field(default_factory=list)

    @property
    def problem_count(self) -> int:
        return len(self.issues)

    def summary(self) -> str:
        if self.ok:
            return "✅ 此过滤器可正常使用"
        return f"⚠️ 有 {self.problem_count} 处问题，可能导致游戏加载失败"


def inspect(doc: FilterDocument) -> HealthResult:
    """对文档做语法体检，返回中文问题列表。"""
    issues: list[HealthIssue] = []

    # 解析器问题（块外内容等）
    for p in doc.issues:
        issues.append(HealthIssue(p.lineno, f"第 {p.lineno + 1} 行：{p.reason}"))

    # 样式行参数合法性
    for block in doc.blocks:
        for ln in block.styles:
            line = doc.lines[ln]
            text = strip_newline(line.text)
            content = text.split("#", 1)[0].strip()
            parts = content.split(None, 1)
            directive = line.directive
            if len(parts) != 2:
                if directive in NO_ARG_STYLES:
                    continue  # 无参数指令（SetMapIcon/SetBeam 等）合法
                issues.append(HealthIssue(ln, f"第 {ln + 1} 行：{directive} 缺少参数"))
                continue
            args = parts[1].strip()
            ok = True
            if directive == "SetFontSize":
                n = parse_font_size(args)
                ok = n is not None and FONT_SIZE_MIN <= n <= FONT_SIZE_MAX
            elif directive in ("SetTextColor", "SetBackgroundColor", "SetBorderColor"):
                ok = parse_color(args) is not None
            elif directive in ("PlayAlertSound", "PlayAlertSoundPositional", "CustomAlertSound"):
                if directive == "CustomAlertSound":
                    ok = parse_custom_sound(args) is not None
                else:
                    s = parse_sound(args)
                    ok = s is not None
            elif directive == "PlayEffect":
                ok = parse_play_effect(args) is not None
            elif directive == "MinimapIcon":
                ok = parse_map_icon(args) is not None
            if not ok:
                issues.append(HealthIssue(ln, f"第 {ln + 1} 行：{directive} 参数不合法"))

    # 指令与参数粘连
    for ln, line in enumerate(doc.lines):
        text = strip_newline(line.text)
        content = text.split("#", 1)[0]
        m = _GLUED_RE.match(content)
        if m and not content.lstrip().startswith("Show") and not content.lstrip().startswith("Hide"):
            issues.append(HealthIssue(ln, f"第 {ln + 1} 行：指令与参数缺少空格", fixable=True))

    issues.sort(key=lambda i: i.lineno)
    return HealthResult(ok=not issues, issues=issues)


def collect_fixes(doc: FilterDocument) -> list[LineChange]:
    """收集对可修问题的行级修复（供编辑内核以可撤销方式应用）。"""
    changes: list[LineChange] = []
    seen: set[int] = set()
    for issue in inspect(doc).issues:
        if not issue.fixable or issue.lineno in seen:
            continue
        seen.add(issue.lineno)
        old = doc.lines[issue.lineno].text
        text = strip_newline(old)
        content = text.split("#", 1)[0]
        m = _GLUED_RE.match(content)
        if m:
            indent, directive, digit = m.group(1), m.group(2), m.group(3)
            new_code = content[: m.start()] + f"{directive} {digit}" + content[m.end():]
            comment = text[len(content):]
            ending = "\r\n" if old.endswith("\r\n") else "\n"
            new = f"{indent}{new_code}{comment}{ending}"
            changes.append(LineChange(issue.lineno, old, new, "replace"))
    return changes


def has_fixable_issues(doc: FilterDocument) -> bool:
    return any(i.fixable for i in inspect(doc).issues)


def complex_problems(doc: FilterDocument) -> list[HealthIssue]:
    """不可自动修复的问题（建议更换过滤器源）。"""
    return [i for i in inspect(doc).issues if not i.fixable]
