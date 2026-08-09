"""备份与版本管理（本地目录快照）。

备份文件存于 config.backups_dir，命名含时间戳与序号：
  {源文件名}_{YYYYMMDD_HHMMSS}_v{seq}.filter
每个备份带 .json 元数据（时间 / 操作说明 / 大小 / 源文件名）。

还原走"安全还原"：还原前自动生成一条"还原前"备份，防止误还原。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import Config
from app.encoding import decode_filter


@dataclass
class BackupRecord:
    id: str
    time: datetime
    note: str
    size: int
    source_name: str
    backup_path: Path
    meta_path: Path


def _safe_stem(name: str) -> str:
    stem = Path(name).stem
    # 去除路径分隔符等不安全字符，保留中文/空格
    for ch in ('/', '\\', ':', '*', '?', '"', '<', '>', '|'):
        stem = stem.replace(ch, '_')
    return stem or "filter"


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


class BackupStore:
    def __init__(self, config: Config):
        self.config = config
        self.dir = Path(config.backups_dir)

    def ensure(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)

    # ---- 创建 -----------------------------------------------------------
    def create_backup(self, source: Path, note: str = "") -> BackupRecord:
        """把源文件复制为一条备份。源不存在或读取失败抛 OSError。"""
        self.ensure()
        source = Path(source)
        raw = source.read_bytes()
        stem = _safe_stem(source.name)
        ts = _timestamp()
        seq = self._next_seq(stem, ts)
        backup_path = self.dir / f"{stem}_{ts}_v{seq}.filter"
        meta_path = self.dir / f"{stem}_{ts}_v{seq}.json"
        backup_path.write_bytes(raw)
        record = BackupRecord(
            id=f"{stem}_{ts}_v{seq}",
            time=datetime.now(),
            note=note,
            size=len(raw),
            source_name=source.name,
            backup_path=backup_path,
            meta_path=meta_path,
        )
        self._write_meta(record)
        return record

    def _next_seq(self, stem: str, ts: str) -> int:
        best = 0
        prefix = f"{stem}_{ts}_v"
        for p in self.dir.glob(f"{stem}_{ts}_v*.filter"):
            try:
                n = int(p.stem[len(prefix):])
                best = max(best, n)
            except ValueError:
                continue
        return best + 1

    def _write_meta(self, record: BackupRecord) -> None:
        meta = {
            "time": record.time.isoformat(timespec="microseconds"),
            "note": record.note,
            "size": record.size,
            "source_name": record.source_name,
        }
        record.meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    # ---- 查询 -----------------------------------------------------------
    def list_backups(self) -> list[BackupRecord]:
        """按时间倒序返回全部备份（损坏的跳过）。"""
        records: list[BackupRecord] = []
        for meta in sorted(self.dir.glob("*.json")):
            rec = self._read_meta(meta)
            if rec is not None:
                records.append(rec)
        records.sort(key=lambda r: (r.time, r.id), reverse=True)
        return records

    def _read_meta(self, meta_path: Path) -> Optional[BackupRecord]:
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            backup_path = meta_path.with_suffix(".filter")
            if not backup_path.exists():
                return None
            return BackupRecord(
                id=meta_path.stem,
                time=datetime.fromisoformat(data["time"]),
                note=data.get("note", ""),
                size=data.get("size", 0),
                source_name=data.get("source_name", backup_path.name),
                backup_path=backup_path,
                meta_path=meta_path,
            )
        except (OSError, ValueError, KeyError):
            return None

    def get(self, record_id: str) -> Optional[BackupRecord]:
        for rec in self.list_backups():
            if rec.id == record_id:
                return rec
        return None

    def total_size(self) -> int:
        return sum(r.size for r in self.list_backups())

    # ---- 预览 / 还原 ----------------------------------------------------
    def preview(self, record: BackupRecord) -> str:
        raw = record.backup_path.read_bytes()
        text, _enc = decode_filter(raw)
        return text

    def restore(self, record: BackupRecord, target: Path) -> None:
        """把备份内容写回 target（直接覆盖）。"""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = record.backup_path.read_bytes()
        target.write_bytes(raw)

    def restore_safe(self, record: BackupRecord, target: Path) -> BackupRecord:
        """安全还原：先备份当前目标为"还原前"，再把备份写回。"""
        target = Path(target)
        before = self.create_backup(target, note="还原前（安全还原）")
        self.restore(record, target)
        return before

    # ---- 空间管理 -------------------------------------------------------
    def cleanup(self, max_count: Optional[int] = None, max_mb: Optional[int] = None) -> int:
        """删除最旧备份直至满足数量/总量上限。返回删除条数。"""
        removed = 0
        records = self.list_backups()
        records.sort(key=lambda r: (r.time, r.id))
        while max_count is not None and len(records) > max_count:
            self._delete(records.pop(0))
            removed += 1
        while max_mb is not None and sum(r.size for r in records) > max_mb * 1024 * 1024:
            self._delete(records.pop(0))
            removed += 1
        return removed

    def clear_all(self) -> int:
        """清空全部备份。返回删除条数。"""
        records = self.list_backups()
        for rec in records:
            self._delete(rec)
        return len(records)

    def _delete(self, record: BackupRecord) -> None:
        for p in (record.backup_path, record.meta_path):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
