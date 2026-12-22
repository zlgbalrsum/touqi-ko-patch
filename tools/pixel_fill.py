#!/usr/bin/env python3
"""한패 도트 글꼴에서, 바탕 글꼴(Fusion Pixel)에 없는 글자를 공개 글꼴로 구워 채워요.

  python -B tools/bake_fonts.py --fetch     # 공개 글꼴을 공식 저장소에서 받아 둬요(지문 확인)
  python -B tools/pixel_fill.py             # fonts/built-size24 의 26칸 · 18칸을 채워요
  python -B tools/pixel_fill.py --check     # 굽지 않고, 채운 글자가 약속한 그림과 같은지만 봐요

약속
  - 원작 글꼴 그림은 쓰지 않아요. 글자 자리와 폭만 한패 글꼴 그대로 지켜서 줄바꿈이 안 바뀌어요.
  - SIL OFL 1.1 글꼴만 써요. 목록과 지문은 `bake_fonts.py`, 허가 글은 `fonts/licenses/noto-symbols/` 에 있어요.
  - 채운 글자와 그 그림의 지문을 `pixel_fill.json` 에 적어요. 배포 도구가 이것과 다르면 멈춰요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_fonts as bake  # noqa: E402
import build_font as bf  # noqa: E402

ROOT = bake.ROOT
FONT_DIR = ROOT / "fonts" / "built-size24"  # 배포에 쓰는 폴더. 여기를 채울 때만 약속(지문 · 허가 글)을 새로 적어요
LOCK = Path(__file__).with_name("pixel_fill.json")
BASE_TTF = "fusion-pixel-12px-monospaced-ko.ttf"
CELLS = (26, 18)
WEIGHT = 500  # 도트 획(2px)과 나란히 놓아 어울리는 굵기
INVISIBLE = frozenset({0xFE0E, 0xFE0F})  # 모양을 고르는 표시라 눈에 보이지 않는 글자예요


def fill_urls() -> tuple[str, ...]:
    return (*bake._FILL_KR["sans"], *bake._FILL_REST)


@lru_cache(maxsize=None)
def _faces(source_dir: Path) -> tuple[bake.Face, ...]:
    faces = tuple(bake.Face(source_dir, bake._src(u, wght=WEIGHT if "wght" in u else None)) for u in fill_urls())
    for face in faces[1:]:
        face.like = faces[0]
    return faces


def missing_chars(atlas: bf.XfiAtlas, ttf: Path) -> list[int]:
    """바탕 글꼴에 없는 글자. 예전에는 이 자리에 원작 글꼴 그림을 옮겨 놓았어요."""
    with TTFont(ttf, lazy=True) as tt:
        have = frozenset(tt.getBestCmap() or {})
    return [r.codepoint for r in atlas.records if r.codepoint not in have]


def _put(atlas: bf.XfiAtlas, rec: bf.XfiRecord, alpha: np.ndarray) -> None:
    cell = atlas.get_cell(rec.idx)
    cell[:, :, :3] = 0
    cell[:, :, 3] = alpha


def fill(atlas: bf.XfiAtlas, chars: list[int], source_dir: Path) -> dict[int, str]:
    """`chars` 를 공개 글꼴로 다시 그려요 → {글자: 쓴 글꼴 주소}. 하나라도 못 그리면 멈춰요."""
    cell, by_cp = atlas.cell_w, {r.codepoint: r for r in atlas.records}
    target = bake.INK_BOX[(cell, "normal")]
    used: dict[int, str] = {}
    for cp in chars:
        glyph = np.zeros((cell, cell), dtype=np.uint8)
        if cp not in INVISIBLE:
            for face, url in zip(_faces(source_dir), fill_urls()):
                if cp not in face.cmap:
                    continue
                px, mid_x, mid_y = face.fit(target)
                for k in range(20, 9, -1):  # 폭이 좁은 자리에서는 옆으로 눌러 넣지 않고 모양 그대로 작게 그려요
                    glyph, squeezed = bake._place(face, cp, cell, by_cp[cp].w, (px * k / 20, mid_x * k / 20, mid_y * k / 20))
                    if not squeezed:
                        break
                if glyph.any():
                    used[cp] = url
                    break
            else:
                raise SystemExit(f"공개 글꼴에서 못 찾은 글자예요: U+{cp:04X}")
        _put(atlas, by_cp[cp], glyph)
    return used


def _digest(atlas: bf.XfiAtlas, chars: list[int]) -> str:
    by_cp = {r.codepoint: r for r in atlas.records}
    h = hashlib.sha256()
    for cp in sorted(chars):
        h.update(cp.to_bytes(4, "little") + (atlas.get_cell(by_cp[cp].idx)[:, :, 3].tobytes() if cp in by_cp else b"-"))
    return h.hexdigest()


def fill_dir(font_dir: Path, source_dir: Path, ttf: Path | None = None) -> dict[int, dict[int, str]]:
    """폴더의 26칸 · 18칸을 채워요. 배포용 폴더면 `pixel_fill.json` · 허가 글도 새로 적어요."""
    ttf = ttf or source_dir / BASE_TTF
    chars: set[int] = set()
    used: dict[int, dict[int, str]] = {}
    digests: dict[str, str] = {}
    atlases = {cell: bf.load_built_atlas(str(font_dir), cell) for cell in CELLS}
    for cell, atlas in atlases.items():
        need = missing_chars(atlas, ttf)
        used[cell] = fill(atlas, need, source_dir)
        chars |= set(need)
    for cell, atlas in atlases.items():
        bf.save_atlas(atlas, str(font_dir), cell)
        digests[str(cell)] = _digest(atlas, sorted(chars))
    if font_dir.resolve() != FONT_DIR.resolve():
        return used
    LOCK.write_text(json.dumps({"chars": [f"U+{cp:04X}" for cp in sorted(chars)], "sha256": digests}, indent=1) + "\n",
                    encoding="utf-8", newline="\n")
    urls = {u for got in used.values() for u in got.values()}
    text = bake._license_text(source_dir, bake._gf("notosanskr/OFL.txt"), [u for u in fill_urls() if u in urls])
    lic = ROOT / "fonts" / "licenses" / "noto-symbols" / "OFL.txt"
    lic.parent.mkdir(parents=True, exist_ok=True)
    lic.write_text(text, encoding="utf-8", newline="\n")
    return used


def check(font_dir: Path) -> list[str]:
    """배포 전에 봐요. 다시 안 채운(원작 글꼴 그림이 남은) 글꼴 폴더면 여기서 걸려요. 글꼴 원본은 없어도 돼요."""
    want = json.loads(LOCK.read_text(encoding="utf-8"))
    chars = [int(c[2:], 16) for c in want["chars"]]
    problems = []
    for cell in CELLS:
        if _digest(bf.load_built_atlas(str(font_dir), cell), chars) != want["sha256"][str(cell)]:
            problems.append(f"도트 글꼴 {cell}칸에서 공개 글꼴로 채운 글자 {len(chars)}개가 약속과 달라요 — python tools/pixel_fill.py 를 돌려 주세요")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="도트 글꼴에 없는 글자를 공개 글꼴로 채우기")
    ap.add_argument("--font-dir", type=Path, default=FONT_DIR)
    ap.add_argument("--source-dir", type=Path, default=ROOT / "fonts" / "source")
    ap.add_argument("--check", action="store_true", help="굽지 않고 검사만")
    a = ap.parse_args(argv)
    if not a.check:
        for cell, used in fill_dir(a.font_dir, a.source_dir).items():
            print(f"  {cell}칸: {len(used)}자를 공개 글꼴로 채웠어요")
    problems = check(a.font_dir)
    print("\n".join(problems) or "[OK] 도트 글꼴에 원작 글꼴에서 옮겨 온 글자가 없어요")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
