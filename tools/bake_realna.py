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

sys.path.insert(0, str(ROOT / "mods"))
from skins import screens  # noqa: E402

RAW = json.loads((SKIN / "skin.json").read_text(encoding="utf-8"))
D = RAW["density"]
S = 6  # 이만큼 크게 그려서 줄여요
K = D * S
WINDOW = (36, 20, 888, 146)  # 대화 창 종이의 x · y · 너비 · 높이(그림 안 자리)
UP = 25  # 이름패가 원작 창 그림(180)보다 위로 더 올라와서, 창 그림을 이만큼 키워 위로 올려 놓아요
TAG_AT, TAG = 36, (64, 187)  # 이름패 그림을 놓는 x 와 크기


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

    def draw_line(self, points: list, width: float) -> "Plate":
        self.draw.line([(x * K, y * K) for x, y in points], fill=255, width=round(width * K), joint="curve")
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
    x, y = x - TAG_AT, y - 360 + UP
    top, low = y - 25, y + h + 6

    def shape(i: float) -> list:
        mid, k = x + w / 2, 8 - i * 0.586
        return [(x + i + k, top + i), (x + w - i - k, top + i), (x + w - i, top + i + k), (x + w - i, low - i * 0.23), (mid, low + 13 - i * 1.16), (x + i, low - i * 0.23), (x + i, top + i + k)]

    body = Plate(*TAG).poly(shape(0)).done()
    mid = x + w / 2
    cap = Plate(*TAG).poly(shape(0)).rect(0, top + 21, *TAG, 0).disc(mid, top + 11, 4.5, 0).done()
    line = Plate(*TAG).ring(shape, 1.5).rect(x, top + 21, w, 1.5)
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


def pennant() -> dict[str, Image.Image]:
    """메뉴 단추. 아래 가운데가 뾰족한 패예요."""
    w, h = 218, 70

    def shape(i: float) -> list:
        return [(3 + i, 3 + i), (w - 3 - i, 3 + i), (w - 3 - i, 55 - i * 0.9), (w / 2, 67 - i * 1.02), (3 + i, 55 - i * 0.9)]

    return {"pennant-shade": shade(Plate(w, h).poly(shape(1)).done(), 1.2, 1), "pennant-body": Plate(w, h).poly(shape(0)).done(), "pennant-line": Plate(w, h).ring(shape, 1.5).done()}


def arrow() -> dict[str, Image.Image]:
    """쪽을 넘기는 꺾은 선."""
    left = Plate(10, 16).draw_line([(8, 2), (2, 8), (8, 14)], 1.8).done()
    return {"arrow-left": left, "arrow-right": left.transpose(Image.Transpose.FLIP_LEFT_RIGHT)}


FONT_NAME = "notoserif"


def mask(role: str, file: str, rect: list | None = None, alpha: float = 1) -> dict:
    return {"draw": "mask", "role": role} | ({"alpha": alpha} if alpha != 1 else {}) | {"file": f"{file}.png"} | ({"rect": rect} if rect else {})


def paper(x: float, y: float, w: float, h: float, c: float = 11, inner: bool = True) -> list:
    """대화 창과 같은 종이 한 장. 크기가 저마다 달라서 상자로 겹쳐 그려요."""
    out = [
        {"draw": "box", "role": "desk", "alpha": 0.4, "rect": [x - 2, y - 1, w + 4, h + 5], "cut": c + 1},
        {"draw": "box", "role": "paper", "alpha": 0.97, "rect": [x, y, w, h], "cut": c},
        {"draw": "gradient", "role": "desk", "rect": [x + 2, y + round(h * 0.6), w - 4, h - round(h * 0.6) - c], "to": [0, 0.35], "dir": "down"},
        {"draw": "frame", "role": "line", "rect": [x, y, w, h], "cut": c, "width": 2},
    ]
    if inner:
        out.append({"draw": "frame", "role": "pair", "alpha": 0.5, "rect": [x + 8, y + 8, w - 16, h - 16], "cut": c - 3, "width": 1})
    return out


def stamp(x: float, y: float) -> list:
    return [mask("pair", "seal", [x, y, 30, 30]), mask("paper", "seal-mark", [x, y, 30, 30])]


