#!/usr/bin/env python3
"""꼴 스킨 「종이와 패」(`mods/skins/realna/`)의 그림을 코드로 그려 구워요. 색은 없고 밝기만 있는 가림판이에요.

  python -B tools/bake_realna.py           # art/ 를 다시 구워요. 몇 번을 돌려도 같은 그림이에요
  python -B tools/bake_realna.py --check   # 굽지 않고, 지금 그림이 대본과 같은지만 봐요

자리와 크기는 960×540 좌표로 적고, 크게 그린 뒤 줄여서 모서리를 매끈하게 해요. 이름패 자리는 skin.json 의 name_tag 를 따라요.
도장의 七 은 저장소에 든 2배 명조(`mods/assets/fonts/notoserifhd` · Noto Serif KR · SIL OFL 1.1)에서 가져와요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import io
import json
import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SKIN = ROOT / "mods" / "skins" / "realna"
FONT = ROOT / "mods" / "assets" / "fonts" / "notoserifhd"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_font as bf  # noqa: E402

RAW = json.loads((SKIN / "skin.json").read_text(encoding="utf-8"))
D = RAW["density"]
S = 6  # 이만큼 크게 그려서 줄여요
K = D * S
WINDOW = (36, 20, 888, 146)  # 대화 창 종이의 x · y · 너비 · 높이(그림 안 자리)
TAG_AT = 36  # skin.json 에서 이름패 그림(64×160)을 놓는 x


class Plate:
    """크게 그린 뒤 줄이는 판 한 장."""

    def __init__(self, w: float, h: float):
        self.size = (round(w * D), round(h * D))
        self.big = Image.new("L", (self.size[0] * S, self.size[1] * S), 0)
        self.draw = ImageDraw.Draw(self.big)

    def poly(self, points: list, fill: int = 255) -> "Plate":
        self.draw.polygon([(x * K, y * K) for x, y in points], fill=fill)
        return self

    def rect(self, x: float, y: float, w: float, h: float, fill: int = 255) -> "Plate":
        self.draw.rectangle((round(x * K), round(y * K), round((x + w) * K) - 1, round((y + h) * K) - 1), fill=fill)
        return self

    def disc(self, x: float, y: float, r: float, fill: int = 255) -> "Plate":
        self.draw.ellipse(((x - r) * K, (y - r) * K, (x + r) * K - 1, (y + r) * K - 1), fill=fill)
        return self

    def ring(self, shape, width: float) -> "Plate":
        """바깥 꼴에서 안쪽 꼴을 파내서, 비스듬한 변도 곧은 변과 굵기가 같은 테를 그려요."""
        return self.poly(shape(0)).poly(shape(width), 0)

    def done(self) -> Image.Image:
        return self.big.resize(self.size, Image.Resampling.BOX)


def cut(x: float, y: float, w: float, h: float, c: float):
    """모서리를 비스듬히 딴 네모. 돌려주는 함수에 줄일 만큼을 넣어요."""
    def at(i: float) -> list:
        a, b, e, f, k = x + i, y + i, x + w - i, y + h - i, c - i * (2 - math.sqrt(2))
        return [(a + k, b), (e - k, b), (e, b + k), (e, f - k), (e - k, f), (a + k, f), (a, f - k), (a, b + k)]
    return at


def step(x: float, y: float, w: float, h: float, c: float):
    """모서리가 ㄱ 자로 한 단 들어간 네모. 옛 문서의 테 모양이에요."""
    def at(i: float) -> list:
        a, b, e, f = x + i, y + i, x + w - i, y + h - i
        return [(a + c, b), (e - c, b), (e - c, b + c), (e, b + c), (e, f - c), (e - c, f - c), (e - c, f), (a + c, f), (a + c, f - c), (a, f - c), (a, b + c), (a + c, b + c)]
    return at


def shade(plate: Image.Image, blur: float, down: float) -> Image.Image:
    return ImageChops.offset(plate, 0, round(down * D)).filter(ImageFilter.GaussianBlur(blur * D))


def window() -> dict[str, Image.Image]:
    x, y, w, h = WINDOW
    paper = cut(x, y, w, h, 13)
    body = Plate(960, 180).poly(paper(0)).done()
    line = Plate(960, 180).ring(paper, 2).done()
    frame = Plate(960, 180).ring(step(x + 8, y + 8, w - 16, h - 16, 9), 1)
    for cx in (x + 12, x + w - 12):  # 모서리마다 못 자국 하나
        for cy in (y + 12, y + h - 12):
            frame.rect(cx - 2, cy - 2, 4, 4)

    # 한지의 결: 짧고 가는 닥 섬유를 드문드문 흩어요
    fiber, dice = Plate(960, 180), random.Random(77)
    for _ in range(330):
        px, py, turn = dice.uniform(x, x + w), dice.uniform(y, y + h), dice.uniform(-0.5, 0.5)
        points = []
        for _ in range(dice.randint(4, 9)):
            points.append((px * K, py * K))
            px, py = px + math.cos(turn) * 3.2, py + math.sin(turn) * 3.2
            turn += dice.uniform(-0.35, 0.35)
        fiber.draw.line(points, fill=dice.randint(60, 190), width=round(0.8 * K), joint="curve")
    fiber = ImageChops.multiply(fiber.done(), body)

    # 가장자리로 갈수록 가라앉아요. 글이 놓이는 가운데는 고르게 둬요
    middle = Plate(960, 180).rect(x + 26, y + 16, w - 52, h - 44).done().filter(ImageFilter.GaussianBlur(15 * D))
    return {
        "window-shade": shade(body, 5, 3), "window-body": body, "window-fiber": fiber,
        "window-depth": ImageChops.multiply(ImageChops.invert(middle), body), "window-line": line, "window-inner": frame.done(),
    }


def tag() -> dict[str, Image.Image]:
    """매단 이름패. 글자 칸은 skin.json 의 name_tag.left 이고, 위에 끈 구멍 · 아래에 뾰족한 끝을 붙여요."""
    x, y, w, h = RAW["name_tag"]["left"]
    x, y = x - TAG_AT, y - 360
    top, low = y - 25, y + h + 6

    def shape(i: float) -> list:
        mid, k = x + w / 2, 8 - i * 0.586
        return [(x + i + k, top + i), (x + w - i - k, top + i), (x + w - i, top + i + k), (x + w - i, low - i * 0.23), (mid, low + 13 - i * 1.16), (x + i, low - i * 0.23), (x + i, top + i + k)]

    body = Plate(64, 160).poly(shape(0)).done()
    mid = x + w / 2
    cap = Plate(64, 160).poly(shape(0)).rect(0, top + 21, 64, 160, 0).disc(mid, top + 11, 4.5, 0).done()
    line = Plate(64, 160).ring(shape, 1.5).rect(x, top + 21, w, 1.5)
    line.disc(mid, top + 11, 5.5).disc(mid, top + 11, 4, 0)
    return {"tag-shade": shade(body, 3, 2), "tag-body": body, "tag-cap": cap, "tag-line": line.done()}


def glyph(ch: str) -> Image.Image:
    """2배 명조 글꼴 판에서 글자 하나를 잉크에 딱 맞게 오려요."""
    cols, rows, cell, _high, records = bf.parse_xfi_bytes((FONT / "52.xfi").read_bytes())[:5]
    i = next(n for n, r in enumerate(records) if r.codepoint == ord(ch))
    page, rest = divmod(i, cols * rows)
    with Image.open(FONT / f"52-{page + 1}.png") as im:
        got = im.convert("RGBA").getchannel("A")
        left, top = rest % cols * cell, rest // cols * cell
        got = got.crop((left, top, left + cell, top + cell))
    return got.crop(got.getbbox())


def seal() -> dict[str, Image.Image]:
    """창 끝의 도장. 손으로 찍은 것처럼 살짝 기울여요."""
    lean = lambda im: im.rotate(4, Image.Resampling.BICUBIC)  # noqa: E731
    box = Plate(30, 30)
    box.draw.rounded_rectangle((3 * K, 3 * K, 27 * K, 27 * K), radius=3 * K, fill=255)
    mark = Image.new("L", box.big.size, 0)
    ink = glyph("七")
    k = 16.5 * K / max(ink.size)
    ink = ink.resize((round(ink.width * k), round(ink.height * k)), Image.Resampling.BICUBIC)
    mark.paste(ink, ((mark.width - ink.width) // 2, (mark.height - ink.height) // 2))
    rim = Plate(30, 30)
    rim.draw.rounded_rectangle((5 * K, 5 * K, 25 * K, 25 * K), radius=1.5 * K, outline=150, width=round(0.9 * K))
    mark = ImageChops.lighter(mark, rim.big)
    return {"seal": lean(box.big).resize(box.size, Image.Resampling.BOX), "seal-mark": lean(mark).resize(box.size, Image.Resampling.BOX)}


def face() -> dict[str, Image.Image]:
    """머리 그림이 들어가는 동그란 틀. 원작 자리(167×166)와 같은 크기예요."""
    cx, cy = 83.5, 83
    body = Plate(167, 166).disc(cx, cy, 72).done()
    middle = Plate(167, 166).disc(cx, cy, 62).done().filter(ImageFilter.GaussianBlur(9 * D))
    return {
        "face-rim": Plate(167, 166).disc(cx, cy, 82).done(),
        "face-body": body, "face-depth": ImageChops.multiply(ImageChops.invert(middle), body),
        "face-line": Plate(167, 166).disc(cx, cy, 82).disc(cx, cy, 80, 0).disc(cx, cy, 74.5).disc(cx, cy, 73, 0).done(),
    }


def plaque(w: float, h: float, top: float, tall: float, cell: float, name: str) -> dict[str, Image.Image]:
    """선택지 패 한 벌. 번호 칸이 있으면(cell) 오른쪽만, 없으면 양쪽 끝이 뾰족해요. 그림 크기는 원작과 같게 두고 패는 그 안에 그려요."""
    tip, mid, end = tall * 0.3, top + tall / 2, top + tall

    def shape(i: float) -> list:
        k = i * 0.75
        right = [(w - tip - k, top + i), (w - i * 1.16, mid), (w - tip - k, end - i)]
        return right + ([(i, end - i), (i, top + i)] if cell else [(tip + k, end - i), (i * 1.16, mid), (tip + k, top + i)])

    def chevron(plate: Plate, flip: bool) -> Plate:
        points = [(w - tip - 14, top), (w - tip, top), (w, mid), (w - tip, end), (w - tip - 14, end), (w - 14, mid)]
        return plate.poly([(w - x, y) for x, y in points] if flip else points)

    body = Plate(w, h).poly(shape(0)).done()
    point = chevron(Plate(w, h), False)
    point = point.rect(0, top, 5, tall) if cell else chevron(point, True)
    out = {
        f"{name}-body": body, f"{name}-line": Plate(w, h).ring(shape, 1.5).done(),
        f"{name}-on": ImageChops.multiply(point.done(), body), f"{name}-on-line": Plate(w, h).ring(shape, 2).done(),
    }
    if cell:
        out[f"{name}-cell"] = ImageChops.multiply(Plate(w, h).rect(0, top, cell, tall).done(), body)
        out[f"{name}-rule"] = Plate(w, h).rect(cell - 0.5, top + 9, 1, tall - 18).done()
    return out


def choice() -> dict[str, Image.Image]:
    return plaque(450, 60, 5, 50, 44, "choice") | plaque(400, 50, 3, 44, 0, "choice-flat") | plaque(228, 60, 7, 46, 0, "choice-short")


def coins() -> dict[str, Image.Image]:
    """남은 시간. 원작은 동그라미 여섯이고, 여기서는 네모 구멍이 뚫린 지전 엽전 여섯이에요. 자리와 간격은 원작과 같고, 바로 아래 대화 창에 안 닿게 조금 작아요."""
    w, h, r = 284, 36, 12.5
    back, ring, full = Plate(w, h), Plate(w, h), Plate(w, h)
    for n in range(6):
        x, y = 18 + n * 49.6, 14.5
        back.disc(x, y, r + 1.5)
        ring.disc(x, y, r).disc(x, y, r - 1.5, 0).rect(x - 4.5, y - 4.5, 9, 9).rect(x - 3, y - 3, 6, 6, 0)
        full.disc(x, y, r).disc(x, y, r - 2, 0).disc(x, y, r - 3.5).rect(x - 5.5, y - 5.5, 11, 11, 0).rect(x - 4, y - 4, 8, 8).rect(x - 2.5, y - 2.5, 5, 5, 0)
    return {"coin-back": back.done(), "coin-ring": ring.done(), "coin-full": full.done()}


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(errors="backslashreplace")
    art = SKIN / "art"
    made = window() | tag() | seal() | face() | choice() | coins()
    wrong = [p.name for p in art.glob("*.png") if p.stem not in made]
    if argv == ["--check"]:
        for name, im in made.items():
            fp = art / f"{name}.png"
            if not fp.is_file() or Image.open(io.BytesIO(fp.read_bytes())).convert("L").tobytes() != im.tobytes():
                wrong.append(fp.name)
    else:
        art.mkdir(parents=True, exist_ok=True)
        for name, im in made.items():
            im.save(art / f"{name}.png", optimize=True)
        print(f"  그림 {len(made)}장을 구웠어요")
    print("대본과 다른 그림이에요: " + ", ".join(sorted(wrong)) if wrong else "[OK] 그림이 대본과 같아요")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
