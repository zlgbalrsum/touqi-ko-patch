"""두칠 테마 스킨의 색과 색 필터 시험. 원작 그림 없이 지어낸 그림으로만 봐요.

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
from skins import calm_skins, eye_tint  # noqa: E402

def contrast(a: object, b: object) -> float:
    """두 색(0~255 세 값)의 명암비."""
    def lum(c: object) -> float:
        x = np.asarray(c, float)[:3] / 255
        return float(np.where(x <= 0.03928, x / 12.92, ((x + 0.055) / 1.055) ** 2.4) @ (0.2126, 0.7152, 0.0722))
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)



def test_runtime() -> None:
    assert run_node_suite(MODS_DIR / "tests" / "skin_suites.js")["ok"]


def test_filters_are_off_by_default() -> None:
    base = settings.normalize({})
    assert [base[k] for k in ("dim", "warm", "desat", "redCalm", "flashLimit", "softDots")] == [0, 0, 0, 0, 0, "off"]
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
    for theme in calm_skins.DOT_LEVELS:
        out = np.asarray(calm_skins.soften_dots(Image.fromarray(rgb), theme))
        assert out.shape == rgb.shape
        left.append(calm_skins.neighbor_noise(out[..., 0]))
        assert abs(float(out[:, 100:].mean()) - 128) < 50, theme
    assert before > 0.3 and max(left) < before / 3, (before, left)


def _drawn_eye(size: tuple[int, int], lid: int, rgb: tuple[int, int, int]) -> np.ndarray:
    """지어낸 눈 그림. lid 만큼 떠 있어요. 가장자리는 반투명이에요."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.hypot((xx - w / 2) / (w * 0.45), (yy - h / 2) / max(2.0, lid))
    px = np.zeros((h, w, 4), np.uint8)
    px[..., :3] = rgb
    px[..., 3] = np.clip((0.25 - np.abs(dist - 0.75)) * 1400, 0, 255)
    return px


def test_eyes_keep_their_shape_and_take_skin_colors() -> None:
    red = (183, 0, 0)
    for theme in calm_skins.CALM_THEMES:
        col = calm_skins.eye_colors(theme)
        assert contrast(col["accent"], col["ink"]) >= 1.9, (theme, contrast(col["accent"], col["ink"]))  # 원작(검은 선 · 붉은 바탕)만큼은 보여요
        disc, disc_a = None, None
        for lid in (6, 24, 44):  # 감은 눈 · 반쯤 뜬 눈 · 뜬 눈
            line = Image.fromarray(_drawn_eye((960, 540), lid, red))
            for path in ("Graphics/Oafs/对话框眼睛/1.png", "Graphics/Oafs/番外眼/2.png", "Graphics/Oafs/背景眼/图鉴眼3.png"):
                got = np.asarray(eye_tint.tint_eye(line, path, col))
                assert (got[..., 3] == np.asarray(line)[..., 3]).all(), (theme, path)
                assert np.abs(got[..., :3].astype(int) - col["accent"].astype(int)).max() <= 1, (theme, path)
            # 검은 선만 있는 머리 그림: 선은 어두운 색, 뒤에는 강조 색 동그라미가 장마다 같은 자리에 있어요
            src = _drawn_eye((156, 134), lid, (0, 0, 0))
            got = np.asarray(eye_tint.tint_eye(Image.fromarray(src), "Graphics/Oafs/眼/1.png", col)).astype(int)
            solid = src[..., 3] == 255
            assert np.abs(got[solid][:, :3] - col["ink"].astype(int)).max() <= 1 and (got[..., 3] >= src[..., 3]).all(), theme
            blank = src[..., 3] == 0
            assert np.abs(got[blank][:, :3] - col["accent"].astype(int)).max() <= 1, theme
            if disc is None:
                disc, disc_a = blank, got[..., 3]
            same = disc & blank
            assert (got[..., 3][same] == disc_a[same]).all(), theme
            # 대화창의 눈은 뒤에 틀이 따로 있어서, 틀의 잘린 틈이 안 메워지게 선만 있어요
            got = np.asarray(eye_tint.tint_eye(Image.fromarray(src), "Graphics/Oafs/眼-90%/1.png", col))
            assert (got[..., 3] == src[..., 3]).all(), theme
        # 붉은 바탕까지 그려진 단추는 바탕도 같이 바뀌어요
        face = np.full((60, 60, 4), (136, 13, 0, 255), np.uint8)
        face[25:35, 10:50, :3] = 0
        got = np.asarray(eye_tint.tint_eye(Image.fromarray(face), "Graphics/Face/眼.png", col)).astype(int)
        assert np.abs(got[5, 5, :3] - col["accent"]).max() <= 1 and np.abs(got[30, 30, :3] - col["ink"]).max() <= 1, theme


