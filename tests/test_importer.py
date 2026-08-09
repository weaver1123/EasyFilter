"""文件导入与定位单测：目录扫描、文档路径、版本识别、首次备份。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Config
from app.importer import (
    V_POE1,
    V_POE2,
    FilterFileInfo,
    ImportError,
    detect_version,
    game_filter_dirs,
    has_game_dirs,
    import_filter_file,
    scan_filters,
    version_for_path,
)
from app.parser import parse_filter_text


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


@pytest.fixture
def fake_docs(tmp_path):
    """模拟 OneDrive 重定向后的文档目录。"""
    docs = tmp_path / "onedrive" / "Documents"
    poe1 = docs / "My Games" / "Path of Exile"
    poe2 = docs / "My Games" / "Path of Exile 2"
    poe1.mkdir(parents=True, exist_ok=True)
    poe2.mkdir(parents=True, exist_ok=True)
    (poe1 / "filter1.filter").write_text("Show\n    BaseType \"Divine Orb\"\n", encoding="utf-8")
    (poe2 / "filter2.filter").write_text("Show\n    SetWaypointBeam 1 2 3\n", encoding="utf-8")
    (poe1 / "readme.txt").write_text("no", encoding="utf-8")
    return docs


class TestScan:
    def test_game_filter_dirs_uses_documents(self, fake_docs):
        dirs = game_filter_dirs(fake_docs)
        assert len(dirs) == 2
        versions = {v for _, v in dirs}
        assert versions == {V_POE1, V_POE2}

    def test_scan_filters_lists_only_filter(self, fake_docs):
        items = scan_filters(fake_docs)
        names = {f.name for f in items}
        assert names == {"filter1.filter", "filter2.filter"}
        for f in items:
            assert isinstance(f, FilterFileInfo)
            assert f.size > 0

    def test_version_tags(self, fake_docs):
        by_name = {f.name: f.version for f in scan_filters(fake_docs)}
        assert by_name["filter1.filter"] == V_POE1
        assert by_name["filter2.filter"] == V_POE2

    def test_missing_dirs(self, tmp_path):
        assert scan_filters(tmp_path / "nope") == []
        assert has_game_dirs(tmp_path / "nope") is False

    def test_has_game_dirs(self, fake_docs):
        assert has_game_dirs(fake_docs) is True


class TestVersionDetect:
    def test_directory_wins(self):
        doc = parse_filter_text("Show\n")
        assert detect_version(doc, V_POE2) == V_POE2
        assert detect_version(doc, V_POE1) == V_POE1

    def test_content_fallback_poe2(self):
        doc = parse_filter_text("Show\n    SetWaypointBeam 1 2 3\n")
        assert detect_version(doc) == V_POE2

    def test_content_fallback_poe1_default(self):
        doc = parse_filter_text("Show\n    SetTextColor 1 2 3\n")
        assert detect_version(doc) == V_POE1

    def test_version_for_path(self):
        assert version_for_path(Path("C:/docs/My Games/Path of Exile 2/a.filter")) == V_POE2
        assert version_for_path(Path("C:/docs/My Games/Path of Exile/b.filter")) == V_POE1
        assert version_for_path(Path("C:/tmp/a.filter")) == "未知"


class TestImport:
    def test_first_import_creates_backup(self, config, tmp_path):
        src = tmp_path / "我的过滤.filter"
        src.write_text("Show\n    BaseType \"Divine Orb\"\n", encoding="utf-8")
        doc = import_filter_file(src, config)
        assert doc.source_path == str(src)
        backups = config.backups_dir.glob("*.filter")
        files = list(backups)
        assert len(files) == 1
        assert files[0].read_bytes() == src.read_bytes()

    def test_second_import_no_duplicate_backup(self, config, tmp_path):
        src = tmp_path / "a.filter"
        src.write_text("Show\n", encoding="utf-8")
        import_filter_file(src, config)
        import_filter_file(src, config)
        backups = list(config.backups_dir.glob("*.filter"))
        assert len(backups) == 1

    def test_import_missing_file(self, config, tmp_path):
        with pytest.raises(ImportError):
            import_filter_file(tmp_path / "nope.filter", config)

    def test_import_corrupt_file_no_crash(self, config, tmp_path):
        src = tmp_path / "broken.filter"
        src.write_bytes(b"\xff\xfe\x00\x01 corrupt")
        doc = import_filter_file(src, config)
        assert doc is not None
        assert doc.source_path == str(src)
