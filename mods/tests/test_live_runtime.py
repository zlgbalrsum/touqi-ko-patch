"""게임 없이 두칠의 인게임 설정·미리보기·연결 실패 시험을 실행해요."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from node_suite import run_node_suite


def test_live_window():
    result = run_node_suite(HERE / "live_window_suites.js")
    assert result["ok"] and result["tests"] >= 12, result
    print(f"[PASS] 모드 설정과 실시간 연결 {result['tests']}건을 확인했어요.")


if __name__ == "__main__":
    test_live_window()
