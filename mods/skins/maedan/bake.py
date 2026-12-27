#!/usr/bin/env python3
"""두칠 테마 스킨의 화면을 그려 색 이름마다의 가림판으로 구워요. 그리는 붓은 `draw.py`, 게임 자신의 그림은 `../game_art.py` 가 맡아요.
색은 안 넣어요 — 색 스킨이 입혀요.

  python -B mods/skins/maedan/bake.py           # art/ 와 skin.json 채우기
  python -B mods/skins/maedan/bake.py --check   # 저장된 것이 이 대본의 결과와 같은지만 보기

그림 속 글자는 그다음에 tools/bake_shapes.py 가 구워요.
"""

from __future__ import annotations

import io
import json
import math
import random
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent.parent), str(HERE)]
import draw  # noqa: E402
from draw import ART, Pad, crop, cut, move, tipper  # noqa: E402
from skins import screens  # noqa: E402

SKIN = json.loads((HERE / "skin.json").read_text(encoding="utf-8"))
SMOKE = [(67, 416), (78, 352), (104, 292), (146, 232), (174, 168), (172, 96), (196, -10)]  # 왼쪽 아래 향에서 오르는 연기의 길
SMOKE_WIDE = (0, 8, 22, 26, 16, 15, 24)
NO_INK = (1, "tr", 0.3)


def page() -> Pad:
    return Pad(960, 540, "desk")


def with_incense(zones, seed: int, holes, title: str = "", at: tuple[float, float] = (26, 264), size: float = 60) -> Pad:
    """왼쪽 아래에 향 한 벌이 있는 빈 화면."""
    s = page()
    s.specks([(150, 120, 22, 24, 9), (30, 330, 16, 40, 7), (150, 400, 24, 22, 14), *zones], seed, holes)
    s.incense(66, 420, SMOKE, SMOKE_WIDE)
    if title:
        s.tall(title, *at, size, seed=4)
    return s


def small(name: str, w: int, h: int, paint) -> tuple[int, int, list[dict]]:
    s = Pad(w, h)
    paint(s)
    return w, h, s.layers(name)


# ---- 메뉴 --------------------------------------------------------------------

STAR = (256, 262, 0.6)  # 메뉴의 큰 별: 가운데와 배율
NOTES = ((490, 196, 146, 120), (652, 226, 140, 120), (494, 332, 142, 120), (678, 362, 114, 122))  # 저장 · 불러오기 · 대사 기록 · 자료
NOTE_LOOK = (dict(seed=21, turn=-3, ink=(2, "br", 0.78), size=24, dy=-4), dict(seed=23, turn=2.4, ink=(1, "tr", 1.0), size=23, dy=8),
             dict(seed=22, turn=1.8, ink=(3, "bl", 0.95), size=23, dy=-6), dict(seed=24, turn=-2.6, dark=True, size=24))
STRIPS = ((38, 136, "text"), (37, 151, "paper"), (40, 158, "pair"), (36, 122, "paper"), (39, 170, "accent"))  # 설정 · 조작 설명 · 특전 · 상점 · 종료


PARTED: dict[str, dict] = {}  # 메뉴 · 설정 · 이어보기의 별과 조각을 낱장으로(79-skin-drop.js 가 어긋나게 떨어뜨려요). 이름 → 그림 줄


def parts(name: str, star: tuple[float, float, float], pic: str, behind, front=None) -> None:
    """화면 name 의 낱장: 별 · 다섯 조각 · 그 앞에 놓이는 것."""
    def add(end: str, paint) -> None:
        s = Pad(960, 540)
        paint(s)
        at, size, layers = crop(s.layers(f"{name}-{end}"))
        PARTED[f"{name}-{end}"] = {"at": at, "size": size, "layers": layers}

    add("star", behind)
    for i in range(5):
        add(f"cut-{i + 1}", lambda s, i=i: s.slats(*star, pic, star=False, stem=False, only=range(i, i + 1)))
    if front:
        add("front", front)


def menu_front(s: Pad) -> None:
    name = Pad(960, 540)
    name.tall("두칠", 92, 440, 62, seed=9)
    s.title(104, 330, 128, name.words)
    s.tag(316, 376, 80, 32, "메뉴", 3, 9, 18)


