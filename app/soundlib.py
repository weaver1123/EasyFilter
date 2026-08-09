"""本地音效库：wav/mp3 导入校验、索引与管理。

- 文件以 ``snd_<uuid>.wav`` 形式存于 config.sounds_dir，避免重名覆盖。
- 索引 ``library.json`` 记录条目元数据（名称/时长/大小/来源）。
- 校验使用纯标准库：wav 走 ``wave`` 模块；mp3 跳过 ID3 后按帧同步字
  与 bitrate 估算时长。失败均返回中文原因字符串。
"""

from __future__ import annotations

import json
import re
import struct
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import Config, get_config
from app.paths import resources_dir

# mp3 比特率表（kbps），索引 = 每帧字节/1000 * 8 / 3 的近似（v1 Layer III）
_MP3_BITRATE = [
    0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0,
]
_MP3_SAMPLERATE = [44100, 48000, 32000, 0]

_BUILTIN_SOUND_RE = re.compile(r"内置音效([1-9]|10)")

# 随安装包分发的内置音效（resources/sounds/ 下的 snd_<id>.mp3）
_BUILTIN_BUNDLED: list[tuple[str, str]] = [
    ("内置音效1", "snd_293323cb361e.mp3"),
    ("内置音效2", "snd_e20a05aab174.mp3"),
    ("内置音效3", "snd_bc1c378ffd11.mp3"),
    ("内置音效4", "snd_6494d9f318bf.mp3"),
    ("内置音效5", "snd_e11224e3cf7c.mp3"),
    ("内置音效6", "snd_e8552c2493cf.mp3"),
    ("内置音效7", "snd_bda1ad3f619d.mp3"),
    ("内置音效8", "snd_416b2f6a2b3b.mp3"),
    ("内置音效9", "snd_6ef7a6a8de9b.mp3"),
    ("内置音效10", "snd_7ccc2e49846b.mp3"),
]


def builtin_sound_number(name: str) -> Optional[int]:
    """「内置音效N」(1-10) 返回编号，其它名称返回 None。"""
    m = _BUILTIN_SOUND_RE.fullmatch(name)
    return int(m.group(1)) if m else None


def is_builtin_sound_name(name: str) -> bool:
    return builtin_sound_number(name) is not None


def _format_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{int(seconds * 1000)} 毫秒"
    return f"{seconds:.1f} 秒"


def _format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


@dataclass
class SoundEntry:
    id: str
    name: str
    filename: str
    duration_s: float
    size: int
    source: str = ""

    @property
    def file_path(self) -> Path:
        raise NotImplementedError  # 由 SoundLibrary 提供目录解析

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "filename": self.filename,
            "duration_s": self.duration_s,
            "size": self.size,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SoundEntry":
        return cls(
            id=str(d.get("id", "")),
            name=str(d.get("name", "")),
            filename=str(d.get("filename", "")),
            duration_s=float(d.get("duration_s", 0)),
            size=int(d.get("size", 0)),
            source=str(d.get("source", "")),
        )


# ---- 音频校验 ------------------------------------------------------------

def inspect_wav(path: Path) -> tuple[Optional[float], Optional[str]]:
    """返回 (时长秒, 错误中文信息)。成功时错误为 None。"""
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            if rate <= 0:
                return None, "音频采样率无效"
            return frames / rate, None
    except (wave.Error, OSError, EOFError):
        return None, "WAV 文件无法解析或已损坏"


def _skip_id3(raw: bytes) -> int:
    if len(raw) >= 10 and raw[:3] == b"ID3":
        size = ((raw[6] & 0x7F) << 21) | ((raw[7] & 0x7F) << 14) | (
            (raw[8] & 0x7F) << 7
        ) | (raw[9] & 0x7F)
        return 10 + size
    return 0


def _scan_mp3_frames(raw: bytes) -> tuple[Optional[float], Optional[int]]:
    """返回 (估算时长秒, 采样率)。失败时长返回 None。"""
    start = _skip_id3(raw)
    i = start
    total_frames = 0
    while i + 4 <= len(raw):
        if raw[i] != 0xFF or (raw[i + 1] & 0xE0) != 0xE0:
            i += 1
            continue
        header = struct.unpack(">I", raw[i:i + 4])[0]
        version = (header >> 19) & 0x3
        layer = (header >> 17) & 0x3
        bitrate_idx = (header >> 12) & 0xF
        samplerate_idx = (header >> 10) & 0x3
        padding = (header >> 9) & 0x1
        if version == 1 or layer != 1 or bitrate_idx == 0 or bitrate_idx == 15:
            i += 1
            continue
        bitrate_kbps = _MP3_BITRATE[bitrate_idx]
        samplerate = _MP3_SAMPLERATE[samplerate_idx]
        if not bitrate_kbps or not samplerate:
            i += 1
            continue
        samples = 1152
        frame_len = int(144 * bitrate_kbps * 1000 / samplerate) + padding
        if frame_len <= 0 or i + frame_len > len(raw):
            i += 1
            continue
        total_frames += 1
        i += frame_len
    if total_frames == 0:
        return None, None
    duration = total_frames * samples / 44100
    return duration, None


def inspect_mp3(path: Path) -> tuple[Optional[float], Optional[str]]:
    try:
        raw = path.read_bytes()
    except OSError:
        return None, "无法读取文件"
    if len(raw) < 128:
        return None, "MP3 文件过小或已损坏"
    duration, _ = _scan_mp3_frames(raw)
    if duration is None:
        return None, "MP3 文件中未找到有效音频帧，文件可能已损坏"
    return duration, None


