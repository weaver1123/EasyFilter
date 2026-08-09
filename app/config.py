"""全局配置：路径、可配置项、加载与保存。

工具数据目录默认位于 %LOCALAPPDATA%\\EasyFilter，可被环境变量
EASYFILTER_DATA_DIR 覆盖（供测试使用）。备份/日志目录默认在数据目录下，
均可通过设置面板修改。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "EasyFilter"
APP_VERSION = "0.1.1"

DEFAULT_SETTINGS: dict = {
    "backup_keep_count": 20,          # 保留最近 N 份备份
    "backup_max_mb": 200,             # 备份总量上限 MB
    "sound_size_max_mb": 5,           # 自定义音效大小上限
    "sound_duration_max_s": 30,       # 自定义音效时长上限
    "builtin_sound_enabled": True,    # 内置音效库启用
    "default_export_dir": "",         # 默认导出目录（空=询问）
    "custom_sound_folder": "",        # 原始音效文件夹（自定义音效落地目录，空=询问）
    "backups_dir": "",                # 自定义备份目录（空=数据目录下 backups）
}

# 过滤器语法常量（本工具内统一口径）
# PoE2 允许 1-255；文子等社区过滤器用 70（如魔镜/辛格拉发辫行），
# 此前上限 60 会导致导入时报「SetFontSize 参数不合法」。
FONT_SIZE_MIN = 1
FONT_SIZE_MAX = 100
SOUND_ID_MIN = 1
SOUND_ID_MAX = 50
VOLUME_MIN = 0
VOLUME_MAX = 300
# 游戏内置音效 ID（PlayAlertSound 1-50）下拉默认清空；下拉中的「内置音效1-10」
# 来自随包分发的音效库（resources/sounds，首次运行自动导入，见 app.soundlib）。
BUILTIN_SOUND_IDS: tuple[int, ...] = ()


@dataclass
class Settings:
    data: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))

    def get(self, key: str):
        return self.data.get(key, DEFAULT_SETTINGS.get(key))

    def set(self, key: str, value) -> None:
        self.data[key] = value


def default_data_dir() -> Path:
    env = os.environ.get("EASYFILTER_DATA_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_NAME


class Config:
    """集中管理数据目录、备份目录、日志目录与设置项。"""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or default_data_dir()
        self.settings_file = self.data_dir / "settings.json"
        self.settings = Settings()
        self._load_settings()

    # ---- 目录 -----------------------------------------------------------
    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def backups_dir(self) -> Path:
        custom = self.settings.get("backups_dir")
        if custom:
            return Path(custom)
        return self.data_dir / "backups"

    @property
    def state_dir(self) -> Path:
        return self.data_dir / "state"

    @property
    def sounds_dir(self) -> Path:
        return self.data_dir / "sounds"

    @property
    def themes_dir(self) -> Path:
        return self.data_dir / "themes"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.logs_dir, self.backups_dir, self.state_dir,
                  self.sounds_dir, self.themes_dir):
            try:
                p.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    # ---- 设置持久化 ------------------------------------------------------
    def _load_settings(self) -> None:
        try:
            if self.settings_file.exists():
                raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged = dict(DEFAULT_SETTINGS)
                    merged.update(raw)
                    self.settings = Settings(merged)
        except (OSError, ValueError):
            self.settings = Settings()

    def save_settings(self) -> None:
        try:
            self.ensure_dirs()
            self.settings_file.write_text(
                json.dumps(self.settings.data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


_default_config: Config | None = None


def get_config() -> Config:
    global _default_config
    if _default_config is None:
        _default_config = Config()
    return _default_config


def set_config(config: Config) -> None:
    """供测试注入自定义配置。"""
    global _default_config
    _default_config = config