def menu_page(bare: bool = False) -> Pad:
    s = page()
    tip, r = tipper(*STAR), random.Random(11)
    s.specks([(60, 170, 26, 34, 12), (440, 70, 46, 30, 16), (700, 150, 60, 30, 14), (870, 180, 40, 24, 12), (430, 500, 60, 18, 14), (640, 526, 60, 8, 8), (110, 500, 40, 14, 8)], 5)
    behind = lambda i: (NOTES[i][0] + r.uniform(24, NOTES[i][2] - 24), NOTES[i][1] + r.uniform(24, 60))  # noqa: E731  실은 쪽지 뒤나 화면 끝에서만 끝나요
    rows = [(r.uniform(372, 640), -4, *behind(k % 4), 0) for k in range(17)] + [(r.uniform(400, 622), -4, *behind(k % 4), 1) for k in range(8)]
    rows += [(*tip(a), x, y, 2) for a, x, y in ((1, 560, 224), (2, 548, 228), (2, 700, 266), (2, 740, 256), (2, 760, 78), (3, 560, 350), (3, 730, 390), (13, 600, -4))]
    rows += [(a, -4, *tip(b), 1) for a, b in ((392, 1), (520, 2), (438, 2), (610, 2))]
    rows += [(560, -4, 585, 224, 2), (607, -4, 700, 262, 2), (820, 72, 742, -4, 1), (890, 72, 934, -4, 1), (850, 92, 868, 365, 2)]
    s.lines(rows)
    if not bare:
        s.slats(*STAR, "incense")
        menu_front(s)
        parts("menu", STAR, "incense", lambda one: one.slats(*STAR, "incense", only=range(0)), menu_front)
    return s


def menu_note(n: int, words: str, on: bool) -> tuple:
    x, y, w, h = NOTES[n]
    name = f"menu-{n + 1}{'-on' if on else ''}"
    return *small(name, w + 12, h + 12, lambda s: s.note(6, 6, w, h, words=words, star=on, **NOTE_LOOK[n])), [x - 6, y - 6]


def menu_strip(n: int, words: str, on: bool) -> tuple:
    w, h, tone = STRIPS[n]
    name = f"menu-{n + 5}{'-on' if on else ''}"
    # 가리키면 띠가 24칸 내려와요. 투명한 가장자리도 이웃 단추나 아래 쪽지와 겹치지 않게 해요.
    return *small(name, w + 10, h + 34, lambda s: s.strip(5, w, h, words, tone, 51 + n, on=24 if on else 0, star=on, size=18)), [543 + 51 * n, 0]


def hanging(name: str, words: str, w: int, h: int, tone: str, seed: int, box: int, on: bool = False, size: float = 18) -> tuple[int, int, list[dict]]:
    """화면 위 끝에 매달린 단추."""
    return small(name, w + 10, box, lambda s: s.strip(5, w, h, words, tone, seed, on=22 if on else 0, star=on, size=size))


# ---- 저장 · 불러오기 -------------------------------------------------------------

SLOT = (212, 178)
FULL = (246, 226)  # 찬 칸에 덮는 그림. 칸의 왼쪽 위에서 (-14, -44) 만큼 나와요
CUTS = ((0, 26, 8, 7), (27.5, 68, 0, 2), (69.5, 132, 5, 0), (133.5, 174, 0, 5), (175.5, 204, 6, 8))  # 작은 그림을 넘지 않게 자르고 틈은 1.5칸만 둬요
MOONS = ((84, 60, 0.12), (150, 52, 0.4), (146, 54, 0.84), (64, 66, 0.62), (128, 56, 0.36), (84, 60, 0))


def empty_slot(n: int) -> tuple[int, int, list[dict]]:
    def paint(s: Pad) -> None:
        s.rect(0, 0, *SLOT, "desk", 0.02)  # 판자 사이도 눌리게요
        x, y, dark = MOONS[n]
        s.moon_slats(4, 8, 204, (x, y, 28), 20 + n + 2, 9, (80, 102), gap=5, glow="dim", dark=dark, sway=4, lean=0, least=15, most=30)
        turn = (-1, 0.9, -0.7, 1)[n % 4]
        s.poly(move(cut(0, 122, 212, 46, 30 + n, 1.5), turn=turn, about=(106, 145)), "paper")
    return small(f"slot-{n + 1}", *SLOT, paint)


def full_slot(n: int) -> tuple[int, int, list[dict]]:
    """찬 칸: 이야기 그림을 다섯 조각으로 덮는 틀 + 가시별 + 먹 번진 종이. 조각 자리는 뚫려 있어요."""
    x, y = 14, 44
    s = Pad(*FULL)
    base = s.shape([(x + 1, y - 2), (x + 211, y - 2), (x + 211, y + 124), (x + 1, y + 124)])
    s.put(base, "desk")
    # 가시 밑동을 조각 안에 넣고 그 위에서 구멍을 뚫어요. 틈 사이로 붉은 점이 새지 않아요.
    a, _, top, _ = CUTS[3]
    for dx, reach, lean in ((15, (17, 29, 21), (-7, -18, -12)), (31, (37, 20, 34), (6, 2, 15))):
        root, edge = x + 4 + a + dx, y + 3 + top
        s.poly([(root - 2.5, edge + 5), (root + lean[n], edge - reach[n]), (root + 2.5, edge + 5)], "accent")
    right, edge = x + 4 + CUTS[-1][1], y + (18, 29, 22)[n]
    s.poly([(right - 5, edge - 2), (right + 18, edge + (-5, 6, -7)[n]), (right - 5, edge + 2)], "accent")
    for i, (a, b, t, m) in enumerate(CUTS):
        hole, hx, hy = s.shape(cut(x + 4 + a, y + 3 + t, b - a, 116 - t - m, (40 + n * 9) * 3 + i, 0.65, step=20))
        for bag in s.part.values():
            bag[hy:hy + hole.shape[0], hx:hx + hole.shape[1]] *= 1 - hole
    s.note(x - 6, y + 114, 220, 66, 31 + n, (-1.6, 1.3, -0.9)[n], ((1, "tr", 0.75), (2, "bl", 0.5), (3, "br", 0.5))[n])
    return *FULL, s.layers(f"slot-full-{n + 1}")


