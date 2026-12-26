"""게임과 세이브를 열지 않고 효과 · 화면 전환을 가짜 무대에서 확인해요."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from node_suite import run_node_suite  # noqa: E402


def test_effect_transitions():
    result = run_node_suite(HERE / "effect_transitions.js")
    assert result["tests"] >= 36 and result["passed"] == result["tests"], result["errors"]
    print(f'화면 전환 {result["passed"]}건을 통과했어요.')


if __name__ == "__main__":
    test_effect_transitions()