def test_flower_character_takes_skin_colors() -> None:
    """메뉴의 꽃 캐릭터: 흰 꽃잎은 밝게, 붉은 얼굴과 잎은 스킨의 강조 색으로."""
    yy, xx = np.mgrid[0:331, 0:157]
    px = np.zeros((331, 157, 4), np.uint8)
    petals, face = np.hypot(xx - 75, yy - 210) < 65, np.hypot(xx - 75, yy - 210) < 36
    leaf = np.hypot((xx - 125) / 24, (yy - 292) / 12) < 1
    px[petals] = (190, 178, 178, 255)
    px[face | leaf] = (128, 4, 0, 255)
    px[205:210, 60:70, :3] = 0
    for theme in calm_skins.CALM_THEMES:
        got = np.asarray(calm_skins.render_calm_asset(sorted(calm_skins.FLOWERS)[0], Image.fromarray(px), theme)).astype(int)
        accent = calm_skins.eye_colors(theme)["accent"]
        assert np.abs(got[230, 75, :3] - accent).max() <= 2 and np.abs(got[292, 125, :3] - accent).max() <= 2, (theme, got[230, 75], got[292, 125])
        assert contrast(got[207, 65, :3], got[230, 75, :3]) >= 1.8 and got[160, 75, :3].min() > 80, theme
        assert (got[..., 3] == px[..., 3]).all(), theme


def test_save_title_is_one_color_without_black_patch() -> None:
    """저장 화면 제목 칸: 붉은 테두리에 닿은 획과 떨어진 획이 같은 색이고, 글자 사이에 순흑 네모가 안 남아요."""
    path = "Graphics/UI/档案.png"
    px = np.zeros((540, 960, 4), np.uint8)
    px[30:520, 20:935] = (0, 0, 0, 255)
    px[30:39, 20:934] = px[82:90, 20:934] = px[39:82, 740:749] = px[39:82, 917:934] = (103, 0, 0, 240)  # 제목 칸을 두른 테두리
    px[36:39, 20:934] = (0, 0, 0, 255)
    red = (128, 7, 0, 255)
    strokes = [(775 + i * 14, 40, 781 + i * 14, 82) for i in range(7)]  # 아래 테두리에 닿은 획
    loose = (873, 50, 881, 72)  # 떨어진 획
    for x0, y0, x1, y1 in [*strokes, loose]:
        px[y0:y1, x0:x1] = red
    for theme in calm_skins.CALM_THEMES:
        got = np.asarray(calm_skins.render_calm_asset(path, Image.fromarray(px), theme)).astype(int)
        want = got[60, 877, :3]
        for x0, _, x1, _ in strokes:
            assert np.abs(got[70, (x0 + x1) // 2, :3] - want).max() <= 3, (theme, got[70, (x0 + x1) // 2], want)
        inside = (px[42:79, 790:880, :3].max(axis=2) == 0)
        assert got[42:79, 790:880, :3].max(axis=2)[inside].min() > 8, theme


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
