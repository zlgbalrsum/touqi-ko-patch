"""미리 구운 글꼴 묶음(`mods/assets/fonts/`)과 게임 안 「글자」 탭을 시험해요. 게임도 네트워크도 필요 없어요.

  python -B mods/tests/test_fonts.py            시험
  python -B mods/tests/test_fonts.py --table    글꼴마다 빠진 글자 표
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for p in (ROOT / "tools", ROOT / "mods"):
    sys.path.insert(0, str(p))
import bake_fonts as bake  # noqa: E402
import build_font as bf  # noqa: E402
import ko_patch  # noqa: E402
from ingame import settings  # noqa: E402
from tests.materials import material, use_main_checkout  # noqa: E402
from tests.node_suite import run_node_suite  # noqa: E402

use_main_checkout()
HANGUL = [chr(c) for c in bf.get_ksx1001_hangul()]
MARKS = list(".,!?…·~-—:;'\"‘’“”()[]{}<>《》〈〉「」『』【】、。/%&*+=#@$^_|\\0123456789")
LETTERS = [chr(c) for c in (*range(65, 91), *range(97, 123))]
VARIANTS = [bake.variant_dir(w, s) for w in bake.WEIGHTS for s in bake.SIZES]


@lru_cache(maxsize=None)
def records(font_id: str, cell: int) -> dict[str, bf.XfiRecord]:
    return {chr(r.codepoint): r for r in bf.parse_xfi_bytes((bake.FONTS_DIR / font_id / f"{cell}.xfi").read_bytes())[4]}


def cells(font: bake.Font, variant: str, cell: int) -> dict[str, np.ndarray]:
    alpha = bake.load_alpha(font.id, variant, font.fill, cell, 3 if cell == 26 else 1)
    cols = alpha.shape[1] // cell
    return {ch: alpha[r.idx // cols * cell:, r.idx % cols * cell:][:cell, :cell] for ch, r in records(font.id, cell).items()}


def missing(glyphs: dict[str, np.ndarray], want: list[str]) -> list[str]:
    return [c for c in want if c not in glyphs or not glyphs[c].any()]


def test_pixel_font_gate_catches_copied_glyphs() -> None:
    """도트 글꼴의 채움 글자가 하나라도 약속과 다르면(원작 글꼴 그림이 남은 옛 폴더) 배포가 멈춰야 해요."""
    import pixel_fill

    font_dir = material("fonts/built-size24")
    if not font_dir.is_dir():
        print("  (건너뜀) fonts/built-size24 가 없어요")
        return
    assert pixel_fill.check(font_dir) == []
    with tempfile.TemporaryDirectory(prefix="touqi_fill_") as tmp:
        atlas = bf.load_built_atlas(str(font_dir), 26)
        rec = next(r for r in atlas.records if chr(r.codepoint) == "∀")
        atlas.get_cell(rec.idx)[3, 3, 3] ^= 255
        bf.save_atlas(atlas, tmp, 26)
        bf.save_atlas(bf.load_built_atlas(str(font_dir), 18), tmp, 18)
        assert len(pixel_fill.check(Path(tmp))) == 1


def test_pixel_font_has_no_original_glyph() -> None:
    """원본 백업이 있는 PC 에서는 모든 글자를 원작 글꼴과 견줘요. 채운 글자가 아니어도 걸려야 해요."""
    import pixel_fill

    font_dir, original = material("fonts/built-size24"), ko_patch.discover_touqi_dir() / "backups" / "original"
    if not font_dir.is_dir() or not (original / "filemap.bin").is_file():
        print("  (건너뜀) 글꼴 폴더나 원본 백업이 없어요")
        return
    assert pixel_fill.check(font_dir, original) == []
    with tempfile.TemporaryDirectory(prefix="touqi_fill_") as tmp:
        bf.save_atlas(bf.load_built_atlas(str(font_dir), 26), tmp, 26)
        atlas, orig = bf.load_built_atlas(str(font_dir), 18), bf.load_atlas_from_packs(str(original), 18)
        put = {r.codepoint: r.idx for r in atlas.records}
        rec = next(r for r in orig.records if chr(r.codepoint) == "A")
        atlas.get_cell(put[rec.codepoint])[:] = orig.get_cell(rec.idx)  # 예전 `--keep-orig-18` 처럼 원작 그림을 옮긴 글자
        bf.save_atlas(atlas, tmp, 18)
        assert pixel_fill.check(Path(tmp)) == []  # 채운 글자의 약속만으로는 못 걸러요
        assert len(pixel_fill.check(Path(tmp), original)) == 1


def test_filled_marks_match_the_dot_text() -> None:
    """26칸 기호는 본문처럼 번짐 없는 점이고, 이모티콘 꺾쇠는 본문 꺾쇠와 같은 크기예요."""
    import pixel_fill

    font_dir = material("fonts/built-size24")
    if not font_dir.is_dir():
        print("  (건너뜀) fonts/built-size24 가 없어요")
        return
    atlas = bf.load_built_atlas(str(font_dir), 26)
    cell = {r.codepoint: atlas.get_cell(r.idx)[:, :, 3] for r in atlas.records}
    chars = [int(c[2:], 16) for c in json.loads(pixel_fill.LOCK.read_text(encoding="utf-8"))["chars"]]
    soft = [f"U+{cp:04X}" for cp in chars if not set(np.unique(cell[cp])) <= {0, 255}]
    assert not soft, f"번진 점이 남은 기호: {soft}"
    for small, text in ((0x02C2, "<"), (0x02C3, ">"), (0x02C5, "v")):
        assert np.array_equal(cell[small], cell[ord(text)]), text


def test_every_font_has_all_hangul_and_marks() -> None:
    for font in bake.FONTS:
        for variant in VARIANTS:
            for cell in (26, 18):
                # 18칸(저장 화면)은 한패의 글자 목록에 〈〉 가 원래 없어요
                marks = [c for c in MARKS if cell == 26 or c not in "〈〉"]
                lost = missing(cells(font, variant, cell), HANGUL + marks + LETTERS)
                assert not lost, f"{font.id}/{variant} {cell}칸에 없는 글자: {''.join(lost)}"


def test_face_marks_are_not_tiny() -> None:
    """이모티콘 얼굴에 쓰는 기호가 구석에 작게 찍히지 않아요."""
    for font in bake.FONTS:
        for variant in VARIANTS:
            got = cells(font, variant, 26)
            small = [f"U+{cp:04X}" for cp in bake.LOOKALIKE if np.ptp(np.nonzero(got[chr(cp)])[0]) < 7]
            assert not small, f"{font.id}/{variant} 에서 너무 작은 기호: {small}"


def test_no_blank_cell_at_all() -> None:
    for font in bake.FONTS:
        for variant in VARIANTS:
            for cell in (26, 18):
                blank = [f"U+{ord(c):04X}" for c, a in cells(font, variant, cell).items() if not a.any() and ord(c) not in bake.BLANK_OK]
                assert not blank, f"{font.id}/{variant} {cell}칸이 비었어요: {blank}"


def test_glyphs_stay_inside_their_width() -> None:
    """옆 칸 색이 비치거나 옆 글자를 덮지 않아요."""
    for font in bake.FONTS:
        for variant in VARIANTS:
            for ch, a in cells(font, variant, 26).items():
                assert not a[0].any() and not a[-1].any(), f"{font.id}/{variant} {ch}: 위아래 여백이 없어요"
                w = records(font.id, 26)[ch].w
                assert w == 26 or not a[:, w:].any(), f"{font.id}/{variant} {ch}: 자기 너비를 넘었어요"


def test_weights_and_sizes_differ_and_strokes_are_solid() -> None:
    for font in bake.FONTS:
        ink = {v: cells(font, v, 26) for v in VARIANTS}
        total = {v: sum(int(g[c].sum()) for c in HANGUL) for v, g in ink.items()}
        height = {v: np.mean([np.flatnonzero(g[c].any(axis=1)).size for c in HANGUL]) for v, g in ink.items()}
        assert total["bold"] > total["regular"] * 1.08, f"{font.id}: 굵게가 티가 안 나요 {total}"
        assert height["regular-large"] > height["regular"] * 1.08, f"{font.id}: 크게가 티가 안 나요 {height}"
        for v, g in ink.items():
            faint = [c for c in HANGUL if g[c].max() < 200]
            assert len(faint) <= 0, f"{font.id}/{v}: 흐린 글자 {len(faint)}개 {''.join(faint[:20])}"


def test_files_match_the_manifest_and_carry_their_license() -> None:
    manifest = json.loads(bake.MANIFEST.read_text(encoding="utf-8"))
    assert [e["id"] for e in manifest["fonts"]] == [*(f.id for f in bake.FONTS), bake.SHARED]
    import hashlib
    for e in manifest["fonts"]:
        root = bake.FONTS_DIR / e["id"]
        assert re.fullmatch("[a-z]+", e["id"])
        text = (root / "LICENSE.txt").read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE" in text.upper() and "Copyright" in text
        for name, want in e["sha256"].items():
            assert hashlib.sha256((root / name).read_bytes()).hexdigest() == want, f"{e['id']}/{name}"
        if e["id"] != bake.SHARED:
            assert (bake.LICENSE_DIR / e["id"] / "OFL.txt").read_text(encoding="utf-8") == text


def test_window_offers_exactly_the_baked_fonts() -> None:
    opt = next(o for o in settings.schema()["options"] if o["key"] == "font")
    offered = {v["value"]: v for v in opt["values"]}
    assert set(offered) == {"pixel", *(f.id for f in bake.FONTS)}
    for f in bake.FONTS:
        assert offered[f.id]["needs"] == f"fonts/{f.id}" and offered[f.id]["text"] == f.label
    previews = {p.name for p in bake.PREVIEW_DIR.glob("font-*.png")}
    assert previews == {"font-pixel.png", *(f"font-{f.id}-{v}.png" for f in bake.FONTS for v in VARIANTS)}
    assert all(Image.open(bake.PREVIEW_DIR / p).width <= 250 for p in previews), "견본 칸보다 넓어요"


def test_baked_phone_font_is_what_the_preset_uses() -> None:
    from qol import font_preset as fp
    for preset, (font, variant, fill) in fp.BAKED.items():
        files = fp._baked_files(preset)
        assert set(files) == set(fp.BITMAP_FONT_FILES)
        assert fill == next(f.fill for f in bake.FONTS if f.id == font) and variant in VARIANTS


def test_pixel_font_negative_spacing_safe_at_minus3() -> None:
    """도트 글꼴(built-size24)은 -3 에서 모든 한글 · ASCII 잉크가 1px 이상 떨어지고, -4 에서 닿아요."""
    font_dir = material("fonts/built-size24")
    if not font_dir.is_dir():
        print("  (건너뜀) fonts/built-size24 가 없어요")
        return
    atlas = bf.load_built_atlas(str(font_dir), 26)
    hangul = {chr(r.codepoint): atlas.get_cell(r.idx)[:, :, 3] >= 128 for r in atlas.records if 0xAC00 <= r.codepoint <= 0xD7A3}
    assert hangul
    min_left = min(int(np.flatnonzero(g.any(axis=0))[0]) for g in hangul.values() if g.any())
    max_right = max(int(np.flatnonzero(g.any(axis=0))[-1]) for g in hangul.values() if g.any())
    # -3(step=23): max_right(22) < 23 + min_left(1) - 1 (=23) 이라 외곽선 포함 1px 여백이 남아요
    assert 23 + min_left - max_right - 1 >= 1, (min_left, max_right)
    # -4(step=22): 여백이 0px 이 되어 옆 글자와 닿아요
    assert 22 + min_left - max_right - 1 <= 0, (min_left, max_right)


def test_runtime_in_the_fake_engine() -> None:
    os.environ["FONT_FILLS"] = json.dumps({f.id: f.fill for f in bake.FONTS})
    try:
        print("   ", run_node_suite(HERE / "font_suites.js"))
    finally:
        del os.environ["FONT_FILLS"]


def table() -> None:
    print("| 글꼴 | 한글 2,350 | 문장부호·숫자 %d | 영문 52 | 글꼴 자체에 없는 한글 | 메운 문장부호 |" % len(MARKS))
    print("|---|---|---|---|---|---|")
    for f in bake.FONTS:
        glyphs = {c: a for c, a in cells(f, "regular", 26).items()}
        face = bake.Face(ROOT / "fonts" / "source", f.regular, f.skip)
        own = lambda want: "".join(c for c in want if ord(c) not in face.cmap)  # noqa: E731
        print(f"| {f.label} | 빠짐 {len(missing(glyphs, HANGUL))} | 빠짐 {len(missing(glyphs, MARKS))} | "
              f"빠짐 {len(missing(glyphs, LETTERS))} | {len(own(HANGUL))} | {own(MARKS) or '없음'} |")


def main() -> int:
    sys.stdout.reconfigure(errors="backslashreplace")
    if "--table" in sys.argv:
        table()
        return 0
    failed = 0
    for name, fn in [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]:
        try:
            fn()
            print(f"[PASS] {name}")
        except AssertionError as err:
            failed += 1
            print(f"[FAIL] {name}: {err}")
    print(f"=== 글꼴: 실패 {failed} ===")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