def digit(ch: str, size: float) -> tuple[list[int], list[dict]]:
    """큰 숫자 한 글자. 글자마다 제 폭이에요."""
    s = Pad(1, 1)
    w = {"/": 0.42}.get(ch, 0.44) * size
    box = [round(w) + 8, round(size * 1.75) + 8]
    s.tall(ch, 4, box[1] - 6, size, edge=0, seed=0)
    return box, s.words


# ---- 화면 묶음 ------------------------------------------------------------------

class Kit(screens.Kit):
    """차림은 색 섞인 종이띠와 먹 쪽지, 빈 화면은 별 · 조각 · 실 · 연기 · 달이에요."""

    def menu_page(self): return menu_page().layers("menu")
    def menu_button(self, n, words, on): return menu_note(n, words, on) if n < 4 else menu_strip(n - 4, words, on)
    def menu_back(self): return *small("menu-back", 109, 42, lambda s: s.tag(5, 5, 99, 32, "돌아가기", -2, 55)), [800, 60]

    def save_page(self):
        s = with_incense([(915, 330, 16, 60, 9), (560, 524, 150, 6, 12)], 8, [(204, 20, 880, 500), (20, 170, 120, 280)])
        s.say("저장 기록", "muted", 30, 106, 16, "left")
        return s.layers("save")

    def save_slot(self): return empty_slot(0)

    def save_arrow(self, left):
        def paint(s: Pad) -> None:
            s.rect(0, 0, 45, 48, "desk", 0.02)
            for a, b in (((18, 24), (26, 15)), ((18, 24), (26, 33))):
                p, q = ((a, b) if left else ((44 - a[0], a[1]), (44 - b[0], b[1])))
                n = (0.75, 0.68) if (q[1] - p[1]) * (q[0] - p[0]) < 0 else (0.75, -0.68)
                s.poly([(p[0] - n[0], p[1] - n[1]), (q[0] - n[0], q[1] - n[1]), (q[0] + n[0], q[1] + n[1]), (p[0] + n[0], p[1] + n[1])], "text")
        return small("save-prev" if left else "save-next", 45, 48, paint)

    def save_back(self, on): return *hanging(f"save-back{'-on' if on else ''}", "돌아가기", 42, 172, "accent", 61, 200, on), [891, 0]

    def setting_page(self, bare: bool = False):
        s = with_incense([(690, 130, 30, 40, 12), (935, 440, 12, 40, 8), (430, 380, 110, 8, 8)], 13, [(222, 66, 672, 360)], "설정", (26, 124))
        woods = (806, 374, 0.68)
        star = (872, 239, 0.70)
        s.lines(draw.hanging_threads(woods, 660, 3)
                + [(846, -4, 894, 130, 2), (700, -4, 810, 300, 1), (894, 130, 964, 60, 1)])
        if not bare:
            s.burst(*star)
            s.slats(*woods, "woods", star=False, stem=False)
            parts("setting", woods, "woods", lambda one: one.burst(*star))
        for words, y in screens.SETTING_ROWS:
            s.say(words, "text", 228, y - 24, 19, "left")
        for words, y in screens.SETTING_TOGGLES:
            s.say(words, "text", 602, y, 19, "right")
        s.moon_slats(225, 404, 430, (560, 456, 27), 12, 13, (66, 92))
        return s.layers("setting-bare" if bare else "setting")

    def setting_slider(self, full):
        return small("slider-full" if full else "slider", 284, 36, lambda s: s.poly(cut(0, 15.6, 284, 4.6, 7, 0.5), "accent") if full else s.rect(0, 17.25, 284, 1.5, "line"))[2]

    def setting_toggle(self, on):
        def paint(s: Pad) -> None:
            outline = move(cut(10, 10, 35, 35, 158 if on else 92, 1.4), turn=-4 if on else 5, about=(27.5, 27.5))
            if not on:
                s.poly(outline, "muted", 0.78)
                s.poly(move(outline, 27.5 * 0.09, 27.5 * 0.09, 0.91), "paper")
                return
            s.poly(outline, "text")
            s.spark(27.5, 28, 25)
        return small("toggle-on" if on else "toggle", 55, 54, paint)

    def setting_button(self, words, n):
        w, h, tone, x = ((41, 168, "accent", 878), (38, 146, "paper", 831))[n]
        return *hanging(f"setting-{n + 1}", words, w, h, tone, 33 - n, h + 8), [x - 5, 0]

    def log_page(self):
        s = with_incense([(930, 300, 10, 80, 10), (620, 528, 140, 5, 10)], 19, [(290, 90, 910, 520)], "기록", (26, 264))
        s.moon_slats(296, -34, 640, (770, 28, 33), 7, 15, (58, 96), ink="paper", glow="text")
        return s.layers("log")

    def log_close(self): return small("log-close", 63, 134, lambda s: s.strip(10, 42, 126, "닫기", "accent", 63, size=19))
    def ghost(self): return band("ghost", None, 475, 320)[2]


