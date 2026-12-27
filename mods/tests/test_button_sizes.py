"""두칠 설정 단추 치수와 자체 원본 연결을 게임 실행 없이 확인해요."""
from pathlib import Path
from unittest.mock import patch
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
    assert summary["ok"] and summary["tests"] >= 6, summary


def test_game_and_companion_read_the_same_controls():
    css = look.css()
    values = look.source()["controls"]
    controls = modal_look.control_source()
    assert set(controls) == {"height", "text", "minText", "pad", "row", "gap", "switchW", "switchH"}
    for key, number in values.items():
        assert f"--tq-{key}:{number}px" in css
        if key != "tap":
            assert controls[key] == number
    for token, number in (("control", controls["height"]), ("body", controls["text"]), ("row", controls["row"])):
        pattern = r"@property --ds-user-" + token + r"\s*\{[^}]*initial-value:\s*([0-9.]+)px"
        found = re.search(pattern, css)
        assert found and float(found[1]) == number, token
    assert "--sk-control:var(--ds-size-control)" in css
    assert "--ds-control-clip" in css
    assert "--sk-lining:var(--ds-lining)" in css


def test_only_local_measures_drive_both_views():
    source = look.source()
    source = {**source, "controls": dict(source["controls"], height=36, text=17, gap=7, row=5)}
    with patch.object(look, "source", return_value=source):
        test_game_and_companion_read_the_same_controls()
        assert modal_look.control_source()["height"] == 36
        assert "--tq-height:36px" in look.css()


def test_notes_and_out_of_range_values():
    src = look.source()
    proposed = dict(src["controls"], height=src["controls"]["tap"] + 2, text=21, row=15, note="별도 설명")
    with patch.object(look, "source", return_value={**src, "controls": proposed}):
        css, controls = look.css(), modal_look.control_source()
        assert "note" not in controls and "--tq-note" not in css
        for key, expected in (("height", proposed["tap"]), ("text", 20), ("row", 12)):
            assert controls[key] == expected and f"--tq-{key}:{expected}px" in css


if __name__ == "__main__":
    test_controls_in_game()
    test_game_and_companion_read_the_same_controls()
    test_only_local_measures_drive_both_views()
    test_notes_and_out_of_range_values()
    print("두칠 설정 단추와 자체 치수 확인을 통과했어요.")
