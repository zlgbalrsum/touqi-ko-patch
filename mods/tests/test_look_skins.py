"""스킨은 켜고 끄기 하나라는 약속과 옛 설정 읽기 시험.

    python -B mods/tests/test_look_skins.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import mod_gui  # noqa: E402
import mod_manager  # noqa: E402
import mods_link  # noqa: E402
from ingame import settings  # noqa: E402
from skins import build_skins, calm_skins  # noqa: E402


def test_nobody_is_switched_by_default() -> None:
    assert settings.normalize({})["theme"] == "original" and mod_manager.DEFAULT_THEME == "original"


def test_every_list_knows_only_the_two_choices() -> None:
    """고를 것은 원작 그대로와 두칠 테마 스킨 둘뿐이고, 화면마다 같아야 해요."""
    two = ["original", "meok"]
    assert [p["id"] for p in settings.palettes()["palettes"]] == two == list(mod_manager.VALID_THEMES)
    assert calm_skins.CALM_THEMES == ("meok",) and set(build_skins.THEMES) == {"meok", *calm_skins.DOT_LEVELS}
    shape = next(o for o in settings.schema()["options"] if o["key"] == "shape")
    assert [(v["value"], v["text"]) for v in shape["values"]] == [("original", "원작 그대로"), ("maedan", "두칠 테마 스킨")]
    page = mod_gui._skin_cards()
    assert re.findall(r'data-theme="(\w+)"', page) == two and "디자인 원작: 두칠 테마 깡" in page
    assert mods_link.is_asset_dir("skin_meok") and mods_link.is_asset_dir("eyes_meok")
    path = {"Graphics/Background/1/a.jpg"}
    assert not mods_link.is_retired_dir("skin_dotsoft") and mods_link.is_retired_dir("skin_night") and mods_link.is_retired_dir("shape_realga")
    assert calm_skins.dot_paths(path) and set(calm_skins.DOT_LEVELS) == {"dotsoft", "dotstrong"}


def test_older_choices_read_as_the_skin() -> None:
    on, off = ("maedan", "meok"), ("original", "original")
    read = lambda c: (lambda n: (n["shape"], n["theme"]))(settings.normalize(c))  # noqa: E731
    for old in ("jusa", "jijeon", "ikki", "eyeease", "night", "cheonji", "princess", "daylight", "pastel", "mine1"):
        assert read({"v": 2, "theme": old}) == on, old
    for old in ("realga", "realna", "realda", "sample"):
        assert read({"v": 2, "shape": old, "theme": "original"}) == on, old
    for cfg in ({}, {"v": 2, "theme": "original"}, {"v": 2, "theme": "dark"}, {"v": 3, "shape": "original", "theme": "meok"}):
        assert read(cfg) == off, cfg


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
