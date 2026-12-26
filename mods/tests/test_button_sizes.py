"""설정 단추 치수와 공통 원본 연결을 게임 실행 없이 확인해요."""
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from ingame import modal_look
from look import look
from node_suite import run_node_suite


def test_controls_in_game():
    summary = run_node_suite(HERE / "button_sizes.js")
    assert summary["ok"] and summary["tests"] >= 28, summary


def test_game_and_companion_read_the_same_controls():
    css = look.css()
    source = json.loads((look.LOOK_DIR / "design-shared.json").read_text(encoding="utf-8"))
    values = source["values"]
    controls = modal_look.control_source()
    assert controls["height"] == values["size.control"]
    assert controls["gap"] == values["space.sm"]
    assert controls["row"] == values["space.row"]
    assert controls["switchW"] == values["parts.switch.width"]
    assert controls["switchH"] == values["parts.switch.height"]
    for token, number in (("control", controls["height"]), ("body", controls["text"])):
        pattern = r"@property --ds-user-" + token + r"\s*\{[^}]*initial-value:\s*([0-9.]+)px"
        found = re.search(pattern, css)
        assert found and float(found[1]) == number, token
    assert "--sk-control:var(--ds-size-control)" in css
    assert "--ds-control-clip" in css
    assert "--sk-lining:var(--ds-lining)" in css


if __name__ == "__main__":
    test_controls_in_game()
    test_game_and_companion_read_the_same_controls()
    print("게임 설정 단추와 공통 치수 확인을 통과했어요.")
