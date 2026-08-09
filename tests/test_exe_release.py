"""exe 发布脚本冒烟：PyInstaller 打包 + win64 zip + SHA256 校验文件格式断言。"""

from __future__ import annotations

import re
import subprocess
import zipfile
from pathlib import Path

from app.config import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "build_exe.ps1"


def _cleanup():
    dist = ROOT / "dist"
    if not dist.exists():
        return
    for p in dist.glob("EasyFilter-v*-win64.zip*"):
        p.unlink(missing_ok=True)


def test_build_exe_script_produces_zip_and_checksum():
    _cleanup()
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(SCRIPT)],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

        zip_path = ROOT / "dist" / f"EasyFilter-v{APP_VERSION}-win64.zip"
        checksum_path = ROOT / "dist" / f"EasyFilter-v{APP_VERSION}-win64.zip.SHA256"
        assert zip_path.exists(), f"未生成 exe 分发包：{zip_path}"
        assert checksum_path.exists(), f"未生成校验文件：{checksum_path}"

        # 校验文件每行：64 位十六进制 + 双空格 + 文件名
        line = checksum_path.read_text(encoding="ascii").strip()
        assert re.fullmatch(
            r"[0-9a-f]{64}  EasyFilter-v[\d.]+-win64\.zip", line
        ), f"校验文件格式不正确：{line!r}"

        # 包内容：EasyFilter.exe 在顶层、resources 在 _internal，无 __pycache__/./ 前缀
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
        assert "EasyFilter.exe" in names
        assert "_internal/resources/" in names or any(
            n.startswith("_internal/resources/") for n in names
        ), "资源未打进 _internal/resources"
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names), \
            "分发包不应包含 __pycache__ 或 .pyc"
        assert not any(n.startswith("./") for n in names), "zip 条目不应含 ./ 前缀"
    finally:
        _cleanup()