def inspect_audio(path: Path) -> tuple[Optional[float], Optional[str]]:
    """按扩展名分派校验，返回 (时长秒, 错误中文信息)。"""
    ext = path.suffix.lower()
    if ext == ".wav":
        return inspect_wav(path)
    if ext == ".mp3":
        return inspect_mp3(path)
    return None, "仅支持 wav / mp3 格式"


class SoundLibrary:
    """管理音效库目录与索引。"""

    INDEX_NAME = "library.json"

    def __init__(self, config: Config | None = None):
        self.config = config or get_config()
        self.dir = self.config.sounds_dir
        self.index_path = self.dir / self.INDEX_NAME
        self._entries: list[SoundEntry] = []
        self._load()

    # ---- 持久化 ----------------------------------------------------------
    def _load(self) -> None:
        self._entries = []
        try:
            if self.index_path.exists():
                raw = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for item in raw:
                        try:
                            self._entries.append(SoundEntry.from_dict(item))
                        except (TypeError, ValueError):
                            continue
        except (OSError, ValueError):
            self._entries = []
        self._dedupe_builtin()

    def _dedupe_builtin(self) -> None:
        """同一「内置音效N」只保留第一条（历史数据曾出现过重复条目）。"""
        seen: set[str] = set()
        cleaned: list[SoundEntry] = []
        for e in self._entries:
            if is_builtin_sound_name(e.name):
                if e.name in seen:
                    continue
                seen.add(e.name)
            cleaned.append(e)
        if len(cleaned) != len(self._entries):
            self._entries = cleaned
            self._save()

    def _save(self) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.index_path.write_text(
                json.dumps(
                    [e.to_dict() for e in self._entries],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    # ---- 查询 ------------------------------------------------------------
    def list_entries(self) -> list[SoundEntry]:
        return list(self._entries)

    def get(self, sound_id: str) -> Optional[SoundEntry]:
        for e in self._entries:
            if e.id == sound_id:
                return e
        return None

    def file_for(self, entry: SoundEntry) -> Path:
        return self.dir / entry.filename

    def file_by_id(self, sound_id: str) -> Optional[Path]:
        e = self.get(sound_id)
        return self.file_for(e) if e else None

    # ---- 写入 ------------------------------------------------------------
    def add_from_path(self, src: Path, name: str | None = None) -> tuple[SoundEntry, Optional[str]]:
        """导入音效。成功返回 (entry, None)；失败返回 (None, 中文原因)。"""
        src = Path(src)
        if not src.exists():
            return None, "文件不存在"
        duration, err = inspect_audio(src)
        if err:
            return None, err
        size_max_mb = float(self.config.settings.get("sound_size_max_mb") or 0)
        duration_max_s = float(self.config.settings.get("sound_duration_max_s") or 0)
        size = src.stat().st_size
        if size_max_mb > 0 and size > size_max_mb * 1024 * 1024:
            return None, (
                f"文件大小 {_format_size(size)} 超过上限 "
                f"{_format_size(int(size_max_mb * 1024 * 1024))}"
            )
        if duration_max_s > 0 and duration > duration_max_s:
            return None, (
                f"音效时长 {_format_duration(duration)} 超过上限 "
                f"{_format_duration(duration_max_s)}"
            )
        entry_id = uuid.uuid4().hex[:12]
        target = self.dir / f"snd_{entry_id}{src.suffix.lower()}"
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.read_bytes())
        except OSError:
            return None, "无法复制音频文件到音效库"
        display = (name or src.stem).strip() or src.name
        entry = SoundEntry(
            id=entry_id,
            name=display[:60],
            filename=target.name,
            duration_s=duration,
            size=size,
            source=str(src),
        )
        self._entries.append(entry)
        self._save()
        return entry, None

    def remove(self, sound_id: str) -> bool:
        e = self.get(sound_id)
        if not e:
            return False
        try:
            fp = self.file_for(e)
            if fp.exists():
                fp.unlink()
        except OSError:
            pass
        self._entries = [x for x in self._entries if x.id != sound_id]
        self._save()
        return True

    def preview_path(self, sound_id: str) -> Optional[Path]:
        return self.file_by_id(sound_id)


# ---- 内置音效随包分发 ----------------------------------------------------

def bundled_builtin_sounds() -> list[tuple[str, Path]]:
    """返回随安装包分发的内置音效 (名称, 源文件路径) 列表。"""
    base = resources_dir() / "sounds"
    if not base.is_dir():
        return []
    out: list[tuple[str, Path]] = []
    for name, filename in _BUILTIN_BUNDLED:
        p = base / filename
        if p.is_file():
            out.append((name, p))
    return out


def seed_builtin_sounds(config: Config | None = None) -> int:
    """把随包内置音效导入音效库（缺哪个补哪个），返回新增条数。

    首次运行（或用户清空过音效库）后，下拉「内置音效1-10」即可直接用；
    已存在同名条目时跳过，不会覆盖用户数据。
    """
    config = config or get_config()
    if not config.settings.get("builtin_sound_enabled"):
        return 0
    try:
        lib = SoundLibrary(config)
    except OSError:
        return 0
    existing = {e.name for e in lib.list_entries()}
    added = 0
    for name, src in bundled_builtin_sounds():
        if name in existing:
            continue
        entry, err = lib.add_from_path(src, name=name)
        if entry is not None:
            existing.add(name)
            added += 1
    return added