# ---- 대사 · 이름 · 선택지 -------------------------------------------------------

# 머리 그림 틀 「어긋난 달」: 조각마다 (왼쪽, 오른쪽, 위아래 어긋남, 기울기). 조각 사이 틈으로는 뒤의 장면이 비쳐요
FACE = (167, 166)  # 원작 `对话头像框` 의 크기
MOON = ((1, 38.6, 4, -1.4), (41.2, 107.4, -2.2, 0.9), (110, 128.6, 5, 1.2), (131.2, 167, -1.2, -0.9))
SMOOTH = 4


def cut_moon(cx: float, cy: float, seed: int, side: int, x0: float, x1: float, slant: float, rough: float) -> np.ndarray:
    """가위로 오린 동그라미(곧은 토막선)에서 x0~x1 조각만 남겨요."""
    k, (w, h), r = draw.D * SMOOTH, FACE, 74.2
    size, rnd, n = (w * k, h * k), random.Random(seed), round(2 * math.pi * 74.2 / 13)
    edge = []
    for i in range(n):
        a, q = 2 * math.pi * (i + rnd.uniform(-0.3, 0.3)) / n, r + rnd.uniform(-rough, rough * 0.5)
        edge.append(((cx + q * math.cos(a)) * k, (cy + q * math.sin(a)) * k))
    disc, piece, cut = Image.new("L", size), Image.new("L", size), random.Random(side)
    ImageDraw.Draw(disc).polygon(edge, fill=255)
    ys = (-2, 28, 55, 80, 108, 137, 170)
    lines = [[((x + slant * (y / h - 0.5) + cut.uniform(-0.45, 0.45)) * k, y * k) for y in row] for x, row in ((x0, ys), (x1, ys[::-1]))]
    ImageDraw.Draw(piece).polygon(lines[0] + lines[1], fill=255)
    return np.asarray(ImageChops.multiply(disc, piece), float) / 255


@lru_cache(None)
def moon() -> tuple[np.ndarray, np.ndarray]:
    """(뒤의 밝은 종이, 앞의 붉은 종이). 밝은 종이는 오른쪽 위로만 달처럼 비어져 나오고 아래 끝은 먹에 잠겨요."""
    k, (w, h) = draw.D * SMOOTH, FACE
    y = np.linspace(0, 1, 92 * k)[:, None]
    ink = np.asarray(Image.fromarray(np.rint(draw.theme("soak") * 255).astype(np.uint8)).resize((60 * k, 92 * k), Image.Resampling.BICUBIC), float) / 255
    ink = np.clip(ink * np.clip((y - 0.06) / 0.3, 0, 1) + np.clip((y - 0.36) / 0.3, 0, 1), 0, 1)
    soak = np.zeros((h * k, w * k))
    soak[66 * k:158 * k, 108 * k:] = ink[:, :(w - 108) * k]
    bone, red = np.zeros_like(soak), np.zeros_like(soak)
    for i, (a, b, dy, slant) in enumerate(MOON):
        bone = np.maximum(bone, cut_moon(90.2, 78.6 + dy * 0.62, 60 + i, i, a + 0.5, b - 0.5, slant, 0.6) * (1 - soak))
        red = np.maximum(red, cut_moon(80.6, 83 + dy, 10 + i, i, a, b, slant, 0.8))
    return tuple(np.asarray(Image.fromarray(np.rint(v * 255).astype(np.uint8)).resize((w * draw.D, h * draw.D), Image.Resampling.BOX), float) / 255 for v in (bone, red))


def face_disc(s: Pad, x: int = 0) -> None:
    """머리 그림이 놓이는 틀. 얼굴은 검은 선뿐이라 붉은 바탕이 있어야 보여요."""
    bone, red = moon()
    s.put((bone, x * draw.D, 0), "text")
    s.put((red, x * draw.D, 0), "accent")


EDGE = 68  # 대사 판 그림에서 찢긴 끝의 높이(화면 y 388)


