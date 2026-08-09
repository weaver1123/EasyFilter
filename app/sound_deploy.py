"""自定义音效落地：把音效库文件复制到原始音效文件夹并计算相对引用路径。

运行时（游戏）按过滤器文件所在目录解析相对音效路径，因此新添加的自定义
音效必须出现在过滤器目录（或其子目录）内才能被调用。本模块负责把音效库
中的文件复制过去，并算出写入过滤器后应引用的相对路径。
"""

from __future__ import annotations

import os
from pathlib import Path

from app.config import Config
from app.soundlib import SoundLibrary
from app.styles import Sound
from app.writeback import WritebackError


def ensure_custom_sound(config: Config, filter_dir: Path, snd: Sound) -> Sound:
    """校验并物化一条自定义音效引用，返回可安全写回过滤器的 Sound。

    引用路径已存在于过滤器目录时原样返回；否则尝试从音效库按文件名补足
    复制到 ``<过滤器目录>/Sounds`` 并返回新相对路径；两者都不可行时抛
    WritebackError（中文原因），供应用前拦截，避免保存时才失败。
    """
    if snd is None or snd.kind != "custom":
        return snd
    rel = (snd.custom_path or "").strip()
    if not rel:
        raise WritebackError("自定义音效路径为空")
    if Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise WritebackError(f"自定义音效路径不合法：{rel}")
    filter_dir = Path(filter_dir)
    if (filter_dir / rel).is_file():
        return snd
    filename = Path(rel).name
    new_rel, _used = deploy_custom_sound(config, filter_dir, filename, filter_dir / "Sounds")
    return Sound(id=0, kind="custom", custom_path=new_rel)


def deploy_custom_sound(config: Config, filter_dir: Path, filename: str,
                        folder: Path) -> tuple[str, Path]:
    """把音效库中名为 ``filename`` 的文件复制到 ``folder``。

    所选文件夹必须位于过滤器所在目录内（或即为该目录）；否则回退到
    ``<过滤器目录>/Sounds`` 并写入该处。
    返回 (过滤器内相对引用路径, 实际写入目录)。
    """
    lib = SoundLibrary(config)
    entry = None
    for e in lib.list_entries():
        if e.filename == filename:
            entry = e
            break
    if entry is None:
        raise WritebackError(f"自定义音效缺失：{filename}（音效库中无此文件，请先导入）")
    src = lib.file_for(entry)
    if not src.exists():
        raise WritebackError(f"自定义音效缺失：{filename}（音效库文件已丢失，请重新导入）")

    filter_dir = Path(filter_dir)
    folder = Path(folder)
    if _outside(folder, filter_dir):
        folder = filter_dir / "Sounds"
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / filename
    try:
        dst.write_bytes(src.read_bytes())
    except OSError as exc:
        raise WritebackError(f"自定义音效复制失败：{filename}（{exc}）") from exc

    rel = os.path.relpath(str(folder), str(filter_dir))
    rel_path = (Path(rel) / filename).as_posix() if str(rel) != "." else filename
    return rel_path, folder


def _outside(folder: Path, filter_dir: Path) -> bool:
    """folder 是否位于 filter_dir 之外（含跨盘符）。"""
    try:
        rel = os.path.relpath(str(folder), str(filter_dir))
    except ValueError:
        return True
    return ".." in Path(rel).parts or Path(rel).is_absolute()
