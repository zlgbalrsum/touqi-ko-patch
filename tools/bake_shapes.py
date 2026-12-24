#!/usr/bin/env python3
"""꼴 스킨(`mods/skins/<이름표>/`)의 재료를 미리 구워요. 만드는 PC 에서만 돌리고, 구운 것을 저장소에 넣어요.

  python -B tools/bake_shapes.py                 # 그림 속 글자(draw: text)를 가림판으로 굽기
  python -B tools/bake_shapes.py --fonts         # 대사에 쓰는 또렷한 글꼴(52칸 · 글자마다 제 폭)도 굽기
  python -B tools/bake_shapes.py --check         # 굽지 않고, 빠지거나 남은 것이 있는지만 보기

글꼴 원본은 `python -B tools/bake_fonts.py --fetch` 가 공식 저장소에서 받아 둔 것(SIL OFL 1.1)을 써요. `--source-dir` 로 다른 자리를 줄 수 있어요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "mods")]
import bake_fonts as bake  # noqa: E402
import build_font as bf  # noqa: E402
from skins import shapes  # noqa: E402

CELL = 52  # 게임 글자 칸(26)의 두 배
PAD = 2  # 외곽선이 옆 칸에 안 잘리게 왼쪽에 비워 두는 칸
INK = 43.0  # 한글이 칸 안에서 차지할 넓이
COLS = 39
# 폴더 이름 → (본문 글꼴, 굵기, 허가 글)
HD_FONTS = {
    "notosanshd": ("notosans", bake._NSK, 480, bake._gf("notosanskr/OFL.txt")),
    "notoserifhd": ("notoserif", bake._NSR, 560, bake._gf("notoserifkr/OFL.txt")),
}


def bake_text(source_dir: Path) -> int:
    count = 0
    for shape_id, shape in shapes.load().items():
        art_dir = shapes.HERE / shape_id / "art"
        for layer, density in wanted_text(shape):
            url = {v[0]: v[1] for v in HD_FONTS.values()}[layer["font"]]
            face = bake.Face(source_dir, bake._src(url, wght=layer.get("weight", 500)))
            px, gap = layer["size"] * density, layer.get("spacing", 0) * density
            font, glyphs, x = face.pil(px), [], 0.0
            for ch in layer["text"]:
                glyphs.append((face.draw(ch, px), round(x)))
                x += font.getlength(ch) + gap
            # 세로 가운데는 한글 기준이라 글자가 달라도 같은 높이에 놓여요
            box = face.draw("가", px)
            mid = box[2] + box[0].shape[0] / 2
            width, height = math.ceil(x - gap) + 4, math.ceil(px * 1.5) // 2 * 2
            canvas = np.zeros((height, width), dtype=np.uint8)
            for got, at in glyphs:
                if got is None:
                    continue
                ink, left, top = got
                left, top = left + at + 2, round(top - mid + height / 2)
                left = min(max(left, 0), width - ink.shape[1])
                part = canvas[top:top + ink.shape[0], left:left + ink.shape[1]]
                np.maximum(part, ink, out=part)
            art_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray(canvas).save(art_dir / shapes.text_file(layer, density), optimize=True)
            count += 1
    return count


def wanted_text(shape: dict) -> list[tuple[dict, int]]:
    return [(layer, shape["density"]) for art in shape["art"].values() for layer in art["layers"] if layer["draw"] == "text"]


def bake_hd(source_dir: Path) -> None:
    for folder, (base, url, weight, license_url) in HD_FONTS.items():
        face = bake.Face(source_dir, bake._src(url, wght=weight))
        px, _mid_x, mid_y = face.fit(INK)
        font = face.pil(px)
        # 글자 목록은 같은 글꼴의 26칸 판과 같아요. 이 글꼴에 없는 글자는 빼 두면 게임이 도트 글자로 그려요
        listed = bf.parse_xfi_bytes((bake.FONTS_DIR / base / "26.xfi").read_bytes())[4]
        cps = [r.codepoint for r in listed if r.codepoint in face.cmap or r.codepoint == 0x20]
        per_page = COLS * COLS
        pages = [np.zeros((COLS * CELL, COLS * CELL), dtype=np.uint8) for _ in range(math.ceil(len(cps) / per_page))]
        records = []
        for cp in cps:
            ch, i = chr(cp), len(records)
            adv = round(font.getlength(ch))
            got = face.draw(ch, px)
            if got is None and cp not in bake.BLANK_OK:
                continue
            if got is not None:
                ink, x, y = got
                left, top = x + PAD, round(CELL / 2 - mid_y) + y
                if ink.shape[1] > CELL - PAD * 2 or ink.shape[0] > CELL - 4:  # 칸보다 큰 기호는 모양 그대로 줄여요
                    k = min((CELL - PAD * 2) / ink.shape[1], (CELL - 4) / ink.shape[0])
                    ink = np.asarray(Image.fromarray(ink).resize((max(1, int(ink.shape[1] * k)), max(1, int(ink.shape[0] * k))), Image.Resampling.LANCZOS))
                left = min(max(left, 1), CELL - 1 - ink.shape[1])
                top = min(max(top, 2), CELL - 2 - ink.shape[0])
                page, rest = divmod(i, per_page)
                r, c = rest // COLS * CELL, rest % COLS * CELL
                pages[page][r + top:r + top + ink.shape[0], c + left:c + left + ink.shape[1]] = np.rint(ink / 17).astype(np.uint8) * 17
            records.append(bf.XfiRecord(i, min(max(adv, 6), CELL), CELL, cp))
        out = bake.FONTS_DIR / folder
        out.mkdir(parents=True, exist_ok=True)
        (out / "52.xfi").write_bytes(bf.serialize_xfi(COLS, COLS, CELL, CELL, records))
        for n, page in enumerate(pages[:math.ceil(len(records) / per_page)], 1):
            (out / f"52-{n}.png").write_bytes(bake.png_bytes(page))
        text = bake._license_text(source_dir, license_url, []).rsplit("\n\n" + "-" * 59, 1)[0]
        note = "This bitmap font is a Modified Version: glyphs were rasterized into fixed cells.\n"
        (out / "LICENSE.txt").write_text(f"{text}\n\n{'-' * 59}\n{note}", encoding="utf-8", newline="\n")
        size = sum(p.stat().st_size for p in out.iterdir())
        print(f"  {folder}: 글자 {len(records)}개 · {len(pages)}장 · {size / 1e6:.2f}MB · 목록에만 있던 글자 {len(listed) - len(records)}개")


def check() -> list[str]:
    problems = []
    for shape_id, shape in shapes.load().items():
        art_dir = shapes.HERE / shape_id / "art"
        have = {p.name for p in art_dir.glob("*.png")} if art_dir.is_dir() else set()
        want = {shapes.text_file(layer, d) for layer, d in wanted_text(shape)}
        used = want | {layer["file"] for art in shape["art"].values() for layer in art["layers"] if layer["draw"] == "mask"}
        problems += [f"{shape_id}: {n} 이 없어요" for n in sorted(used - have)] + [f"{shape_id}: {n} 은 아무도 안 써요" for n in sorted(have - used)]
    for folder in HD_FONTS:
        root = bake.FONTS_DIR / folder
        if not (root / "52.xfi").is_file() or not (root / "LICENSE.txt").is_file():
            problems.append(f"{folder}: 구운 글꼴이 없어요")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="꼴 스킨 재료 굽기")
    ap.add_argument("--fonts", action="store_true", help="또렷한 글꼴도 굽기")
    ap.add_argument("--check", action="store_true", help="굽지 않고 검사만")
    ap.add_argument("--source-dir", type=Path, default=bake.ROOT / "fonts" / "source")
    a = ap.parse_args(argv)
    if not a.check:
        print(f"  그림 속 글자 {bake_text(a.source_dir)}개를 구웠어요")
        if a.fonts:
            bake_hd(a.source_dir)
    problems = check()
    print("\n".join(problems) or "[OK] 꼴 스킨 재료가 다 있어요")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