def band(name: str, threads: tuple[float, float, float] | None, mark: float, down: float = 0, face: int | None = None) -> tuple[int, int, list[dict]]:
    """위 끝이 찢긴 대사 판. threads = (실이 시작하는 x, 얼굴 왼쪽 x, 얼굴 오른쪽 x). 이름표는 게임 안 코드가 인물 앞에 따로 놓아요. face 는 머리 그림의 왼쪽 x 예요."""
    s = Pad(960, 220 + round(down))
    r, x, y = random.Random(12), -5.0, EDGE + down
    pts = [(-5, 240 + down)]
    while x < 966:
        pts.append((x, y + r.uniform(-1.4, 1.4)))
        if r.random() < 0.16:
            y = EDGE + down + r.uniform(-4, 4)
            pts.append((x + r.uniform(0.5, 2), y))
        x += r.uniform(9, 20)
    s.poly([*pts, (970, 240 + down)], "desk")
    if threads:
        a, b, c = threads
        y = down + 82
        # 머리 그림이 나타나거나 사라져도 같은 세 가닥이 꺾이지 않고 이어져요.
        end, gap = (964, 14) if c else (b, 9)
        s.lines([(a, y - 1, end, y - gap, 2), (a, y, end, y + 1, 2), (a, y + 1, end, y + gap + 2, 2)])
    s.spark(mark, down + 198, 19)
    if face is not None:
        face_disc(s, face)
    return s.w, s.h, s.layers(name)


NAME = (166, 43)
PICKS = ((16, 496, -0.7, 80), (18, 502, 0.6, 81), (22, 474, -0.4, 82), (42, 392, 0.8, 83))  # 선택지 종이: 왼쪽 · 길이 · 기울기 · 씨앗
PICK_LONG = (None, None, 498, 478)
PICK_H = 62


def pick(n: int, on: bool, long: bool = False) -> tuple[int, int, list[dict]]:
    x, w, turn, seed = PICKS[n]
    w = PICK_LONG[n] if long else w
    w = min(w + (24 if on else 0), 507 - x)  # 기울인 밑종이까지 화면 오른쪽에 여백을 남겨요

    def paint(s: Pad) -> None:
        about = (x + w / 2, 7 + 23)
        s.poly(move(cut(x + 5, 11, w, 48, seed + 100, 2, step=24), turn=turn, about=about), "text" if on else "under")
        body = s.shape(move(cut(x, 7, w, 47, seed, 2, step=24), turn=turn, about=about))
        s.put(body, "accent" if on else "paper")
        if on:
            ink = np.clip(draw.sized(draw.theme("blot-1"), 124, 84) * 1.6 - 0.12, 0, 0.92)
            ink *= np.clip(np.arange(ink.shape[1]) / 18, 0, 1)
            left = x + w - 60
            s.put((ink * s.over(body, ink.shape, round(left * 2), 18), round(left * 2), 18), "desk")
            s.spark(x + 4, 30, 44, "text")
        else:
            s.poly(cut(x + 16, 20, 3.4, 21, n, 0.5), "accent")
    return small(f"pick-{n + 1}{'-long' if long else ''}{'-on' if on else ''}", 520, PICK_H, paint)


def pick_threads() -> tuple[int, int, list[dict]]:
    """첫 줄 뒤로 떨어지는 실. 아래 끝이 첫 줄의 종이 뒤에 놓여요."""
    return small("pick-threads", 520, 300, lambda s: s.lines(
        [(12 - 24, -160, 28, 300, 1), (150, -160, 30, 288, 2), (186, -160, 72, 288, 2), (270, -160, 150, 288, 1), (200, -160, 320, 288, 1), (460, -160, 324, 288, 2)]))


def bubble(name: str, tone: str) -> tuple[int, int, list[dict]]:
    """대화방 말풍선. 엔진이 아홉 조각으로 늘려요 — 위 50 · 아래 5 · 양옆 10 은 그대로, 나머지는 늘어나서 그 줄은 곧아야 해요."""
    def paint(s: Pad) -> None:
        r = random.Random(91 if tone == "paper" else 92)
        side = lambda x, a, b: [(x + r.uniform(0, 1.4), a), (x + r.uniform(0, 1.4), b)]  # noqa: E731
        pts = [(1.5, 1.2), (160, 2.2), (300, 0.8), (474.5, 1.8), *side(474, 12, 30), (474.4, 48), (474.4, 53), (330, 54.6), (170, 53.8), (1.8, 55), (1.8, 48), *side(1, 30, 12)]
        s.poly(pts, tone, 0.97 if tone == "paper" else 1)
        if tone == "paper":
            s.rect(6, 5, 2, 46, "accent")
    return small(name, 476, 56, paint)


# ---- 대화방 -------------------------------------------------------------------

