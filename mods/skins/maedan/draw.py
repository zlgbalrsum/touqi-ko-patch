"""두칠 테마 스킨의 붓 — 곧은 토막 종이 · 별 · 선 연기 · 실 · 먼지 · 먹 쪽지를 960×540 자리에 그려 색 이름마다의 가림판으로 나눠요.

`bake.py` 만 써요. 색은 여기서도 안 정하고 `INK` 에 색 이름의 섞임만 적어요.
별 · 조각 · 먹의 모양은 디자인을 허락해 준 두칠 테마에서 옮겼어요(README.md).
"""

from __future__ import annotations

import math
import random
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
D = 2  # skin.json 의 density
SS = 4  # 가장자리를 매끈하게 하려고 이만큼 크게 그려요
BATANG, HAND = "gowunbatang", "kiranghaerang"
ORDER = ("desk", "paper", "soft", "line", "muted", "accent", "pair", "text", "onAccent", "accentText")

# 붓 색 → 색 이름의 섞임. 원작의 중간색(어두운 판자 · 흐린 달 · 어두운 붉음)은 바탕색과 섞어 내요
INK: dict[str, dict[str, float]] = {
    "slab": {"paper": 0.72, "desk": 0.28}, "under": {"paper": 0.35, "desk": 0.65}, "cream": {"text": 0.93, "desk": 0.07},
    "moon": {"text": 0.88, "desk": 0.12}, "dim": {"muted": 0.8, "desk": 0.2}, "deep": {"accent": 0.47, "desk": 0.53},
}
THREAD = ((0.42, 0.55), (0.71, 0.6), (0.93, 0.75))  # 실의 (진하기, 굵기). 뒤로 갈수록 밝아요

BIG_STAR = "M398 57.9L486.5 330.1L575.1 148.4L553.9 349.4L800.5 136.3L606.5 399.4L765.3 387.3L629.5 468.2L875.1 542.6L619.6 535L695.5 625.4L584.2 587.9L713.2 853.1L523.9 623.4L488.7 729.8L442.4 625.2L263.7 840L373.9 586.1L248.6 619.1L338.2 528.8L83 528.7L331.5 459.1L249.9 382.3L357.9 392.9L259.2 234.8L395 356.4L371 266.2L431.2 338.2Z"
THORN = "M209.1 30.3L187 166.8L220.7 139.3L193.2 173L317.4 153.3L194.9 181.3L250 206.9L192.2 188.7L263.6 279.6L185.4 194L181.7 230L177 194.7L110.3 329.5L169.3 190.5L120.6 206.4L165.1 182.1L-5.7 153.9L166.3 173.9L124.5 133.4L171.3 167.8L142.4 82L178.7 165.1Z"
INCENSE = "M105.2 572.7L120.9 679.3L139.6 653.4L128.6 683.4L266.3 615.1L132.7 690.9L177.9 698.2L132.2 698.8L205.2 750.6L127.2 705.8L131 731.8L119.4 708.9L99.6 824.7L110.8 707.2L78.8 728.1L104.4 700.3L-30.2 717.5L103.1 692.2L64.6 671.3L106.1 684.9L66.3 627.8L112.4 680.1Z"
SPARK = "M8.2 0.0L2.8 1.0L8.4 7.1L1.5 2.6L1.4 8.1L-0.5 3.0L-5.5 9.5L-2.3 1.9L-7.8 2.8L-3.0 0.0L-10.3 -3.8L-2.3 -1.9L-4.1 -7.1L-0.5 -3.0L1.9 -10.8L1.5 -2.6L6.3 -5.3L2.8 -1.0Z"
SLATS = ((-0.4, 18.6, 10.8, 84.1), (20, 39.4, 2.7, 95.4), (40.8, 67.7, 6.8, 99.8), (68.9, 86.4, -0.6, 85), (87.6, 100.1, 7.2, 92.4))  # 다섯 조각: 왼쪽 · 오른쪽 · 위 · 아래(%)

Points = list[tuple[float, float]]
Cover = tuple[np.ndarray, int, int]  # 가림판과 그 왼쪽 위 화소

