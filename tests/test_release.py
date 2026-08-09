"""发布脚本冒烟：打包 zip + SHA256 校验文件格式与内容断言。"""

from __future__ import annotations

import re
import subprocess
import zipfile
from pathlib import Path

from app.config import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "release.ps1"


def _cleanup():
    dist = ROOT / "dist"
    if not dist.exists():
        return
    for p in dist.glob(f"EasyFilter-v*"):
        p.unlink(missing_ok=True)


def test_release_script_builds_zip_and_checksum():
    _cleanup()
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(SCRIPT)],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

        zip_path = ROOT / "dist" / f"EasyFilter-v{APP_VERSION}.zip"
        checksum_path = ROOT / "dist" / f"EasyFilter-v{APP_VERSION}.zip.SHA256"
        assert zip_path.exists(), f"未生成分发包：{zip_path}"
        assert checksum_path.exists(), f"未生成校验文件：{checksum_path}"

        # 校验文件每行：64 位十六进制 + 双空格 + 文件名
        line = checksum_path.read_text(encoding="ascii").strip()
        assert re.fullmatch(r"[0-9a-f]{64}  EasyFilter-v[\d.]+\.zip", line), \
            f"校验文件格式不正确：{line!r}"

        # 包内容：main.py、resources/ 在列，且不含 __pycache__ / .pyc
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
        assert "main.py" in names
        assert any(n.startswith("resources/") for n in names)
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names), \
            "分发包不应包含 __pycache__ 或 .pyc"
    finally:
        _cleanup()
