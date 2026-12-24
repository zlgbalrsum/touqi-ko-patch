"""주사 · 지전 금빛 · 이끼 초록 스킨 시험: 색은 look.json 한 곳에서만 오고, 그 값을 바꾸면 스킨도 바뀌어요. 원작 그림 없이 지어낸 그림으로만 봐요.

    python -B mods/tests/test_look_skins.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import mod_gui  # noqa: E402
import mod_manager  # noqa: E402
import mods_link  # noqa: E402
from ingame import settings  # noqa: E402
from look import look  # noqa: E402
from skins import build_skins, calm_skins, patch_shaders  # noqa: E402
from skins.measure_comfort import contrast  # noqa: E402

LOOKS = tuple(h["id"] for h in look.source()["hues"])


def _rows(raw: dict) -> dict[str, dict]:
    return {p["id"]: p for p in raw["palettes"]}


def test_colors_come_from_look_json() -> None:
    raw = json.loads(settings.PALETTES_PATH.read_text(encoding="utf-8"))
    pairs, written, got = raw["look"], _rows(raw), _rows(settings.palettes())
    assert [i for i, p in written.items() if "look" in p] == list(LOOKS)
    for h in look.source()["hues"]:
        assert "#" not in json.dumps(written[h["id"]]), "색은 look.json 에만 적어요"
        night, p = look.colors(h["id"], pairs["tone"]), got[h["id"]]
        assert p["label"] == h["name"]
        for group in ("colors", "modal"):
            for name, src in pairs[group].items():
                assert p[group][name].lstrip("#") in (night[src].lstrip("#"), "".join(c * 2 for c in night[src].lstrip("#"))), (h["id"], name)
    assert not {"look", "look_설명"} & settings.palettes().keys()


def test_changing_look_json_changes_the_skin() -> None:
    before = {t: calm_skins.cache_stamp(t) for t in calm_skins.CALM_THEMES}
    src = copy.deepcopy(look.source())
    src["hues"][0]["night"]["soft"] = "#102030"
    src["hues"][0]["name"] = "새 이름"
    keep = look.source
    look.source = lambda: src  # type: ignore[assignment]
    settings._palettes_json.cache_clear()
    try:
        p = _rows(settings.palettes())[LOOKS[0]]
        assert (p["colors"]["dialogBg"], p["label"]) == ("#102030", "새 이름")
        changed = [t for t in before if calm_skins.cache_stamp(t) != before[t]]
        assert changed == [LOOKS[0]], f"그 스킨의 그림만 다시 만들어야 해요: {changed}"
        src["hues"][0]["night"]["soft"] = "rgba(1,2,3,.5)"
        settings._palettes_json.cache_clear()
        try:
            settings.palettes()
        except ValueError as exc:
            assert "soft" in str(exc), exc
        else:
            raise AssertionError("비치는 색을 스킨에 쓰면 멈춰야 해요")
    finally:
        look.source = keep  # type: ignore[assignment]
        settings._palettes_json.cache_clear()


def test_bad_rows_are_caught() -> None:
    raw = json.loads(settings.PALETTES_PATH.read_text(encoding="utf-8"))
    row = next(p for p in raw["palettes"] if "look" in p)
    for change, word in (({"look": "none"}, "none"), ({"label": "딴 이름"}, "label"), ({"colors": {"dialogBg": "#000000"}}, "colors")):
        bad = copy.deepcopy(raw)
        _rows(bad)[row["id"]].update(change)
        try:
            settings._fill_from_look(bad)
        except ValueError as exc:
            assert word in str(exc), exc
        else:
            raise AssertionError(f"잘못 적은 줄을 못 잡았어요: {change}")


def test_older_skins_are_not_remade() -> None:
    """새 스킨을 더해도 눈 편한 판 · 밤 판의 그림을 다시 만들지 않아요. 두 판의 색이나 만드는 법을 일부러 고쳤을 때만 값을 바꿔요."""
    known = {"eyeease": "64c868daa23a09d7", "night": "785709ea16f9e877"}
    assert {t: hashlib.sha256(calm_skins.cache_stamp(t).encode()).hexdigest()[:16] for t in calm_skins.DOT_LEVELS} == known
    before = {t: calm_skins.cache_stamp(t) for t in calm_skins.CALM_THEMES}
    keep = calm_skins.ART_LEVEL_LOOK
    calm_skins.ART_LEVEL_LOOK = (0.5, 10)
    try:
        assert {t for t in before if calm_skins.cache_stamp(t) != before[t]} == set(LOOKS), "세기를 고치면 새 스킨만 다시 만들어야 해요"
    finally:
        calm_skins.ART_LEVEL_LOOK = keep


def test_nobody_is_switched_to_a_new_skin() -> None:
    """새 스킨은 고르는 것이에요. 처음 값도, 이미 고른 값도 안 바뀌어요(2026-12-24 사용자 결정)."""
    assert settings.normalize({})["theme"] == "original" and mod_manager.DEFAULT_THEME == "original"
    for old in mod_manager.VALID_THEMES:
        assert settings.normalize({"theme": old})["theme"] == old


def test_every_list_knows_the_new_skins() -> None:
    assert set(LOOKS) <= set(mod_manager.VALID_THEMES) & set(build_skins.THEMES) & set(calm_skins.CALM_THEMES)
    assert patch_shaders.CALM_THEMES == calm_skins.CALM_THEMES
    theme = next(o for o in settings.schema()["options"] if o["key"] == "theme")
    shown = {v["value"]: v for v in theme["values"]}
    page = mod_gui._skin_cards()
    for h in look.source()["hues"]:
        assert shown[h["id"]]["text"] == h["name"] and shown[h["id"]].get("ready", True)
        assert f'data-theme="{h["id"]}"' in page and h["name"] in page and h["help"] in page
        assert mods_link.is_asset_dir(f"skin_{h['id']}") and mods_link.is_asset_dir(f"eyes_{h['id']}")
        assert calm_skins.dot_paths({"Graphics/Background/1/a.jpg"}, h["id"]) == [], "배경 사본은 만들지 않아요"
    assert calm_skins.dot_paths({"Graphics/Background/1/a.jpg"}, "night")
    with tempfile.TemporaryDirectory() as tmp:  # 셰이더는 원작 그대로예요
        assert Path(tmp).is_dir() and all(patch_shaders.build_normal_shader(b"orig", t) == b"orig" for t in LOOKS)


def _dialog() -> np.ndarray:
    """이름표가 붙은 대화 창(960 x 180)을 흉내 낸 그림. 창은 화면 아래로 이어져요."""
    px = np.zeros((180, 960, 4), np.uint8)
    px[30:180, 100:860] = px[0:62, 230:390] = (0, 0, 0, 255)
    px[36:180, 106:854] = (117, 0, 0, 255)
    px[0:66, 226:394] = (0, 0, 0, 255)
    px[6:58, 236:384] = (117, 0, 0, 255)
    return px


def test_rule_line_stays_clear_of_the_words() -> None:
    path, px = "Graphics/Half/对话框1.png", _dialog()
    for theme in LOOKS:
        col = calm_skins.calm_colors(theme)
        plain = np.asarray(calm_skins._render(path, Image.fromarray(px), theme)).astype(int)
        got = np.asarray(calm_skins.render_calm_asset(path, Image.fromarray(px), theme)).astype(int)
        line = np.abs(got - plain).max(axis=2) > 6
        assert (got[..., 3] == px[..., 3]).all() and line[:, 500].sum() in (1, 2, 3) and line[120, :].sum() >= 2, theme
        assert not line[90:180, 130:830].any(), "창 아래쪽을 가로지르는 줄은 없어요"
        # 이름은 y=20 부터 26px, 세 줄 대사의 첫 줄은 y=63 부터예요
        assert not line[20:46, 250:370].any() and not line[60:180, 130:830].any(), theme
        row = int(np.abs(got - plain).max(axis=2)[:, 500].argmax())
        assert contrast(got[row, 500, :3], got[60, 500, :3]) >= 1.8, (theme, row)
        other = "Graphics/Button/菜单存档A.png"
        same = calm_skins._render(other, Image.fromarray(px), theme)
        assert (np.asarray(same) == np.asarray(calm_skins.render_calm_asset(other, Image.fromarray(px), theme))).all()
        assert col["pair"].any()


def test_no_original_red_is_left_in_the_art() -> None:
    """꽃 얼굴 · 머리 그림 · 어두운 바탕에 원작의 붉은색이 남지 않아요."""
    yy, xx = np.mgrid[0:200, 0:200]
    px = np.zeros((200, 200, 4), np.uint8)
    px[...] = (18, 6, 0, 255)  # 생방송 대사 칸의 바탕
    ring = np.hypot(xx - 100, yy - 100)
    px[ring < 60] = (190, 178, 178, 255)
    px[ring < 34] = (128, 4, 0, 255)
    post = np.zeros((76, 960, 4), np.uint8)
    post[10:66, 20:76] = (136, 13, 0, 255)
    for theme in ("jijeon", "ikki"):
        got = np.asarray(calm_skins.render_calm_asset("Graphics/Other/特典.png", Image.fromarray(px), theme)).astype(int)
        accent = build_skins.eye_colors(theme)["accent"]
        assert np.abs(got[100, 100, :3] - accent).max() <= 2, theme
        assert got[5, 5, 0] - got[5, 5, 1] <= 6, (theme, got[5, 5])
        got = np.asarray(calm_skins.render_calm_asset("Graphics/Other/帖子/0/1/1-1.png", Image.fromarray(post), theme)).astype(int)
        assert np.abs(got[40, 40, :3] - accent).max() <= 2, theme


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