def windows() -> tuple[dict, dict]:
    """대화 창 넷과 생방송 창. 이름패가 있는 쪽이 달라요."""
    def sheet(y: int, tag: int | None, seal_x: int) -> list:
        at = [0, y, 960, 180]
        out = [mask("desk", "window-shade", at, 0.45), mask("paper", "window-body", at, 0.96), mask("soft", "window-fiber", at, 0.55),
               mask("desk", "window-depth", at, 0.5), mask("line", "window-line", at), mask("pair", "window-inner", at, 0.5), *stamp(seal_x, y + 120)]
        if tag is not None:
            rect = [tag, y - UP, *TAG]
            out += [mask("desk", "tag-shade", rect, 0.7), mask("soft", "tag-body", rect), mask("pair", "tag-cap", rect), mask("pair", "tag-line", rect)]
        return out

    ring = [100, 300, 167, 166]
    left, right = TAG_AT, round(RAW["name_tag"]["right"][0] - RAW["name_tag"]["left"][0]) + TAG_AT
    face = [mask("desk", "face-rim", ring), mask("accent", "face-body", ring), mask("desk", "face-depth", ring, 0.55), mask("pair", "face-line", ring)]
    size = [960, 180 + UP]
    art = {"window": {"size": size, "layers": sheet(UP, None, 873)}, "window-left": {"size": size, "layers": sheet(UP, left, 873)},
           "window-right": {"size": size, "layers": sheet(UP, right, 826)}, "window-face": {"size": [960, 540], "layers": sheet(360, left, 873) + face}}
    images = {}
    for n, name in enumerate(("window", "window-left", "window-right")):
        images[f"Graphics/Half/对话框{n}.png"] = {"art": name, "part": "dialog", "at": [0, -UP], "window": True}
        x, y = screens.LIVE_AT["window"]
        images[f"Graphics/Half/直播对话框{n}.png"] = {"art": name, "part": "dialog", "at": [x, y - UP], "window": True}
    for side, name in (("A", "choice-flat"), ("B", "choice-flat-on")):
        images[f"Graphics/Button/直播选择框{side}.png"] = {"art": name, "part": "choice"}
    return art, images


