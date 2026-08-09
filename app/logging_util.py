"""本地日志：关键操作 + 错误堆栈，体积上限自动轮转。

日志文件位于 config.logs_dir 下的 app.log。日志大小达到上限后按编号
轮转保留（app.log.1, app.log.2, ...）。exe 无控制台窗口（windowed 冻结）
时 sys.stderr 为 None，跳过控制台 handler。
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

from app.config import APP_VERSION

LOG_MAX_BYTES = 1 * 1024 * 1024  # 单文件 1MB
LOG_BACKUP_COUNT = 3

_configured = False


def setup_logging(logs_dir: Path) -> logging.Logger:
    """初始化根日志：控制台 + 滚动文件。重复调用只配置一次。"""
    global _configured
    logger = logging.getLogger("easyfilter")
    if _configured:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        logger.addHandler(stream)

    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            logs_dir / "app.log",
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        fh.setFormatter(formatter)
        logger.addHandler(fh)
    except OSError:
        pass

    _configured = True
    logger.info("EasyFilter v%s 启动，日志目录：%s", APP_VERSION, logs_dir)
    return logger


def get_logger(name: str) -> logging.Logger:
    """获取带模块名的子 logger，自动挂到 easyfilter 根下。"""
    return logging.getLogger(f"easyfilter.{name}")


def log_exception(logger: logging.Logger, message: str) -> None:
    """记录异常与堆栈。"""
    logger.exception(message)
