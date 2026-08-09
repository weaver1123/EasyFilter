"""过滤器定位与导入。

- 我的文档路径：SHGetKnownFolderPath（处理 OneDrive 重定向），回退 USERPROFILE。
- 自动扫描 PoE1/PoE2 两个游戏过滤器目录。
- 版本识别：目录优先，内容特征兜底。
- 首次导入自动备份"导入前原样"（用 state/imported.json 记录，避免重复备份）。
"""

from __future__ import annotations

import ctypes
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import Config
from app.parser import FilterDocument, parse_filter_file

POE1_SUBDIR = "My Games/Path of Exile"
POE2_SUBDIR = "My Games/Path of Exile 2"

# 内容兜底时用于判定 PoE2 的特征指令
_POE2_MARKERS = {
    "SetWaypointBeam", "WaypointAct", "WaypointRegion", "SetWeather",
    "SetCornerText", "SetTownText", "HasTattoo", "HasCruciblePassive",
}

# 版本名
V_POE1 = "PoE1"
V_POE2 = "PoE2"
V_UNKNOWN = "未知"


@dataclass
class FilterFileInfo:
    path: Path
    name: str
    mtime: datetime
    size: int
    version: str  # PoE1 / PoE2

    def describe(self) -> str:
        return (
            f"{self.name}（{self.version}）· "
            f"{self.mtime.strftime('%Y-%m-%d %H:%M')} · "
            f"{self.size} 字节"
        )


class ImportError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# 我的文档路径
# --------------------------------------------------------------------------

def get_documents_folder() -> Path:
    """通过系统 API 获取真实文档路径，规避 OneDrive 重定向。失败回退 USERPROFILE。"""
    try:
        from ctypes import wintypes

        SHGetKnownFolderPath = ctypes.windll.shell32.SHGetKnownFolderPath
        SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(ctypes.c_char * 16),  # 实为 GUID*
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_wchar_p),
        ]
        SHGetKnownFolderPath.restype = wintypes.HRESULT
        # FOLDERID_Documents = {FDD39AD0-238F-46AF-ADB4-6C85480369C1}
        guid = (ctypes.c_char * 16).from_buffer_copy(
            bytes.fromhex("D039DDFD8F2346AFADB46C85480369C1")
        )
        buf = ctypes.c_wchar_p()
        hr = SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(buf))
        if hr == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    base = Path.home() / "Documents"
    if not base.exists():
        profile = Path.home()
        base = profile
    return base


# --------------------------------------------------------------------------
# 目录与扫描
# --------------------------------------------------------------------------

def game_filter_dirs(documents: Path | None = None) -> list[tuple[Path, str]]:
    """返回 [(目录, 版本)]，兼容 PoE1 与 PoE2。"""
    docs = documents or get_documents_folder()
    return [
        (docs / POE2_SUBDIR, V_POE2),
        (docs / POE1_SUBDIR, V_POE1),
    ]


def scan_filters(documents: Path | None = None) -> list[FilterFileInfo]:
    """扫描两个游戏目录下的 .filter 文件，按修改时间倒序。"""
    result: list[FilterFileInfo] = []
    for d, version in game_filter_dirs(documents):
        try:
            if not d.exists():
                continue
            for p in d.glob("*.filter"):
                stat = p.stat()
                result.append(FilterFileInfo(
                    path=p,
                    name=p.name,
                    mtime=datetime.fromtimestamp(stat.st_mtime),
                    size=stat.st_size,
                    version=version,
                ))
        except OSError:
            continue
    result.sort(key=lambda f: f.mtime, reverse=True)
    return result


def has_game_dirs(documents: Path | None = None) -> bool:
    return any(d.exists() for d, _ in game_filter_dirs(documents))


# --------------------------------------------------------------------------
# 版本识别
# --------------------------------------------------------------------------

def detect_version(doc: FilterDocument, directory_version: Optional[str] = None) -> str:
    """目录优先；目录未知时按内容特征兜底；无特征默认 PoE1。"""
    if directory_version in (V_POE1, V_POE2):
        return directory_version
    markers = 0
    for line in doc.lines:
        if line.directive in _POE2_MARKERS:
            markers += 1
    return V_POE2 if markers > 0 else V_POE1


def version_for_path(path: Path) -> str:
    """按文件所在目录判断版本。"""
    parts = [p.lower() for p in path.parts]
    if "path of exile 2" in parts:
        return V_POE2
    if "path of exile" in parts:
        return V_POE1
    return V_UNKNOWN


# --------------------------------------------------------------------------
# 导入
# --------------------------------------------------------------------------

def _imported_index(config: Config) -> set[str]:
    idx_file = config.state_dir / "imported.json"
    try:
        if idx_file.exists():
            data = json.loads(idx_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return set(data)
    except (OSError, ValueError):
        pass
    return set()


def _save_imported_index(config: Config, paths: set[str]) -> None:
    try:
        config.ensure_dirs()
        idx_file = config.state_dir / "imported.json"
        idx_file.write_text(
            json.dumps(sorted(paths), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def import_filter_file(path: Path, config: Config) -> FilterDocument:
    """读取并解析过滤器；首次导入自动创建"导入前原样"备份。

    返回 FilterDocument（含 source_path、编码信息）。解析失败抛出 ImportError。
    """
    path = Path(path)
    if not path.exists():
        raise ImportError(f"文件不存在：{path}")
    try:
        doc = parse_filter_file(path)
    except OSError as exc:
        raise ImportError(f"读取文件失败：{exc}") from exc

    imported = _imported_index(config)
    key = str(path.resolve())
    if key not in imported:
        from app.backup import BackupStore
        store = BackupStore(config)
        store.create_backup(path, note="导入前原样")
        imported.add(key)
        _save_imported_index(config, imported)

    doc.source_path = str(path)
    return doc


def mark_imported(path: Path, config: Config) -> None:
    """记录文件已导入（用于无备份场景仍避免重复标记）。"""
    imported = _imported_index(config)
    imported.add(str(path.resolve()))
    _save_imported_index(config, imported)
