"""돈 단위 元 · 块 은 「위안」 이에요. 「원」 이라고 쓰면 한국 돈으로 읽혀요.

  python -B mods/tests/test_money.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import struct
import tempfile
from pathlib import Path
from unittest import SkipTest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(ROOT / "mods"), str(ROOT / "tools")]
import patch_engine_cg as pec  # noqa: E402
from apply_translations import build_mall_bin_overrides, load_all_done  # noqa: E402
from ingame import xor_codec  # noqa: E402
from materials import use_main_checkout  # noqa: E402

use_main_checkout()
from test_shapes import ORIGINALS, _face_file, _run  # noqa: E402

WON = re.compile(r"(?:\d ?|[십백천만] ?|(?<![가-힣])[일이삼사오육칠팔구] )원(?=[^가-힣]|이|을|은|도|에|짜리|으로|만|$)")


def test_no_line_counts_in_won() -> None:
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    pictures = json.loads((ROOT / "translations" / "image-text.json").read_text(encoding="utf-8"))["images"]
    said = {**d, **c, **v, **{k: json.dumps(p, ensure_ascii=False) for k, p in pictures.items()}}
    bad = {k: m.group() for k, t in said.items() if (m := WON.search(t))}
    assert not bad, bad


def test_shop_counts_in_yuan() -> None:
    """상점 값은 엔진이 숫자 뒤에 단위를 붙여요. 스팀판과 PC판 두 갈래 모두 위안이에요."""
    if not (ORIGINALS / "engine.cg").is_file():
        raise SkipTest("게임 원본이 없어요")
    spec = pec.load_patch_spec(ROOT / "translations" / "engine-ui.json")
    js = xor_codec.decrypt_engine_cg(pec.apply_deltas_in_memory((ORIGINALS / "engine.cg").read_bytes(), spec))[0]
    assert js.count('mallUnit="위안"') == 2 and 'mallUnit="원"' not in js and 'mallUnit="元"' not in js
    assert 'mallUnit="위안";mallFlowerText="보유"' in js


def test_system_label_count_and_patch_count() -> None:
    from build_release import _system_label_count
    from build_readme_art import facts

    changes = pec.load_patch_spec(ROOT / "translations" / "engine-ui.json").patches
    assert len(changes) == 72
    count = _system_label_count(changes)
    assert count == 73
    assert ("시스템 문구", f"{count}곳") in facts()
    for path in ("README.md", "docs/kkangtong-post-tabs.html", "docs/kkangtong-post-swipe.html"):
        assert f"시스템 문구 {count}곳" in (ROOT / path).read_text(encoding="utf-8")


def _malgun(table: Path) -> dict[str, float]:
    """모드를 안 고른 게임의 화면 글꼴(맑은 고딕) 폭. 윈도우에 없으면 그 글꼴의 대표 폭으로 어림해요."""
    wide = json.loads(table.read_text(encoding="utf-8"))["wide"]
    font = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "malgun.ttf"
    if not font.is_file():
        return {ch: 0.34 if ch == " " else w * 0.92 for ch, w in wide.items()}
    from fontTools.ttLib import TTFont

    f = TTFont(font)
    metrics, per = f["hmtx"], f["head"].unitsPerEm
    return wide | {chr(c): metrics[g][0] / per for c, g in f.getBestCmap().items() if c <= 0xFFFF}


def test_price_inside_shop_row() -> None:
    """실제 상점의 호감팩 칸 위치와 글자 크기를 읽고 화면에서 값이 바뀔 때까지 봐요."""
    if not (ORIGINALS / "engine.cg").is_file():
        raise SkipTest("게임 원본이 없어요")
    mall = build_mall_bin_overrides(ORIGINALS)[0]["Data/MallNew.bin"]
    name_size, name_x, name_y, price, price_size, price_x, price_y, width = (
        struct.unpack_from("<i", mall, offset)[0] for offset in (521, 556, 560, 568, 576, 611, 615, 830)
    )
    assert price == 1
    assert (name_size, name_x, name_y, price_size, price_x, price_y, width) == (21, 19, 192, 18, 223, 195, 273)
    with tempfile.TemporaryDirectory(prefix="touqi_shop_") as tmp:
        spec = pec.load_patch_spec(ROOT / "translations" / "engine-ui.json")
        patched = pec.apply_deltas_in_memory((ORIGINALS / "engine.cg").read_bytes(), spec)
        engine = Path(tmp) / "engine-ko.js"
        engine.write_text(xor_codec.decrypt_engine_cg(patched)[0], encoding="utf-8", newline="")
        table, _ = _face_file(Path(tmp))
        malgun = Path(tmp) / "malgun.json"
        malgun.write_text(json.dumps({**json.loads(table.read_text(encoding="utf-8")), "wide": _malgun(table)}, ensure_ascii=False), encoding="utf-8")
        result = _run("money_suites.js", {"PATCHED_ENGINE": str(engine), "FACES": str(table), "FACES_MALGUN": str(malgun)})
        assert result["ok"] and result["checks"] == 935, result
        print(f"[PASS] 상점에서 값과 글꼴 크기를 바꾸며 {result['checks']}번 재봤어요.")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("[PASS]", name)
            except SkipTest as e:
                print("[SKIP]", name, e)