def chat_page() -> Pad:
    """쪽지 화면. 글 자리와 누르는 자리는 원작 그림의 칸 그대로예요."""
    s = page()
    s.specks([(905, 104, 22, 9, 9), (290, 500, 14, 10, 6)], 31)
    for n, y in enumerate((72, 131, 189, 247, 306, 367)):
        w, turn = (244, 236, 246, 238, 243, 234)[n], (-0.5, 0.4, -0.3, 0.6, -0.4, 0.3)[n]
        s.poly(move(cut(12, y, w, 52, 300 + n, 1.6, step=22), turn=turn, about=(134, y + 26)), "paper")
    for y, d in ((40, 9), (451, -9)):
        for a, b in (((102, y + d), (136, y - d)), ((170, y + d), (136, y - d))):
            slope = 1.2
            s.poly([(a[0], a[1] - slope), (b[0], b[1] - slope), (b[0], b[1] + slope), (a[0], a[1] + slope)], "text")
    s.lines([(270, 82, 890, 80, 2), (270, 82, 890, 86, 1), (270, 419, 946, 417, 1)])
    s.poly(cut(270, 424, 676, 104, 310, 1.8, step=26), "paper")
    s.tag(18, 486, 120, 40, "뒤로", -2, 311, 22)
    s.tag(818, 468, 132, 56, "답장", 2, 312, 26, "accent")
    return s


# ---- 우리가 여는 화면 --------------------------------------------------------------

TABS = (("skin", "스킨", 42, 130, "paper"), ("text", "글자", 40, 146, "paper"), ("screen", "화면", 42, 128, "paper"), ("effect", "효과", 39, 154, "paper"), ("ease", "편의", 42, 134, "pair"))
MOD_SMOKE = [(72, 448), (108, 402), (188, 394), (259, 350), (279, 262), (291, 170), (302, -10)]


def ask_page(full: bool) -> tuple[Pad, tuple[float, float, float]]:
    s, star, r = page(), (230, 292, 0.6), random.Random(17)
    tip = tipper(*star)
    s.specks([(60, 230, 26, 34, 12), (440, 110, 46, 20, 12), (640, 120, 60, 26, 14), (850, 420, 50, 30, 12), (560, 506, 90, 14, 14)], 15, [(470, 190, 950, 250)])
    dark, light = lambda: (r.uniform(520, 630), r.uniform(300, 340)), lambda: (r.uniform(700, 810), r.uniform(306, 350))  # noqa: E731
    s.lines([(r.uniform(330, 470), -4, *dark(), 0) for _ in range(8)] + [(r.uniform(820, 940), -4, *light(), 0) for _ in range(6)]
            + [(*tip(2), 540, 300, 2), (*tip(3), 560, 330, 2), (*tip(4), 530, 360, 1), (*tip(1), 560, 310, 1), (420, -4, *tip(2), 1), (900, -4, 790, 300, 2)])
    if full:
        s.slats(*star, "incense")
        s.tall("두칠", 78, 440, 66, seed=9)
    return s, star


def ours() -> dict:
    """모드 설정 창 · 들어가는 띠 · 이어보기 물음 · 저장 칸의 덮개. 원작에 없는 이름 Graphics/Touqi/… 로 불러요."""
    out: dict = {}

    def add(name: str, got: tuple) -> None:
        w, h, layers = got
        out[name] = ([w, h], layers)

    for n, (tab, words, w, h, tone) in enumerate(TABS):
        add(f"tab-{tab}", hanging(f"tab-{tab}", words, w, h, tone, 11 + n, 190))
        add(f"tab-{tab}-on", hanging(f"tab-{tab}-on", words, w, h, "accent", 11 + n, 190, True))
        s = Pad(200, 130)
        s.tall(words, 13, 105, 54, seed=5 + n)
        out[f"title-{tab}"] = ([200, 130], s.words)
    for name, words in (("title-save", "저장"), ("title-load", "불러오기")):
        s = Pad(280, 140)
        s.tall(words, 14, 114, 60 if len(words) == 2 else 40, seed=4)
        out[name] = ([280, 140], s.words)
    add("entry", hanging("entry", "모드 설정", 40, 184, "pair", 31, 192))
    for name, tone in (("chip", "text"), ("chip-red", "accent"), ("chip-dark", "paper")):
        add(name, small(name, 120, 30, lambda s, tone=tone: s.poly(cut(1, 0.6, 118, 28.8, 5, 1.6, step=20), tone)))
    add("knob", small("knob", 26, 26, lambda s: s.spark(13, 13, 24)))
    add("tag", small("tag", NAME[0] + 10, NAME[1] + 12, lambda s: s.note(5, 6, *NAME, 71, -2.2, (1, "tr", 0.95))))

    s = page()
    s.specks([(200, 430, 30, 24, 14), (24, 400, 12, 40, 6)], 21, [(20, 180, 224, 372), (306, 20, 960, 540)])
    s.incense(70, 452, MOD_SMOKE, (0, 10, 20, 24, 20, 13, 22))
    out["modal"] = ([960, 540], s.layers("modal"))
    # 스킨 탭에만 얹는 큰 별과 고마움 쪽지에서 이은 실
    s, star = Pad(960, 540), (838, 158, 0.43)
    tip = tipper(*star)
    s.specks([(720, 320, 50, 14, 14), (934, 340, 14, 40, 8)], 22, [(306, 20, 726, 236), (306, 376, 940, 540)])
    s.lines(draw.hanging_threads(star, 640, 9)
            + [(463, 399, 964, 392, 2), (463, 399, 964, 404, 1), (463, 398, *tip(6), 2), (463, 398, *tip(9), 1), (640, -4, *tip(12), 1), (880, -4, *tip(0), 1)])
    s.slats(*star, "incense", stem=False)
    out["modal-skin"] = ([960, 540], s.layers("modal-skin"))

    # 이어보기 물음. 「-bare」 는 별과 조각이 떨어지는 동안의 바탕이에요
    for name in ("ask-bare", "ask"):
        s, star = ask_page(name == "ask")
        out[name] = ([960, 540], s.layers(name))
    title = lambda one: one.tall("두칠", 78, 440, 66, seed=9)  # noqa: E731
    parts("ask", star, "incense", lambda one: one.slats(*star, "incense", only=range(0)), title)
    out["menu-bare"] = ([960, 540], menu_page(True).layers("menu-bare"))
    out["setting-bare"] = ([960, 540], Kit().setting_page(True))
    add("ask-dark", small("ask-dark", 162, 118, lambda s: s.note(6, 7, 150, 104, 26, -2, dark=True)))
    add("ask-light", small("ask-light", 172, 124, lambda s: s.note(6, 6, 160, 112, 27, 1.5, (1, "tr", 0.95))))

    for n in range(6):
        add(f"slot-{n + 1}", empty_slot(n))
    for n in range(3):
        add(f"slot-full-{n + 1}", full_slot(n))
    for name, size in (("page", 44), ("num", 26)):
        for ch in "0123456789/" if name == "page" else "0123456789":
            out[f"{name}-{'of' if ch == '/' else ch}"] = digit(ch, size)
    for n in range(4):
        for long in (False, True) if PICK_LONG[n] else (False,):
            for on in (False, True):
                add(f"pick-{n + 1}{'-long' if long else ''}{'-on' if on else ''}", pick(n, on, long))
    add("pick-threads", pick_threads())
    add("bubble-own", bubble("bubble-own", "text"))
    return out