class Kit(screens.Kit):
    """「종이와 패」 — 온 화면이 모서리를 딴 종이이고, 누르는 것은 모두 패예요. 자리는 원작 그대로예요."""

    def words(self, words, role, center, size, anchor="center"): return screens.text(words, role, center, size, FONT_NAME, 700, anchor)

    def label(self, w, h, words, on, size):
        fill, ink = ("accent", "onAccent") if on else ("soft", "text")
        return [{"draw": "box", "role": fill, "rect": [2, 2, w - 4, h - 4], "cut": 7}, {"draw": "frame", "role": "pair" if on else "line", "rect": [2, 2, w - 4, h - 4], "cut": 7, "width": 1.5},
                self.words(words, ink, (w / 2, h / 2), size)]

    def menu_page(self):
        return paper(32, 62, 881, 416) + [
            {"draw": "gradient", "role": "pair", "rect": [52, 88.5, 736, 1.5], "to": [0.9, 0.1], "dir": "right"},
            *stamp(54, 434), self.words("메뉴", "text", (92, 449), 25, "left")]

    def menu_button(self, n, words, on):
        fill, line, ink = ("accent", "pair", "onAccent") if on else ("soft", "line", "text")
        return 218, 70, [mask("desk", "pennant-shade", alpha=0.6), mask(fill, "pennant-body"), mask(line, "pennant-line"), self.words(words, ink, (109, 31), 24)]

    def menu_back(self): return 99, 32, self.label(99, 32, "돌아가기", False, 16)

    def save_page(self):
        return paper(27, 32, 907, 475) + [*stamp(46, 50), self.words("저장 기록", "text", (84, 65), 25, "left"),
                                         {"draw": "gradient", "role": "pair", "rect": [196, 64, 716, 1.5], "to": [0.9, 0.1], "dir": "right"}]

    def save_slot(self):
        return 204, 165, [
            {"draw": "box", "role": "desk", "alpha": 0.9, "rect": [0, 0, 204, 165]},
            {"draw": "box", "role": "soft", "rect": [1, 115, 202, 49]},
            {"draw": "box", "role": "pair", "alpha": 0.8, "rect": [1, 114, 202, 1.5]},
            {"draw": "box", "role": "line", "alpha": 0.6, "rect": [8, 141.5, 188, 1]},
            {"draw": "frame", "role": "line", "rect": [0, 0, 204, 165], "width": 1.5},
        ]

    def save_arrow(self, left):
        return 45, 48, [{"draw": "box", "role": "soft", "rect": [4, 5, 37, 38], "cut": 6}, {"draw": "frame", "role": "line", "rect": [4, 5, 37, 38], "cut": 6, "width": 1.5},
                        mask("text", "arrow-left" if left else "arrow-right", [17 if left else 18, 16, 10, 16])]

    def save_back(self, on): return 164, 48, self.label(164, 48, "돌아가기", on, 20), [752, 240]

    def setting_page(self):
        out = paper(34, 30, 895, 358) + stamp(54, 48)
        out += [self.words(t, "text", (196, y), 21, "right") for t, y in screens.SETTING_ROWS]
        out += [self.words(t, "text", (602, y), 18, "right") for t, y in screens.SETTING_TOGGLES]
        out += [{"draw": "gradient", "role": "pair", "rect": [60, y, 440, 1], "to": [0.7, 0.1], "dir": "right"} for y in (156, 254)]
        return out + [{"draw": "box", "role": "line", "alpha": 0.7, "rect": r} for r in ([514, 58, 1, 302], [700, 58, 1, 302], [530, 207, 154, 1])]

    def setting_slider(self, full): return [mask("pair", "coin-full")] if full else [mask("desk", "coin-back", alpha=0.8), mask("line", "coin-ring")]

    def setting_toggle(self, on):
        out = [{"draw": "box", "role": "desk", "alpha": 0.8, "rect": [12, 12, 30, 30], "cut": 6}, {"draw": "frame", "role": "pair" if on else "line", "rect": [12, 12, 30, 30], "cut": 6, "width": 1.5}]
        return 55, 54, out + ([{"draw": "box", "role": "pair", "rect": [19, 19, 16, 16], "cut": 4}] if on else [])

    def setting_button(self, words, n): return 176, 52, self.label(176, 52, words, False, 21), [728, 66 + n * 62]

    def log_page(self):
        return paper(243, 34, 469, 473) + [{"draw": "box", "role": "soft", "rect": [730, 40, 46, 150], "cut": 8}, {"draw": "frame", "role": "pair", "rect": [730, 40, 46, 150], "cut": 8, "width": 1.5},
                                         *[self.words(c, "text", (753, y), 24) for c, y in zip("대사기록", (64, 95, 135, 166))]]

    def log_close(self): return 63, 134, [{"draw": "box", "role": "soft", "rect": [3, 3, 57, 40], "cut": 7}, {"draw": "frame", "role": "line", "rect": [3, 3, 57, 40], "cut": 7, "width": 1.5}, self.words("닫기", "text", (31.5, 23), 18)]

    def ghost(self):
        return [mask("desk", "window-shade", [0, 352, 960, 180], 0.45), mask("paper", "window-body", [0, 352, 960, 180], 0.96), mask("soft", "window-fiber", [0, 352, 960, 180], 0.55),
                mask("desk", "window-depth", [0, 352, 960, 180], 0.5), mask("line", "window-line", [0, 352, 960, 180]), mask("pair", "window-inner", [0, 352, 960, 180], 0.5), *stamp(873, 472)]


def skin_json() -> bytes:
    art, images = windows()
    RAW["art"] |= art
    RAW["images"] |= images
    return screens.skin_json(SKIN / "skin.json", Kit(), art, images)


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(errors="backslashreplace")
    art = SKIN / "art"
    made = window() | tag() | seal() | face() | choice() | coins() | pennant() | arrow()
    wrong = [p.name for p in art.glob("*.png") if p.stem not in made and not p.stem.startswith("text-")]
    if argv == ["--check"]:
        for name, im in made.items():
            fp = art / f"{name}.png"
            if not fp.is_file() or Image.open(io.BytesIO(fp.read_bytes())).convert("L").tobytes() != im.tobytes():
                wrong.append(fp.name)
        if (SKIN / "skin.json").read_bytes().replace(b"\r\n", b"\n") != skin_json():
            wrong.append("skin.json")
    else:
        art.mkdir(parents=True, exist_ok=True)
        for name, im in made.items():
            im.save(art / f"{name}.png", optimize=True)
        (SKIN / "skin.json").write_bytes(skin_json())
        print(f"  그림 {len(made)}장을 구웠어요. 그림 속 글자는 tools/bake_shapes.py 가 구워요")
    print("대본과 다른 그림이에요: " + ", ".join(sorted(wrong)) if wrong else "[OK] 그림이 대본과 같아요")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
