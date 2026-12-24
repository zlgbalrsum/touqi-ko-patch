"""게임 안 [모드 설정] 창이 게임 밖 창과 같은 색 원본을 쓰는지 봐요(색 · 대비 · 구운 그림 · 옛 저장본).

  python -B mods/tests/test_modal_look.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
MODS = HERE.parent
sys.path[:0] = [str(MODS), str(MODS.parent / "tools")]
import build_modal_icons as icons  # noqa: E402
from ingame import modal_look, settings  # noqa: E402
from ingame import patch_ingame_menu as pim  # noqa: E402
from look import look  # noqa: E402
from tests.node_suite import run_node_suite  # noqa: E402


def contrast(a: str, b: str) -> float:
    def lum(color: str) -> float:
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in parts)
        return .2126 * r + .7152 * g + .0722 * b_
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def run_js(picked: str | None, empty: bool = False) -> int:
    src = settings.load_runtime_js()
    if picked:
        src = src.replace(pim.HUE_PLACEHOLDER, json.dumps(picked), 1)
    if empty:
        src, n = re.subn(r"var LOOK_SRC = .*;", "var LOOK_SRC = null;", src)
        assert n == 1
    source = modal_look.window_source()
    hue = picked if picked in source["hues"] else source["default"]
    case = {"hues": source["hues"], "picked": hue, "pictures": sorted(icons.jobs()), "empty": empty}
    with mock.patch.object(settings, "load_runtime_js", lambda: src), mock.patch.dict(os.environ, LOOK_CASE=json.dumps(case)):
        return run_node_suite(HERE / "modal_look_suites.js")["tests"]


def test_window_follows_source_and_picked_hue() -> None:
    assert run_js(None) == run_js("jijeon") == run_js("nope") >= 7
    assert run_js(None, empty=True) == 1


def test_contrast_in_all_six() -> None:
    texts = [("text", "paper"), ("muted", "paper"), ("title", "paper"), ("title", "sel"), ("onMain", "main"),
             ("stripText", "strip"), ("stripMuted", "strip"), ("stripText", "tabOn")]
    marks = [("stamp", "sel"), ("mainIcon", "paper"), ("mainIcon", "sel"), ("focus", "paper"), ("stripIcon", "strip"), ("stripIcon", "tabOn")]
    embers = ("strip-ember", "strip-ember-gold")  # 구운 아이콘의 조각 색
    for hue in modal_look.window_source()["hues"]:
        for tone in modal_look.TONES:
            c = modal_look.colors(hue, tone)
            assert all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in c.values()), (hue, tone)
            for name in embers:
                for bg in ("strip", "tabOn"):
                    assert contrast(look.colors(hue, tone)[name], c[bg]) >= 3, (hue, tone, name, bg)
            for need, pairs in ((4.5, texts), (3, marks)):
                for fg, bg in pairs:
                    assert contrast(c[fg], c[bg]) >= need, (hue, tone, fg, bg, round(contrast(c[fg], c[bg]), 2))


def test_one_change_in_look_json_reaches_the_window() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_look_") as tmp:
        shutil.copytree(look.LOOK_DIR, tmp, dirs_exist_ok=True)
        fp = Path(tmp) / "look.json"
        raw = json.loads(fp.read_text(encoding="utf-8"))
        raw["hues"][0]["night"]["paper"] = "#123"
        raw["hues"][0]["name"] = "새 이름"
        raw["common"]["night"]["veil"] = "rgba(1,2,3,.5)"
        raw["mix"]["tab-on"] = 100
        fp.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        settings._schema_json.cache_clear()
        with mock.patch.object(look, "LOOK_DIR", Path(tmp)):
            js = settings.load_runtime_js()
            assert '"paper":"#112233"' in js and '"text":"새 이름"' in js and '"veil":"#010203","veilAlpha":128' in js
            assert modal_look.colors("jusa", "night")["tabOn"] == raw["hues"][0]["night"]["strip-icon"] and "--mix-tab-on:100%" in look.css()
            assert icons.fingerprint(icons.jobs()) == json.loads(icons.STATE.read_text(encoding="utf-8"))["source"], "종이 색은 그림과 상관없어요"
            raw["hues"][0]["night"]["stamp"] = "#abcdef"
            fp.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            assert any("다시 굽지" in p for p in icons.problems())
    settings._schema_json.cache_clear()
    js = settings.load_runtime_js()
    assert '"paper":"#112233"' not in js and "새 이름" not in js


def test_no_color_is_written_in_the_window_code() -> None:
    for name in ("70-widgets.js", "80-modal.js"):
        text = (settings.RUNTIME_DIR / name).read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{6}\b|\[\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\]", text), name
        assert not re.search(r"makeSALColor\(\s*\d", text), name
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", (MODS / "ingame" / "modal_look.py").read_text(encoding="utf-8").replace("#rrggbb", "").replace("#rgb", ""))


def test_picked_hue_is_read_when_applying() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_hue_") as tmp:
        state = Path(tmp) / "mods"
        default = look.source()["default"]["hue"]
        assert modal_look.picked_hue(state) == default and not state.exists()
        look.save(state, {"hue": "ikki"})
        assert modal_look.picked_hue(state) == "ikki"
        (state / "look.json").write_text('{"hue": "없는색"}', encoding="utf-8")
        assert modal_look.picked_hue(state) == default
    out = pim.inject_mod_runtime("var a=1;", window_hue="ikki")
    assert 'var WINDOW_HUE = "ikki";' in out and pim.inject_mod_runtime(out, window_hue="ikki") == out
    assert "var WINDOW_HUE = /*__TOUQI_MOD_WINDOW_HUE__*/null;" in pim.inject_mod_runtime(out)


def test_baked_icons_are_the_still_ones() -> None:
    """움직일 때만 잠깐 보이는 조각은 굽지 않고, 탭 다섯의 아이콘은 창 코드에서 읽어요."""
    assert icons.still("<g data-m='a'><path class='l' d='M1 1'/></g><path class='gl' d='M2 2' data-t=''/>") == [("l", "M1 1")]
    assert len(icons.tab_icons()) == len(settings.TABS) and set(icons.tab_icons()) <= set(look.icons())
    for name in ("close", *icons.tab_icons()):
        for hue in look.source()["hues"]:
            job = icons.jobs()[f"look-{hue['id']}-{'close' if name == 'close' else 'tab-' + name}.png"]
            assert len(job["layers"]) == len(icons.still(look.icons()[name])) and all(layer[0] in ("round", "fill") for layer in job["layers"])


def test_baked_pictures_match() -> None:
    assert icons.problems() == []
    assert len(icons.jobs()) == 9 * len(look.source()["hues"])
    code = (settings.RUNTIME_DIR / "70-widgets.js").read_text(encoding="utf-8")
    assert float(re.search(r"LOOK_PICTURE_SCALE = ([\d.]+)", code)[1]) * icons.SCALE == 1
    for name, job in list(icons.jobs().items())[:9]:  # 굽는 셈이 바뀌었는데 다시 안 구운 것도 잡아요
        old = Image.open(icons.OUT / name).convert("RGBA")
        assert ImageChops.difference(old, icons.paint(job)).getchannel("A").getextrema()[1] <= 2, name
    with tempfile.TemporaryDirectory(prefix="touqi_icons_") as tmp:
        shutil.copytree(icons.OUT, tmp, dirs_exist_ok=True)
        first, second, *_ = sorted(Path(tmp).glob("look-*.png"))
        second.write_bytes(first.read_bytes())
        first.unlink()
        assert len(icons.problems(Path(tmp))) == 2


if __name__ == "__main__":
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_")]
    for name, fn in tests:
        fn()
        print(f"[PASS] {name}")
    print(f"[ALL PASS] 게임 안 창 시험 {len(tests)}가지를 통과했어요.")
