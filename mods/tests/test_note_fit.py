"""설정 창 아래 도움말이 「기본 · 배치 · 먹선」 이나 「적용」 단추 밑으로 깔리지 않아요. 모든 줄을 하나씩 눌러 봐요.

  python -B mods/tests/test_note_fit.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests.node_suite import run_node_suite  # noqa: E402


def test_help_never_runs_under_buttons() -> None:
    assert run_node_suite(HERE / "note_fit_suites.js")["ok"]


if __name__ == "__main__":
    test_help_never_runs_under_buttons()
    print("[PASS] 도움말과 단추가 겹치지 않아요.")
