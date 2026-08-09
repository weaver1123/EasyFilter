"""EasyFilter 入口。

运行：python main.py
"""

from __future__ import annotations

import sys

from app.config import get_config
from app.logging_util import setup_logging


def main() -> int:
    config = get_config()
    config.ensure_dirs()
    setup_logging(config.logs_dir)
    try:
        from app.soundlib import seed_builtin_sounds

        seed_builtin_sounds(config)
    except Exception:
        pass
    from ui.main_window import run_app

    return run_app()


if __name__ == "__main__":
    sys.exit(main())