# ---- 안내 --------------------------------------------------------------------

TIPS = ((0, "1. [메뉴] - [설정]에서 창 모드를 전환할 수 있습니다."), (0, "2. 영문 입력 상태에서:"), (26, "A. [Z 키]를 길게 누르면 빨리 감기, 떼면 멈춥니다."),
        (26, "B. [S 키]로 자동 재생을 켜거나 끌 수 있습니다."), (0, "3. [Space / Enter]로 다음 대사로 넘어갑니다."))


def notes() -> tuple[dict, dict]:
    """글이 구워진 안내 그림: 메뉴 표시 · 첫 안내 쪽지 · 소리 안내 · 처음 알림."""
    art = {f"menu-mark{end}": ([42, 86], small(f"menu-mark{end}", 42, 86, lambda s, on=bool(end), tone=tone: s.strip(5, 32, 74, "메뉴", tone, 91, on=6 if on else 0, size=17))[2])
           for end, tone in (("", "paper"), ("-on", "accent"))}
    s = with_incense([(930, 200, 12, 80, 9), (600, 520, 140, 6, 12)], 23, [(290, 110, 950, 410)], "안내", (26, 264))
    s.moon_slats(296, -34, 640, (820, 26, 30), 9, 15, (58, 92), ink="paper", glow="text")
    for n, (x, words) in enumerate(TIPS):
        s.say(words, "text", 300 + x, 142 + 58 * n, 20, "left")
    art["tip"] = ([960, 540], s.layers("tip"))
    art["tip-ok"] = ([72, 250], small("tip-ok", 72, 250, lambda s: s.note(4, 60, 64, 164, 65, 1.5, (1, "tr", 0.9)) or [
        s.say(ch, "desk", 36, 92 + 32 * i, 25) for i, ch in enumerate("알겠어요")])[2])

    def told(name: str, rows: tuple[str, ...]) -> tuple:
        s = page()
        s.specks([(480, 160, 150, 26, 22), (480, 400, 170, 24, 22)], 27)
        s.spark(480, 270 - 22 * len(rows) - 26, 34)
        for i, words in enumerate(rows):
            s.say(words, "text", 480, 270 + 44 * (i - (len(rows) - 1) / 2), 21)
        return [960, 540], s.layers(name)

    art["notice"] = told("notice", ("소리를 켜고 플레이하시면 더욱 좋습니다",))
    art["notice-1"] = told("notice-1", ("본 작품의 줄거리는 모두 허구입니다", "미신을 맹신하지 마시기 바랍니다", "미성년자에게는 적합하지 않습니다"))
    art["notice-2"] = told("notice-2", ("체험판 스토리는 여기까지입니다", "정식판 출시를 기대해 주세요"))
    up = {"at": [0, -28]}  # 게임은 「메뉴」 표시를 (898, 28) 에 놓아요. 화면 위 끝에 매달리게 올려요
    images = {"Touqi/menu-mark.png": "menu-mark", "Touqi/menu-mark-on.png": "menu-mark-on", "Half/贴心提示.png": "tip", "Half/我知道了.png": "tip-ok",
              "Background/提示.jpg": "notice", "Background/提示1.jpg": "notice-1", "Background/提示2.jpg": "notice-2"}
    return art, {f"Graphics/{k}": {"art": v, "part": "menu"} | (up if "menu-mark" in v else {}) for k, v in images.items()}


