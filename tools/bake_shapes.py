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
import io
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "mods")]
import bake_fonts as bake  # noqa: E402
import build_font as bf  # noqa: E402
from build_look import write_outputs  # noqa: E402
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

ART_FONTS = {v[0]: v[1] for v in HD_FONTS.values()} | {"gowunbatang": bake._gf("gowunbatang/GowunBatang-Regular.ttf"), "kiranghaerang": bake.KIRANG}  # 그림 속 글자에 쓰는 글꼴


def shaped(canvas: np.ndarray, layer: dict, density: int) -> np.ndarray:
    """글을 기울여요(`turn` 도 · 시계 방향). 가운데는 그대로예요."""
    if not layer.get("turn"):
        return canvas
    big = Image.fromarray(canvas).resize((canvas.shape[1] * 3, canvas.shape[0] * 3), Image.Resampling.BICUBIC)
    big = big.rotate(-layer["turn"], Image.Resampling.BICUBIC, expand=True)
    size = tuple(math.ceil(v / 6) * 2 for v in big.size)
    out = Image.new("L", (size[0] * 3, size[1] * 3))
    out.paste(big, ((out.width - big.width) // 2, (out.height - big.height) // 2))
    return np.asarray(out.resize(size, Image.Resampling.LANCZOS))


def tall_text(font, layer: dict, density: int) -> bytes:
    """세로로 늘린 손글씨 제목 · 숫자. 글자마다 조금씩 삐뚤고(`seed`), `edge` 를 적으면 그만큼 굵은 테예요. 밑줄은 그림 높이의 0.72 자리예요."""
    import random

    big, px, k = 3, layer["size"] * density, layer["tall"]
    face, r = font.font_variant(size=px * big), random.Random(layer.get("seed", 0))
    grow = layer.get("edge", 0) * density
    x, spots = 0.0, []
    for ch in layer["text"]:
        spots.append((ch, x, r.uniform(-1.5, 1.5) * layer["size"] / 56, r.uniform(-2, 2)))
        x += face.getlength(ch) / big + layer.get("spacing", 0) * density
    side = math.ceil(px * 0.12 + 14 * density)
    w, h = math.ceil(x) + side * 2, math.ceil(px * k * 1.6 / 2) * 2
    base = h * 0.72
    canvas = np.zeros((h * big, w * big), np.uint8)
    for ch, at, dy, turn in spots:
        if ch == " ":
            continue
        one = Image.new("L", (int(px * big * 2), int(px * big * 2)))
        ImageDraw.Draw(one).text((px * big * 0.5, px * big * 1.5), ch, font=face, fill=255, anchor="ls")
        one = one.resize((one.width, round(one.height * k)), Image.Resampling.LANCZOS)
        ox, oy = px * big * 0.5, px * big * 1.5 * k
        one = one.rotate(-turn, Image.Resampling.BICUBIC, center=(ox, oy))
        left, top = round((side + at) * big - ox), round((base + dy * density) * big - oy)
        page = Image.new("L", (canvas.shape[1], canvas.shape[0]))
        page.paste(one, (left, top))
        np.maximum(canvas, np.asarray(page), out=canvas)
    if grow:
        import cv2

        far = cv2.distanceTransform((canvas < 128).astype(np.uint8), cv2.DIST_L2, 5)
        canvas = (np.clip(grow * big - far + 0.5, 0, 1) * 255).astype(np.uint8)
    data = io.BytesIO()
    Image.fromarray(canvas).resize((w, h), Image.Resampling.LANCZOS).save(data, format="PNG", optimize=True)
    return data.getvalue()


def bake_text(source_dir: Path, *, pending: dict[Path, bytes] | None = None) -> int:
    count = 0
    outputs = {} if pending is None else pending
    for shape_id, shape in shapes.load(strict=True).items():
        art_dir = shapes.HERE / shape_id / "art"
        for layer, density in wanted_text(shape):
            url = ART_FONTS[layer["font"]]
            face = bake.Face(source_dir, bake._src(url, **({"wght": layer.get("weight", 500)} if "[" in url else {})))
            px, gap = layer["size"] * density, layer.get("spacing", 0) * density
            font, glyphs, x = face.pil(px), [], 0.0
            if layer.get("tall"):
                outputs[art_dir / shapes.text_file(layer, density)] = tall_text(font, layer, density)
                count += 1
                continue
            for ch in layer["text"]:
                glyph = face.draw(ch, px)
                if glyph is None and ord(ch) not in bake.BLANK_OK:
                    raise ValueError(f"{shape_id}에 필요한 글자 U+{ord(ch):04X}가 글꼴에 없어요.")
                glyphs.append((glyph, round(x)))
                x += font.getlength(ch) + gap
            # 세로 가운데는 한글 기준이라 글자가 달라도 같은 높이에 놓여요
            box = face.draw("가", px)
            if box is None:
                raise ValueError(f"{shape_id}의 가림판 글꼴에 기준 글자가 없어요.")
            mid = box[2] + box[0].shape[0] / 2
            width, height = math.ceil(x - gap) + 4, math.ceil(px * 1.5) // 2 * 2
            if width <= 0 or height <= 0:
                raise ValueError(f"{shape_id}의 글자 크기와 자간을 확인해 주세요.")
            canvas = np.zeros((height, width), dtype=np.uint8)
            for got, at in glyphs:
                if got is None:
                    continue
                ink, left, top = got
                if ink.shape[0] > height or ink.shape[1] > width:
                    scale = min(width / ink.shape[1], height / ink.shape[0])
                    dims = (max(1, int(ink.shape[1] * scale)), max(1, int(ink.shape[0] * scale)))
                    ink = np.asarray(Image.fromarray(ink).resize(dims, Image.Resampling.LANCZOS))
                left, top = left + at + 2, round(top - mid + height / 2)
                left = min(max(left, 0), width - ink.shape[1])
                top = min(max(top, 0), height - ink.shape[0])
                part = canvas[top:top + ink.shape[0], left:left + ink.shape[1]]
                np.maximum(part, ink, out=part)
            canvas = shaped(canvas, layer, density)
            if not canvas.any():
                raise ValueError(f"{shape_id}의 글자 가림판이 비어 있어요.")
            data = io.BytesIO()
            Image.fromarray(canvas).save(data, format="PNG", optimize=True)
            outputs[art_dir / shapes.text_file(layer, density)] = data.getvalue()
            count += 1
    if pending is None:
        write_outputs(outputs)
    return count


def wanted_text(shape: dict) -> list[tuple[dict, int]]:
    return [(layer, shape["density"]) for art in shape["art"].values() for layer in shapes.flat_layers(art["layers"]) if layer["draw"] == "text"]


def bake_hd(source_dir: Path, *, pending: dict[Path, bytes] | None = None) -> None:
    outputs = {} if pending is None else pending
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
        if not records:
            raise ValueError(f"{folder}에 쓸 수 있는 글자가 없어요.")
        outputs[out / "52.xfi"] = bf.serialize_xfi(COLS, COLS, CELL, CELL, records)
        for n, page in enumerate(pages[:math.ceil(len(records) / per_page)], 1):
            outputs[out / f"52-{n}.png"] = bake.png_bytes(page)
        text = bake._license_text(source_dir, license_url, []).rsplit("\n\n" + "-" * 59, 1)[0]
        if not text.strip():
            raise ValueError(f"{folder}에 필요한 이용 허락 글이 비었어요.")
        note = "This bitmap font is a Modified Version: glyphs were rasterized into fixed cells.\n"
        outputs[out / "LICENSE.txt"] = f"{text}\n\n{'-' * 59}\n{note}".encode("utf-8")
        print(f"  {folder}: 글자 {len(records)}개 · {math.ceil(len(records) / per_page)}장 · 목록에만 있던 글자 {len(listed) - len(records)}개")
    if pending is None:
        write_outputs(outputs)


def check() -> list[str]:
    problems = []
    for shape_id, shape in shapes.load(strict=True).items():
        art_dir = shapes.HERE / shape_id / "art"
        have = {p.name for p in art_dir.glob("*.png")} if art_dir.is_dir() else set()
        want = {shapes.text_file(layer, d) for layer, d in wanted_text(shape)}
        used = want | {layer["file"] for art in shape["art"].values() for layer in shapes.flat_layers(art["layers"]) if layer.get("file")}
        problems += [f"{shape_id}: {n} 이 없어요" for n in sorted(used - have)] + [f"{shape_id}: {n} 은 아무도 안 써요" for n in sorted(have - used)]
        problems += [f"{shape_id}: {n} 그림이 손상됐어요" for n in sorted(used & have) if not shapes._intact_png(art_dir / n)]
    for folder in HD_FONTS:
        root = bake.FONTS_DIR / folder
        try:
            if not (root / "LICENSE.txt").read_text(encoding="utf-8-sig").strip():
                problems.append(f"{folder}: 글꼴 이용 허락 글이 비었어요")
            cols, rows, w, h, records = bf.parse_xfi_bytes((root / "52.xfi").read_bytes())
            if not cols or not rows or w != CELL or h != CELL or not records or any(
                r.idx != i or not 0 < r.w <= CELL or r.h != CELL for i, r in enumerate(records)
            ):
                raise ValueError("글꼴의 칸 정보가 잘못됐어요")
            want = {f"52-{n + 1}.png" for n in range(math.ceil(len(records) / (cols * rows)))}
            have = {p.name for p in root.glob("52-*.png")}
            problems.extend(f"{folder}: {name}이 없어요" for name in sorted(want - have))
            problems.extend(f"{folder}: {name}은 현재 판에서 쓰지 않아요" for name in sorted(have - want))
            for name in sorted(want & have):
                with Image.open(root / name) as page:
                    if page.format != "PNG" or page.size != (cols * CELL, rows * CELL):
                        problems.append(f"{folder}: {name}의 크기나 형식이 달라요")
                    page.verify()
        except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
            problems.append(f"{folder}: 글꼴 쪽과 허가 글을 확인해 주세요. {exc}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="꼴 스킨 재료 굽기")
    ap.add_argument("--fonts", action="store_true", help="또렷한 글꼴도 굽기")
    ap.add_argument("--check", action="store_true", help="굽지 않고 검사만")
    ap.add_argument("--source-dir", type=Path, default=bake.ROOT / "fonts" / "source")
    a = ap.parse_args(argv)
    try:
        if not a.check:
            pending: dict[Path, bytes] = {}
            count = bake_text(a.source_dir, pending=pending)
            if a.fonts:
                bake_hd(a.source_dir, pending=pending)
            write_outputs(pending)
            print(f"  그림 속 글자 {count}개를 구웠어요")
        problems = check()
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        print(f"꼴 스킨 재료를 확인해 주세요. {exc}", file=sys.stderr)
        return 1
    print("\n".join(problems) or "[OK] 꼴 스킨 재료가 다 있어요")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
