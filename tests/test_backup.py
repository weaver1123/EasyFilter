"""备份与版本管理单测：命名/清理策略、还原防误还原、损坏备份容错。"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

import pytest

from app.backup import BackupStore, _safe_stem
from app.config import Config


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


def make_file(path: Path, content: str = "Show\n") -> Path:
    path.write_bytes(content.encode("utf-8"))
    return path


class TestNaming:
    def test_name_contains_timestamp_and_seq(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "我的过滤.filter", "Show\n")
        rec = store.create_backup(src, note="导入前原样")
        assert rec.backup_path.name.startswith("我的过滤_")
        assert "_v1.filter" in rec.backup_path.name

    def test_seq_increments(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter")
        r1 = store.create_backup(src)
        r2 = store.create_backup(src)
        assert r1.id != r2.id
        assert int(r2.backup_path.name.split("_v")[1].split(".")[0]) == 2

    def test_metadata_written(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "Hide\n")
        rec = store.create_backup(src, note="全局换色")
        meta = json.loads(rec.meta_path.read_text(encoding="utf-8"))
        assert meta["note"] == "全局换色"
        assert meta["source_name"] == "a.filter"
        assert meta["size"] == len("Hide\n")


class TestListAndPreview:
    def test_list_sorted_desc(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter")
        r1 = store.create_backup(src)
        time.sleep(0.02)
        r2 = store.create_backup(src)
        recs = store.list_backups()
        assert len(recs) == 2
        assert recs[0].id == r2.id
        assert recs[1].id == r1.id

    def test_preview_content(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "Show\n    SetTextColor 1 2 3\n")
        rec = store.create_backup(src)
        assert store.preview(rec) == "Show\n    SetTextColor 1 2 3\n"

    def test_corrupt_backup_skipped(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter")
        store.create_backup(src)
        # 弄坏一个元数据
        bad = config.backups_dir / "zzz.json"
        bad.write_text("{corrupt", encoding="utf-8")
        badf = config.backups_dir / "zzz.filter"
        badf.write_text("x", encoding="utf-8")
        recs = store.list_backups()
        assert len(recs) == 1  # 坏记录被跳过，不影响其余


class TestRestore:
    def test_restore_safe_creates_restore_before_backup(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "Show\n    SetTextColor 1 2 3\n")
        rec = store.create_backup(src, note="版本1")
        # 当前文件被改成别的
        make_file(src, "Hide\n")
        before = store.restore_safe(rec, src)
        assert src.read_bytes() == b"Show\n    SetTextColor 1 2 3\n"
        assert before.note == "还原前（安全还原）"
        # 还原后可再还原回去
        store.restore(before, src)
        assert src.read_bytes() == b"Hide\n"

    def test_restore_missing_target_creates_parent(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "Show\n")
        rec = store.create_backup(src)
        target = tmp_path / "sub" / "b.filter"
        store.restore(rec, target)
        assert target.read_bytes() == b"Show\n"


class TestCleanup:
    def test_keep_count(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "Show\n")
        for _ in range(5):
            store.create_backup(src)
            time.sleep(0.01)
        removed = store.cleanup(max_count=2)
        assert removed == 3
        assert len(store.list_backups()) == 2

    def test_max_mb(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter", "x" * (200 * 1024))
        for _ in range(4):
            store.create_backup(src)
        removed = store.cleanup(max_mb=1)  # 4*200KB=800KB，不足 1MB 不清
        assert removed == 0
        removed = store.cleanup(max_mb=0)  # 上限 0 → 全部清理
        assert removed == 4
        assert store.total_size() == 0

    def test_clear_all(self, config, tmp_path):
        store = BackupStore(config)
        src = make_file(tmp_path / "a.filter")
        store.create_backup(src)
        store.create_backup(src)
        assert store.clear_all() == 2
        assert store.list_backups() == []


class TestSafeStem:
    def test_invalid_chars_replaced(self):
        assert _safe_stem("my:filter*.filter") == "my_filter_"
        assert _safe_stem("我的过滤") == "我的过滤"