def by_hand() -> tuple[dict, dict]:
    """`screens.dress` 가 안 만드는 그림: 대사 판 · 선택지 · 시간 막대 · 대화방.

    머리 그림 틀(`对话头像框`)은 말할 때 움직이는 머리 그림(Oafs)에도 들어 있어요. 엔진이 그쪽은 원작 크기만 읽어서 여기 적으면 1/4 만 커다랗게 나와요. `build_skins.py` 가 같은 그림을 원작 크기로 줄여 넣어요.
    """
    got = {
        "band": band("band", None, 480),
        "band-left": band("band-left", (432, 964, 0), 904),
        "band-right": band("band-right", (516, 703, 862), 904),
        "band-face": band("band-face", (432, 964, 0), 904, 20, 100),
        "face": small("face", *FACE, face_disc),
        "time-back": small("time-back", 284, 36, lambda s: (s.rect(0, 13, 284, 10, "desk", 0.7), s.rect(3, 17.25, 278, 1.5, "line"))),
        "time-left": small("time-left", 284, 36, lambda s: s.poly(cut(3, 15.6, 278, 4.6, 8, 0.5), "accent")),
        "bubble": bubble("bubble", "paper"),
        "chat": (960, 540, chat_page().layers("chat")),
    }
    art = {k: ([w, h], v) for k, (w, h, v) in got.items()}
    mine = ours()
    menu_page(), Kit().setting_page()  # 낱장(PARTED)까지 채워요
    art |= mine | {k: (v["size"], v["layers"]) for k, v in PARTED.items()}
    more, notice = notes()
    art |= more
    dialog = {"part": "dialog"}
    window = dialog | {"window": True}
    images = {
        "Half/对话框0": {"art": "band", "at": [0, -40]} | window,
        "Half/对话框1": {"art": "band-left", "at": [0, -40]} | window,
        "Half/对话框2": {"art": "band-right", "at": [0, -40]} | window,
        "Half/对话框3": {"art": "band-face", "at": [0, 300]} | window,
        **{f"{where}/对话头像框": {"art": "face"} | dialog for where in ("Half", "Other")},
        "Half/直播对话框1": {"art": "band-left", "at": [1, -60]} | window,
        "Half/直播对话框2": {"art": "band-right", "at": [1, -60]} | window,
        "Half/私聊/私聊": {"art": "chat"} | dialog,
        "UI/气泡": {"art": "bubble"} | dialog,
        **{f"Touqi/{name}": {"art": name, "part": "name" if name == "tag" else "choice" if name.startswith("pick") else "menu"} for name in mine},
        **{f"Touqi/{name}": {"art": name, "part": "menu", "at": v["at"]} for name, v in PARTED.items()},
        **{f"Touqi/num-{n}-{end}": {"art": f"num-{n}", "part": "menu", "roles": {"text": role}} for n in range(10) for end, role in (("full", "desk"), ("empty", "muted"))},
        "Button/选项框A": {"art": "pick-1", "part": "choice"},
        "Button/选项框B": {"art": "pick-1-on", "part": "choice"},
        "Other/限时条A": {"art": "time-back", "part": "choice"},
        "Other/限时条B": {"art": "time-left", "part": "choice"},
    }
    return {k: {"size": s, "layers": v} for k, (s, v) in art.items()}, {f"Graphics/{k}.png": v for k, v in images.items()} | notice


def main(argv: list[str]) -> int:
    bad = []
    SKIN["art"], SKIN["images"] = {}, {}
    art, images = by_hand()
    data = screens.skin_json(HERE / "skin.json", Kit(), art, images)
    for name, got in ART.items():
        px = np.rint(np.clip(got, 0, 1) * 255).astype(np.uint8)
        fp = HERE / "art" / name
        if "--check" in argv:
            if not fp.is_file() or np.abs(np.asarray(Image.open(fp).convert("L")).astype(int) - px).max(initial=0) > 1:
                bad.append(name)
            continue
        fp.parent.mkdir(exist_ok=True)
        out = io.BytesIO()
        Image.fromarray(px).save(out, "PNG", optimize=True)
        fp.write_bytes(out.getvalue())
    if "--check" not in argv:
        (HERE / "skin.json").write_bytes(data)
        print(f"  가림판 {len(ART)}장")
    elif (HERE / "skin.json").read_bytes().replace(b"\r\n", b"\n") != data:
        bad.append("skin.json")
    if bad:
        print("이 대본의 결과와 달라요: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
