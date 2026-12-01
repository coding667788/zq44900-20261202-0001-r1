"""验收入口：运行 privacy_review.acceptance 的独立枚举验收。

在工作区根目录执行：
    python -B tests/run_acceptance.py

（验收预言机本身限定每个迷你用例至多 3 个变量，用于差分反推、
抑制标记泄漏、新表自相矛盾三条轴线；主夹具另做 6 变量独立交叉复核。）
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from privacy_review.acceptance import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
