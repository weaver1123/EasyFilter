"""写回安全：原子写回 + 语法自检 + 保存/另存为流程。

流程：备份当前文件 → 序列化 → 语法自检（重新解析确认结构合法）→
写临时文件（同目录）→ os.replace 原子替换。任一步失败不覆盖原文件。

自定义音效在自检前物化：把引用（且本次改动过）的音效文件复制到过滤器
目录 Sounds/；音效区未变化的块原样保留，不参与校验与复制，避免因文件
缺失误拦保存。缺失且无法从音效库补足时抛 WritebackError 拦截保存。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.config import Config
from app.encoding import encode_filter
from app.importer import V_POE2, version_for_path
from app.parser import FilterDocument, parse_filter_text
from app.soundlib import SoundLibrary


class WritebackError(RuntimeError):
    """写回失败（含中文原因）。"""


def build_partial_document(base: FilterDocument, live: FilterDocument,
                           selected: set[int]) -> FilterDocument:
    """按块合成新文档：选中块取 live（当前编辑），其余块取 base（磁盘原样）。

    用于「保存当前规则块」：只把当前修改块写回磁盘，其他块保持磁盘版本不变。
    样式编辑不增删块，因此 base 与 live 的块数量必须一致。
    """
    if len(base.blocks) != len(live.blocks):
        raise WritebackError("块结构不一致，无法局部保存")

    def block_texts(doc: FilterDocument) -> list[str]:
        out = []
        for b in doc.blocks:
            out.append("".join(doc.lines[i].text for i in range(b.start_lineno, b.end_lineno + 1)))
        return out

    preamble = ("" if not base.blocks
                else "".join(base.lines[i].text for i in range(0, base.blocks[0].start_lineno)))
    base_texts = block_texts(base)
    live_texts = block_texts(live)
    parts = [preamble]
    for i in range(len(base_texts)):
        parts.append(live_texts[i] if i in selected else base_texts[i])
    for i in range(len(base_texts), len(live_texts)):
        parts.append(live_texts[i])
    return parse_filter_text("".join(parts), encoding=base.encoding, source_path=base.source_path)


def _syntax_self_check(doc: FilterDocument) -> None:
    """对工具生成输出做自检：重新解析必须成功且块数一致。失败抛 WritebackError。"""
    text = doc.serialize()
    try:
        re_doc = parse_filter_text(text, encoding=doc.encoding)
    except Exception as exc:  # noqa: BLE001
        raise WritebackError("内部自检失败：重新解析出错，已阻止保存") from exc
    if len(re_doc.blocks) != len(doc.blocks):
        raise WritebackError("内部自检失败：块结构不一致，已阻止保存")


def _effective_encoding(doc: FilterDocument, target: Path) -> str:
    """PoE2 过滤器必须以带 BOM 的 UTF-8 保存（游戏加载要求），其余按文档原编码。"""
    if version_for_path(target) == V_POE2:
        return "utf-8-sig"
    return doc.encoding


def atomic_write(target: Path, data: bytes) -> None:
    """写临时文件到目标同目录，成功后 os.replace 原子替换。"""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".easyfilter_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise exc


def _friendly_oserror(exc: OSError, target: Path) -> WritebackError:
    msg = f"保存失败：{exc}"
    return WritebackError(msg)


def _block_sound_lines(doc: FilterDocument, block) -> list[str]:
    """提取某块全部音效指令行的原始文本（含缩进/行尾/注释）。"""
    from app.editor import SOUND_DIRECTIVES

    out: list[str] = []
    for directive in SOUND_DIRECTIVES:
        for ln in doc.style_lines(block, directive):
            out.append(doc.lines[ln].text)
    return out


def _collect_custom_paths(doc: FilterDocument,
                          baseline: FilterDocument | None = None) -> list[str]:
    """收集文档中所有块引用的自定义音效相对路径。

    传入 baseline 时，只收集「音效区与上次保存相比发生变化」的块，
    未改动的音效区原样保留、不做任何校验/复制（避免误报缺失）。
    """
    from app.editor import StyleEditor

    editor = StyleEditor(doc)
    paths: list[str] = []
    for i, block in enumerate(doc.blocks):
        if baseline is not None and i < len(baseline.blocks):
            if _block_sound_lines(doc, block) == _block_sound_lines(baseline, baseline.blocks[i]):
                continue
        s = editor.block_sound(block)
        if s and s.kind == "custom" and s.custom_path:
            if s.custom_path not in paths:
                paths.append(s.custom_path)
    return paths


def materialize_custom_sounds(doc: FilterDocument, target_dir: Path, config: Config,
                              baseline: FilterDocument | None = None) -> list[tuple[str, bool]]:
    """把引用的自定义音效复制到 ``<过滤器目录>/<相对路径>``。

    相对路径须为安全路径（相对且不含 ..）。文件已存在则跳过；
    否则从音效库按文件名补足复制。任一失败抛 WritebackError（中文原因）。
    baseline 非空时跳过音效区未变化的块（见 _collect_custom_paths）。
    返回 [(相对路径, 是否新复制)]。
    """
    paths = _collect_custom_paths(doc, baseline)
    if not paths:
        return []
    target_dir = Path(target_dir)
    library = SoundLibrary(config)
    results: list[tuple[str, bool]] = []
    for rel in paths:
        rel = rel.strip()
        if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise WritebackError(f"自定义音效路径不合法：{rel}")
        target = target_dir / rel
        if target.exists():
            results.append((rel, False))
            continue
        filename = Path(rel).name
        entry = None
        for e in library.list_entries():
            if e.filename == filename:
                entry = e
                break
        if entry is None:
            raise WritebackError(
                f"自定义音效缺失：{rel}（文件不存在且音效库中无此文件，"
                f"请先在音效库导入或放回原文件）"
            )
        src = library.file_for(entry)
        if not src.exists():
            raise WritebackError(f"自定义音效缺失：{rel}（音效库文件已丢失，请重新导入）")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.read_bytes())
        except OSError as exc:
            raise WritebackError(f"自定义音效复制失败：{rel}（{exc}）") from exc
        results.append((rel, True))
    return results


def save_document(doc: FilterDocument, target: Path, config: Config,
                  note: str = "保存前自动备份",
                  baseline: FilterDocument | None = None) -> Path:
    """保存到 target（覆盖或新建）。先备份、再物化音效、再自检、再原子写回。

    baseline 为磁盘上的上次保存版本：音效区未变化的块不参与音效物化，
    原样保留其音效引用，避免因文件缺失而误拦保存。
    """
    from app.backup import BackupStore

    target = Path(target)
    try:
        if target.exists():
            BackupStore(config).create_backup(target, note=note)
        materialize_custom_sounds(doc, target.parent, config, baseline=baseline)
        _syntax_self_check(doc)
        encoding = _effective_encoding(doc, target)
        data = encode_filter(doc.serialize(), encoding)
        atomic_write(target, data)
        BackupStore(config).cleanup(
            max_count=config.settings.get("backup_keep_count"),
            max_mb=config.settings.get("backup_max_mb"),
        )
        doc.source_path = str(target)
        doc.encoding = encoding
    except OSError as exc:
        raise _friendly_oserror(exc, target) from exc
    return target


def save_document_as(doc: FilterDocument, target: Path, config: Config,
                     note: str = "另存前自动备份",
                     baseline: FilterDocument | None = None) -> Path:
    """另存为：目标存在则同样先备份再写回（避免覆盖他人文件）。"""
    return save_document(doc, target, config, note=note, baseline=baseline)
