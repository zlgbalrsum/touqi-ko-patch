"""눈 편한 판 · 밤 판과 색 필터 시험. 원작 그림 없이 지어낸 그림으로만 봐요.

    python -B mods/tests/test_skin_look.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(MODS_DIR), str(MODS_DIR / "tests")]

from ingame import settings  # noqa: E402
from node_suite import run_node_suite  # noqa: E402
from skins import build_skins, calm_skins  # noqa: E402
from skins.measure_comfort import contrast  # noqa: E402


def test_runtime() -> None:
    assert run_node_suite(MODS_DIR / "tests" / "skin_suites.js")["ok"]


def test_filters_are_off_by_default() -> None:
    base = settings.normalize({})
    assert [base[k] for k in ("dim", "warm", "desat", "redCalm", "flashLimit", "softDots")] == [0, 0, 0, 0, 0, "auto"]
    opts = {o["key"]: o for o in settings.schema()["options"]}
    assert (opts["dim"]["max"], opts["warm"]["max"], opts["desat"]["max"]) == (30, 8, 30)


def test_text_contrast_on_every_ground() -> None:
    for theme in calm_skins.CALM_THEMES:
        c = calm_skins.calm_colors(theme)
        for ground in ("dialogBg", "paperBg", "inkBg"):
            assert contrast(c["dialogText"], c[ground]) >= 7, (theme, ground)
            assert contrast(c["accentText"], c[ground]) >= 4.5, (theme, ground)
        assert contrast(c["nameText"], c["nameBg"]) >= 4.5 and contrast(c["pickText"], c["pickBg"]) >= 4.5, theme


def test_dots_get_softer_but_the_picture_stays() -> None:
    yy, xx = np.mgrid[0:120, 0:160]
    dots = np.where((yy + xx) % 2, 235, 20).astype(np.uint8)
    dots[:, 80:] = 128  # 오른쪽은 무늬 없는 면
    rgb = np.repeat(dots[..., None], 3, axis=2)
    before = calm_skins.neighbor_noise(dots)
    left = []
    for theme in calm_skins.CALM_THEMES:
        out = np.asarray(calm_skins.soften_dots(Image.fromarray(rgb), theme))
        assert out.shape == rgb.shape
        left.append(calm_skins.neighbor_noise(out[..., 0]))
        assert abs(float(out[:, 100:].mean()) - 128) < 50, theme
    assert before > 0.3 and max(left) < before / 3, (before, left)


def test_flower_skins_cover_save_and_message_screens() -> None:
    """꽃무늬 세 판의 저장 칸 · 쪽 넘김 · 쪽지 틀. 원작 그림 대신 같은 짜임의 그림을 지어내서 봐요."""
    red, black = (128, 6, 0, 255), (0, 0, 0, 255)
    slot = np.zeros((60, 80, 4), np.uint8)
    slot[0:40, [0, 79]] = slot[[0, 39], 0:80] = slot[44:58] = red
    arrow = np.zeros((20, 20, 4), np.uint8)
    arrow[5:15, 8:12] = (128, 6, 0, 200)
    note = np.full((120, 200, 4), black, np.uint8)
    note[[0, 1, 118, 119]] = note[:, [0, 1, 198, 199]] = red
    note[90:120] = red
    note[100:110, 20:26] = black  # 띠 안의 검은 글자
    for theme in build_skins.CUTE_THEMES:
        pal = build_skins.THEME_PALETTES[theme]

        def draw(path: str, px: np.ndarray) -> np.ndarray:
            return np.asarray(build_skins._render_single_asset(path, Image.fromarray(px), theme, {}))

        got = draw(build_skins.SAVE_SLOT_PATH, slot)
        assert (got[..., 3] == slot[..., 3]).all()
        assert contrast(got[50, 40, :3], (192, 192, 192)) >= 7, theme  # 띠 위 글자는 게임이 밝은 회색으로 써요
        assert contrast(got[0, 40, :3], pal["velvet_bg"]) >= 3 and contrast(got[44, 40, :3], pal["velvet_bg"]) >= 3, theme
        for path in build_skins.PAGE_ARROW_PATHS:
            got = draw(path, arrow)
            assert (got[..., 3] == arrow[..., 3]).all() and contrast(got[10, 10, :3], pal["velvet_bg"]) >= 4.5, (theme, path)
        got = draw(build_skins.DM_FRAME_PATH, note)
        assert (got[10:80, 10:190] == black).all(), theme  # 이야기의 붉은 글자가 얹히는 바탕은 원작 그대로예요
        assert contrast(got[105, 23, :3], got[105, 60, :3]) >= 4.5, theme
        assert got[105, 60, 1] > 150 and got[0, 100, 1] > 150, theme  # 붉은 틀이 남지 않아요


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
