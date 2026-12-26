"""모의 엔진에서 장면 전환과 설정 재적용을 확인해요."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from node_suite import run_node_suite  # noqa: E402


def test_live_scene() -> None:
    result = run_node_suite(Path(__file__).with_name("scene_suites.js"))
    assert result["ok"] and result["tests"] > 0
    print(f'장면 갱신 {result["tests"]}건을 통과했어요.')


if __name__ == "__main__":
    test_live_scene()