ART: dict[str, np.ndarray] = {}  # 파일 이름 → 0~1 가림판


def points(path: str) -> Points:
    v = [float(n) for n in re.findall(r"-?[\d.]+", path)]
    return list(zip(v[::2], v[1::2]))


def move(pts: Points, x: float = 0, y: float = 0, k: float = 1, turn: float = 0, about: tuple[float, float] = (0, 0)) -> Points:
    """(`about` 을 축으로 기울이고) k 배 한 뒤 옮겨요."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    out = []
    for px, py in pts:
        dx, dy = px - about[0], py - about[1]
        out.append(((about[0] + dx * c - dy * s) * k + x, (about[1] + dx * s + dy * c) * k + y))
    return out


def cut(x: float, y: float, w: float, h: float, seed: int, j: float = 1.4, *, top: bool = True, right: bool = True, step: float = 11) -> Points:
    """가위로 자른 듯한 곧은 토막 종이. `top` 이 거짓이면 위쪽은 화면 밖이에요."""
    r = random.Random(seed)
    out: Points = []
    n, m = max(3, round(w / step)), max(3, round(h / step))
    for i in range(n):
        out.append((x + w * (i + (r.uniform(-0.25, 0.25) if 0 < i else 0)) / n, y + r.uniform(0, j * 1.2) if top else y - 30))
    for i in range(m):
        out.append((x + w - (r.uniform(0, j) if right else 0), y + h * i / m))
    for i in range(n):
        out.append((x + w - w * (i + (r.uniform(-0.25, 0.25) if 0 < i else 0)) / n, y + h - r.uniform(0, j * 2)))
    for i in range(m):
        out.append((x + r.uniform(0, j), y + h - h * i / m))
    return out


@lru_cache(None)
def theme(name: str) -> np.ndarray:
    return np.asarray(Image.open(HERE / "theme" / f"{name}.png").convert("L"), float) / 255


def sized(px: np.ndarray, w: int, h: int) -> np.ndarray:
    return np.asarray(Image.fromarray(px.astype(np.float32)).resize((max(1, w), max(1, h)), Image.Resampling.BICUBIC), float)


def text(words: str, role: str, center: tuple[float, float], size: float, font: str = BATANG, anchor: str = "center", **more) -> dict:
    out = {"draw": "text", "role": role, "text": words, "font": font, "weight": 400, "size": size, "center": [round(v, 2) for v in center]}
    return out | ({"anchor": anchor} if anchor != "center" else {}) | {k: v for k, v in more.items() if v}


class Pad:
    """그림 한 장. 겹칠 때마다 점마다의 색 몫을 셈해 두고, 끝에 색 이름마다 가림판 한 장으로 나눠요."""

    def __init__(self, w: int, h: int, ground: str | None = None):
        self.w, self.h, self.solid = w, h, ground
        self.part: dict = {}
        self.alt: dict = {}  # 게임 그림을 못 읽을 때 그 자리에 놓일 몫
        self.words: list[dict] = []
        if ground:
            self.part[ground] = np.ones((h * D, w * D), np.float32)

    # ---- 겹치기 ----
    def put(self, cover: Cover, ink: str | dict, alpha: float = 1, *, alt: bool = False) -> None:
        a, x, y = cover
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.w * D, x + a.shape[1]), min(self.h * D, y + a.shape[0])
        if x1 <= x0 or y1 <= y0:
            return
        spot, own = np.s_[y0:y1, x0:x1], np.s_[y0 - y:y1 - y, x0 - x:x1 - x]
        a = a[own] * alpha
        mix = INK.get(ink, {ink: 1}) if isinstance(ink, str) else ink
        for bag in (self.alt,) if alt else (self.part, self.alt):
            for old in bag.values():
                old[spot] *= 1 - a
        bag = self.alt if alt else self.part
        for role, much in mix.items():
            bag.setdefault(role, np.zeros((self.h * D, self.w * D), np.float32))[spot] += a * (much[own] if isinstance(much, np.ndarray) else much)

    def shape(self, pts: Points, clip: Cover | None = None) -> Cover:
        x0, y0 = math.floor(max(-20, min(p[0] for p in pts)) * D), math.floor(max(-20, min(p[1] for p in pts)) * D)
        x1, y1 = math.ceil(min(self.w + 20, max(p[0] for p in pts)) * D) + 1, math.ceil(min(self.h + 20, max(p[1] for p in pts)) * D) + 1
        if x1 <= x0 or y1 <= y0:
            return np.zeros((1, 1)), 0, 0
        im = Image.new("L", ((x1 - x0) * SS, (y1 - y0) * SS))
        ImageDraw.Draw(im).polygon([((x * D - x0) * SS, (y * D - y0) * SS) for x, y in pts], fill=255)
        a = np.asarray(im.resize((x1 - x0, y1 - y0), Image.Resampling.BOX), float) / 255
        return (a * self.over(clip, a.shape, x0, y0), x0, y0) if clip else (a, x0, y0)

    @staticmethod
    def over(clip: Cover, size: tuple[int, int], x: int, y: int) -> np.ndarray:
        a, cx, cy = clip
        out = np.zeros(size)
        x0, y0, x1, y1 = max(x, cx), max(y, cy), min(x + size[1], cx + a.shape[1]), min(y + size[0], cy + a.shape[0])
        if x1 > x0 and y1 > y0:
            out[y0 - y:y1 - y, x0 - x:x1 - x] = a[y0 - cy:y1 - cy, x0 - cx:x1 - cx]
        return out

    def poly(self, pts: Points, ink: str, alpha: float = 1, clip: Cover | None = None, *, alt: bool = False) -> None:
        self.put(self.shape(pts, clip), ink, alpha, alt=alt)

    def rect(self, x: float, y: float, w: float, h: float, ink: str, alpha: float = 1) -> None:
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], ink, alpha)

    def disc(self, cx: float, cy: float, r: float, ink: str, clip: Cover | None = None, *, alt: bool = False, bite: tuple[float, float, float] | None = None, phase: float = 0) -> None:
        """동그라미. `bite` 를 주면 그 동그라미만큼 파먹힌 초승달이에요."""
        x0, y0, n = math.floor((cx - r) * D) - 1, math.floor((cy - r) * D) - 1, math.ceil(2 * r * D) + 3
        y, x = np.mgrid[0:n, 0:n] + 0.5
        a = np.clip(r * D - np.hypot(x + x0 - cx * D, y + y0 - cy * D) + 0.5, 0, 1)
        if bite:
            a *= np.clip(np.hypot(x + x0 - bite[0] * D, y + y0 - bite[1] * D) - bite[2] * D + 0.5, 0, 1)
        elif phase:
            # 구의 명암 경계를 타원으로 비춰요. 보름에 가까울수록 왼쪽도 볼록해져요.
            half = np.sqrt(np.maximum(0, (r * D) ** 2 - (y + y0 - cy * D) ** 2))
            a *= np.clip(x + x0 - cx * D + math.cos(math.pi * phase) * half + 0.5, 0, 1)
        self.put((a * self.over(clip, a.shape, x0, y0) if clip else a, x0, y0), ink, alt=alt)

    # ---- 테마의 것 ----
    def lines(self, rows) -> None:
        """실 (x1, y1, x2, y2, 밝기 0~2)."""
        for x1, y1, x2, y2, level in rows:
            alpha, wide = THREAD[level]
            long = math.hypot(x2 - x1, y2 - y1)
            nx, ny = -(y2 - y1) / long * wide / 2, (x2 - x1) / long * wide / 2
            self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], "accent", alpha)

    def spark(self, x: float, y: float, size: float, ink: str = "accent") -> None:
        self.poly(move(points(SPARK), x, y, size / 21), ink)

    def burst(self, x: float, y: float, k: float) -> None:
        # 가장 긴 가시가 돌아가기 띠에 닿지 않게 하고 조각 오른쪽에 끝만 남는 가시는 빼요.
        pts = points(THORN)
        pts[0] = (pts[0][0], 96)
        self.poly(move(move(pts[:2] + pts[3:6] + pts[9:], -185, -180), x, y, k), "accent")

    def specks(self, zones, seed: int, holes=()) -> None:
        """뭉쳐서 흩어진 흰 먼지. holes(글 자리)에는 안 놓아요."""
        r = random.Random(seed)
        for cx, cy, sx, sy, n in zones:
            for _ in range(n):
                x, y = r.gauss(cx, sx), r.gauss(cy, sy)
                z = min(2.6, 0.35 + r.expovariate(1.9))
                if any(a <= x <= c and b <= y <= d for a, b, c, d in holes):
                    continue
                pts = [(x + z * math.cos(t + r.uniform(-0.4, 0.4)) * r.uniform(0.6, 1.1), y + z * math.sin(t + r.uniform(-0.4, 0.4)) * r.uniform(0.6, 1.1)) for t in (0, 1.25, 2.5, 3.8, 5)]
                self.poly(pts, "text", r.uniform(0.4, 0.75))

    def smoke(self, way: Points, wide, n: int = 22, alpha: float = 0.62) -> None:
        """가는 선 n 가닥으로 꼬이는 연기. way 는 가운데 길(아래 → 위), wide 는 그 자리의 폭이에요."""
        p, m = np.array(way, float), len(way)
        t = np.linspace(0, m - 1, 220)

        def smooth(v, at):
            i = min(int(at), m - 2)
            f, g = at - i, (lambda k: v[min(max(k, 0), m - 1)])
            a, b, c, d = g(i - 1), g(i), g(i + 1), g(i + 2)
            return 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f ** 3)

        mid = np.array([smooth(p, v) for v in t])
        width = np.array([smooth(np.array(wide, float), v) for v in t])
        d = np.gradient(mid, axis=0)
        d /= np.linalg.norm(d, axis=1)[:, None] + 1e-9
        side = np.stack([-d[:, 1], d[:, 0]], 1)
        x0, y0 = math.floor((mid[:, 0] - width).min() * D) - 4, math.floor(min(mid[:, 1].min(), 0) * D)
        w, h = math.ceil((mid[:, 0] + width).max() * D) + 4 - x0, math.ceil(mid[:, 1].max() * D) + 4 - y0
        got = np.zeros((h, w))
        for k in range(n):
            one = Image.new("L", (w * SS, h * SS))
            row = mid + side * (width * (k / (n - 1) - 0.5) + 1.6 * np.sin(t * 1.7 + k * 0.16) * width / 40)[:, None]
            ImageDraw.Draw(one).line([((x * D - x0) * SS, (y * D - y0) * SS) for x, y in row], fill=255, width=round(0.55 * D * SS), joint="curve")
            a = np.asarray(one.resize((w, h), Image.Resampling.BOX), float) / 255
            got = got + a * (1 - got)
        # 아래는 붉고 위로 갈수록 잿빛이에요
        up = np.clip((way[0][1] - (np.arange(h) + y0) / D) / (way[0][1] - way[-1][1]), 0, 1)
        stops = {"accent": (1, 0.6, 0), "muted": (0, 0.28, 0), "line": (0, 0, 1), "desk": (0, 0.12, 0)}
        self.put((got, x0, y0), {r: np.repeat(np.interp(up, (0, 0.38, 1), v)[:, None], w, 1) for r, v in stops.items()}, alpha)

    def incense(self, x: float, y: float, way: Points, wide) -> None:
        """향 한 벌: 연기 · 막대 · 별. (x, y) 가 별의 가운데예요."""
        self.smoke(way, wide)
        self.poly(move([(x - 0.6, y), (x + 0.9, y), (x + 0.9, 570), (x - 0.6, 570)], turn=-1.4, about=(x, y)), "text")
        self.poly(move(points(INCENSE), x - 117 * 0.6, y - 693 * 0.6, 0.6), "accent")

    def slats(self, cx: float, cy: float, k: float, pic: str, *, star: bool = True, stem: bool = True, only: range = range(5)) -> None:
        """큰 별 · 막대 · 어긋나게 잘린 다섯 조각(only 는 그릴 조각). pic 은 incense(향과 손) 또는 woods(나무 · 달 · 언덕)."""
        if stem:
            self.poly(move([(2, 0), (7, 0), (7, 1400), (2, 1400)], cx, cy, k, -1.25), "text")
        if star:
            self.poly(move(points(BIG_STAR), cx - 480 * k, cy - 480 * k, k), "accent")
        for i, (a, b, t, m) in enumerate(SLATS):
            if i not in only:
                continue
            x, y, w, h = -154 + 3.14 * a, -220 + 3.92 * t, 3.14 * (b - a), 3.92 * (m - t)
            self.poly(move(cut(x - 6, y - 6, w + 12, h + 12, 90 + i, 1.5, step=28), cx, cy, k), "desk")
            clip = self.shape(move(cut(x, y, w, h, 70 + i, 2.2, step=28), cx, cy, k))
            box = (cx + x * k, cy + y * k, w * k, h * k)
            if pic == "incense":
                self.game(clip, "incense-gray" if i == 3 else "incense", (cx - 156 * k, cy - 222 * k, 320 * k, 396 * k), ["desk", "muted"] if i == 3 else None)
                self.scene(clip, (1, 4, 1, 4, 1)[i], box, alt=True)
            elif i in (1, 4):
                self.scene(clip, i, box)
            else:
                name, light, aspect = {0: ("wood-a", "text", 100 / 380), 2: ("wood-b", "accent", 100 / 410), 3: ("wood-c", "text", 85 / 360)}[i]
                bw, bh = box[2] + 6 * k, box[3] + 6 * k
                fw = max(bw, bh * aspect)
                self.game(clip, name, (box[0] + box[2] / 2 - fw / 2, box[1] + box[3] / 2 - fw / aspect / 2, fw, fw / aspect), ["desk", light])
                self.scene(clip, 4 if i != 2 else 1, box, alt=True)

    def game(self, clip: Cover, name: str, at: tuple[float, ...], roles: list[str] | None = None) -> None:
        self.put(clip, {(name, tuple(round(v, 2) for v in at), tuple(roles or ())): 1})

    def scene(self, clip: Cover, kind: int, box: tuple[float, ...], *, alt: bool = False) -> None:
        """직접 그린 조각 그림. 1 = 초승달과 붉은 물결 · 4 = 어두운 붉은 하늘과 언덕."""
        x, y, w, h = box
        wave = lambda y0, a, b: [(x - 4 + (w + 8) * v / 24, y0 + a * math.sin(v / 24 * math.tau) + b * v / 24) for v in range(25)] + [(x + w + 4, y + h + 4), (x - 4, y + h + 4)]  # noqa: E731
        full = [(x - 3, y - 3), (x + w + 3, y - 3), (x + w + 3, y + h + 3), (x - 3, y + h + 3)]
        if kind == 1:
            self.poly(full, "cream", clip=clip, alt=alt)
            r, cx, cy = w * 0.46, x + w * 0.5, y + h * 0.3
            self.disc(cx, cy, r, "desk", clip, alt=alt, bite=(cx + r * 0.86, cy - r * 0.36, r))
            self.poly(wave(y + h * 0.63, -h * 0.012, h * 0.02), "accent", clip=clip, alt=alt)
        else:
            self.poly(full, "deep", clip=clip, alt=alt)
            self.poly(wave(y + h * 0.40, -h * 0.05, h * 0.14), "desk", clip=clip, alt=alt)
            self.poly(wave(y + h * 0.71, -h * 0.004, 0), "cream", clip=clip, alt=alt)

    def moon_slats(self, x: float, y: float, w: float, moon: tuple[float, float, float], seed: int, n: int, high: tuple[float, float], *,
                   gap: float = 7, ink: str = "slab", glow: str = "moon", dark: float | None = None, sway: float = 9, lean: float = 1, least: float = 22, most: float = 48) -> None:
        """어긋난 판자들과, 판자 안에서만 보이는 달. dark 는 달이 이운 만큼(0 = 보름 · 1 = 그믐)."""
        r = random.Random(seed)
        ws = [r.uniform(least, most) for _ in range(n)]
        f = (w - gap * (n - 1)) / sum(ws)
        px = x
        for i, q in enumerate(ws):
            q *= f
            h = r.uniform(*high)
            yy = y + r.uniform(-sway, sway) + (high[1] - h) * r.random()
            dy, turn = r.uniform(-7, 7), r.uniform(-lean, lean)
            clip = self.shape(move(cut(px, yy, q, h, seed * 50 + i, 1.2, step=18), turn=turn, about=(px + q / 2, yy)))
            self.put(clip, ink)
            mx, my, mr = moon
            self.disc(mx, my + dy, mr, glow, clip, phase=dark or 0)
            px += q + gap

    # ---- 종이와 글 ----
    def say(self, words: str, role: str, x: float, y: float, size: float, anchor: str = "center", **more) -> None:
        """글 한 줄. (x, y) 는 글의 가운데 높이예요."""
        self.words.append(text(words, role, (x, y), size, anchor=anchor, **more))

    def tall(self, words: str, x: float, base: float, size: float, role: str = "text", k: float = 1.75, edge: float = 3.5, seed: int = 1, gap: float | None = None) -> None:
        """세로로 늘린 손글씨 제목. base 는 글자 밑이에요."""
        gap = round(size * 0.05, 1) if gap is None else gap
        more = {"tall": k, "seed": seed, "spacing": gap}
        at = (x - size * 0.12 - 13, base - size * 0.11 - size * k * 1.6 * 0.22)
        for r, e in ((("desk", edge),) if edge else ()) + ((role, 0),):
            self.words.append(text(words, r, at, size, HAND, "left", **more, edge=e))

    def tag(self, x: float, y: float, w: float, h: float, words: str, turn: float, seed: int, size: float = 17, tone: str = "text") -> None:
        """살짝 삐뚤게 붙은 딱지."""
        cx, cy = x + w / 2, y + h / 2
        self.poly(move(cut(x, y, w, h, seed, 1.5), turn=turn, about=(cx, cy)), tone)
        self.say(words, {"text": "desk", "pair": "desk", "accent": "onAccent"}.get(tone, "text"), cx, cy, size, turn=turn)

    def strip(self, x: float, w: float, h: float, words: str, tone: str, seed: int, *, on: float = 0, star: bool = False, size: float = 19) -> None:
        """위에서 매달린 띠. on 만큼 더 내려오고, star 면 글 밑에 작은 별이 붙어요."""
        turn = random.Random(seed).uniform(-1.4, 1.4)
        role = {"text": "desk", "pair": "desk", "accent": "onAccent"}.get(tone, "text")
        axis = (x + w / 2, 0)
        self.poly(move(cut(x, 0, w, h + on, seed, 1.4, top=False), turn=turn, about=axis), tone)
        y = h + on - 15 - (15 if star else 0)
        if star:
            self.spark(*move([(x + w / 2, h + on - 14)], turn=turn, about=axis)[0], 20, "onAccent" if tone == "accent" else "accent")
        for ch in reversed(words):
            if ch == " ":
                y -= size * 0.45
                continue
            self.say(ch, role, *move([(x + w / 2, y - size * 0.36)], turn=turn, about=axis)[0], size)
            y -= size * 1.24

    def note(self, x: float, y: float, w: float, h: float, seed: int, turn: float = 0, ink=(1, "tr", 1.0), *, dark: bool = False,
             words: str = "", size: float = 22, dx: float = 0, dy: float = 0, star: bool = False) -> None:
        """먹이 번진 찢긴 종이. ink 는 (먹 그림 번호, 구석, 크기)."""
        k = 3
        W, H = round(w * k), round(h * k)
        r = random.Random(seed)
        mask = torn(W, H, r)
        near = np.asarray(Image.fromarray(mask.astype(np.float32)).resize((W // 3, H // 3), Image.Resampling.BOX).resize((W, H), Image.Resampling.BICUBIC), float)
        inner = np.clip(near * 2 - 1, 0, 1)  # 찢긴 끝은 결이 일어나요
        if dark:
            light = np.clip(sized(theme("murk"), W, H) + (1 - inner) * 0.12, 0, 1)
        else:
            light = np.clip(sized(theme("grain"), W, H) * 1.25, 0, 1.03)
            which, corner, much = ink
            blot = theme(f"blot-{which}")
            home = ("tr", "bl", "bl")[which - 1]
            if ("l" in corner) != ("l" in home):
                blot = blot[:, ::-1]
            if ("b" in corner) != ("b" in home):
                blot = blot[::-1]
            bh = round(min(W, H) * 0.62 * much)
            bw = round(bh * blot.shape[1] / blot.shape[0])
            blot = np.clip(sized(blot, bw, bh), 0, 1)
            yy, xx = np.mgrid[0:bh, 0:bw]
            blot = blot * np.clip(np.minimum(xx if "r" in corner else bw - 1 - xx, yy if "b" in corner else bh - 1 - yy) / 26, 0, 1)
            bx, by = W - bw - 5 if "r" in corner else 5, H - bh - 5 if "b" in corner else 5
            light[by:by + bh, bx:bx + bw] *= 1 - blot
            light = np.clip(light * (0.8 + 0.2 * inner), 0, 1)
        # 기울여서 제자리에
        size_, both = (round(w * D * 2), round(h * D * 2)), []
        for px in (mask, mask * light):
            im = Image.fromarray(px.astype(np.float32)).resize(size_, Image.Resampling.BICUBIC)
            im = im.rotate(-turn, Image.Resampling.BICUBIC, expand=True)
            both.append(im)
        ox, oy = (x + w / 2) * D - both[0].width / 4, (y + h / 2) * D - both[0].height / 4
        px0, py0 = math.floor(ox), math.floor(oy)
        page = (both[0].width // 2 + 2, both[0].height // 2 + 2)
        a, lit = (np.asarray(im.transform(page, Image.Transform.AFFINE, (2, 0, (px0 - ox) * 2, 0, 2, (py0 - oy) * 2), Image.Resampling.BILINEAR), float) for im in both)
        a, lit = np.clip(a, 0, 1), np.clip(lit, 0, 1)
        share = np.clip(np.divide(lit, a, out=np.zeros_like(a), where=a > 0.004), 0, 1)
        self.put((a, px0, py0), {"text": share, "desk": 1 - share})
        c = (x + w / 2, y + h / 2)
        if words:
            at = move([(c[0] + dx, c[1] + dy - (7 if star else 0))], turn=turn, about=c)[0]
            self.say(words, "text" if dark else "desk", *at, size, turn=turn)
        if star:
            self.spark(*move([(c[0] + dx, c[1] + dy + 23)], turn=turn, about=c)[0], 22)

    def title(self, x: float, y: float, h: float, else_: list[dict]) -> None:
        """게임 제목 글자(게임 파일에서). 못 읽으면 손글씨 제목이에요."""
        pad, wide = h * 0.067, h * 0.861
        rect = [round(v, 1) for v in (x - pad, y - pad, wide + 2 * pad, h + 2 * pad)]
        self.words += [{"draw": "game", "pic": "title-edge", "role": "desk", "rect": rect, "else": else_}, {"draw": "game", "pic": "title", "role": "text", "rect": rect}]

    # ---- 나누기 ----
    def layers(self, name: str) -> list[dict]:
        out = self._split(name, self.part, self.solid)
        games = [layer for layer in out if layer["draw"] == "game"]
        if games:
            games[0]["else"] = self._split(f"{name}-alt", self.alt, None)
        return out + self.words

    def _split(self, name: str, bag: dict, solid: str | None) -> list[dict]:
        keys = sorted(bag, key=lambda r: (1, str(r)) if isinstance(r, tuple) else (0, ORDER.index(r)))
        later, out = np.zeros((self.h * D, self.w * D), np.float64), []
        seen: dict[str, int] = {}
        for role in reversed(keys):
            share = bag[role]
            room = 1 - later
            a = np.divide(share, room, out=np.zeros_like(later), where=room > 0.004)
            later = later + share
            if role == solid and role == keys[0]:
                out.append({"draw": "box", "role": role, "rect": [0, 0, self.w, self.h]})
                continue
            a = np.clip(a, 0, 1)
            a[share < 0.002] = 0
            ys, xs = np.nonzero(a > 1 / 255)
            if not len(ys):
                continue
            x0, y0, x1, y1 = xs.min() // D, ys.min() // D, xs.max() // D + 1, ys.max() // D + 1
            tail = role[0] if isinstance(role, tuple) else role.lower()
            seen[tail] = seen.get(tail, 0) + 1
            file = f"{name}-{tail}{seen[tail] if seen[tail] > 1 else ''}.png"
            ART[file] = a[y0 * D:y1 * D, x0 * D:x1 * D]
            rect = [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]
            if isinstance(role, tuple):
                pic, at, roles = role
                out.append({"draw": "game", "pic": pic, "file": file, "rect": rect, "at": list(at)} | ({"roles": list(roles)} if roles else {}))
            else:
                out.append({"draw": "mask", "role": role, "file": file, "rect": rect})
        return out[::-1]


def crop(layers: list[dict]) -> tuple[list[int], list[int], list[dict]]:
    """화면 크기로 그린 겹을 그림이 있는 만큼만 잘라요. (자리, 크기, 겹)"""
    boxes = []
    for one in layers:
        x, y, w, h = one["rect"] if "rect" in one else (one["center"][0] - 20, one["center"][1] - one["size"] * 1.5, one["size"] * (len(one["text"]) + 1), one["size"] * 3)
        boxes.append((x, y, x + w, y + h))
    x0, y0 = (max(0, math.floor(min(b[i] for b in boxes))) for i in (0, 1))
    x1, y1 = min(960, math.ceil(max(b[2] for b in boxes))), min(540, math.ceil(max(b[3] for b in boxes)))

    def shift(one: dict) -> dict:
        out = dict(one)
        for key in ("rect", "at", "center"):
            if key in out:
                out[key] = [round(out[key][0] - x0, 2), round(out[key][1] - y0, 2), *out[key][2:]]
        if "else" in out:
            out["else"] = [shift(v) for v in out["else"]]
        return out

    return [x0, y0], [x1 - x0, y1 - y0], [shift(v) for v in layers]


def torn(W: int, H: int, r: random.Random) -> np.ndarray:
    """손으로 찢은 네모(3배 크기). 큰 흔들림 위에 잔 결이 있어요."""
    def walk(n: int) -> list[float]:
        v, out = 0.0, []
        for _ in range(n):
            v = v * 0.82 + r.uniform(-1, 1) * 1.95
            out.append(v + r.uniform(-0.5, 0.5) * 1.3)
        return out

    pad = 7
    nx, ny = max(4, (W - 2 * pad) // 7), max(4, (H - 2 * pad) // 7)
    k = [r.uniform(-3, 3) for _ in range(8)]
    c = [(pad + k[0], pad + k[1]), (W - pad + k[2], pad + k[3]), (W - pad + k[4], H - pad + k[5]), (pad + k[6], H - pad + k[7])]
    pts = []
    for e, n in enumerate((nx, ny, nx, ny)):
        (x0, y0), (x1, y1), j = c[e], c[(e + 1) % 4], walk(n)
        for i in range(n):
            x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            pts.append(((x + (j[i] if e % 2 else 0)) * 2, (y + (0 if e % 2 else j[i])) * 2))
    m = Image.new("L", (W * 2, H * 2))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return np.asarray(m.resize((W, H), Image.Resampling.BOX), float) / 255


def tipper(cx: float, cy: float, k: float):
    """별의 실제 꼭짓점에서 조금 안쪽에 실을 걸어요."""
    ends = points(BIG_STAR)[::2]
    return lambda i: (cx + (ends[i][0] - 480) * k * 0.98, cy + (ends[i][1] - 480) * k * 0.98)


def hanging_threads(star: tuple[float, float, float], left: int, seed: int) -> list[tuple]:
    """허공이나 틈에서 끝나지 않게 다섯 조각 안으로 실을 넣어요."""
    cx, cy, k = star
    r = random.Random(seed)
    rows = []
    for i in range(12):
        a, b, t, m = SLATS[i % len(SLATS)]
        x = cx + k * (3.14 * r.uniform(a + 3, b - 3) - 154)
        y = cy + k * (3.92 * r.uniform(t + 25, m - 25) - 220)
        rows.append((r.uniform(left, 960), -4, x, y, 0))
    return rows
