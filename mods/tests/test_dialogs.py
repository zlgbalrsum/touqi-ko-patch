"""PC 연결 · 게임 보기 · 되묻기 · 결과 안내를 상태마다 열어, 넘침 · 겹침 · 키보드 이동을 스킨과 원작 모습에서 봐요.

  python -B mods/tests/test_dialogs.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests.node_suite import run_node_suite  # noqa: E402


def test_every_dialog_state() -> None:
    # 40 visual states, 2 skins x 3 input devices and 7 delayed reads.
    assert run_node_suite(HERE / "dialog_states.js")["tests"] >= 53


if __name__ == "__main__":
    test_every_dialog_state()
    print("[PASS] 물음과 안내의 모든 상태를 확인했어요.")
