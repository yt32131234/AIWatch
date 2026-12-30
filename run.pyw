"""AIWatch 启动器（无控制台窗口）。双击它即可运行源码版。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aiwatch.app_v2 import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
