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
from skins import calm_skins  # noqa: E402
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


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
