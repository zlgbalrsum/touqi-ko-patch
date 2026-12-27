"""README · 폰 안내 · 릴리스 글에 쓰는 그림을 그려요. 손으로 고치지 않고 이 파일을 고친 뒤 다시 돌려요.

  python -B tools/build_readme_art.py            # docs/head.svg · docs/readme/*.svg 만들기
  python -B tools/build_readme_art.py --shots 폴더  # 스킨 화면 여섯 장(skin-menu · talk · choice · save · config · mods .png)도 바꿔 끼우기
  python -B tools/build_readme_art.py --ink      # 먹 번짐 그림(tools/readme-art/ink-*.webp)까지 새로 굽기(numpy · Pillow)
  python -B tools/build_readme_art.py --check    # 바꾸지 않고, 그림이 이 대본과 다르면 실패

이름은 config/brand.json, 머리 그림의 숫자는 README 「개요」 표에서 읽어요. 별 · 향 · 먼지 모양은 tools/readme-art/shape.json 이에요.
글자는 모두 길(path)로 바꿔 넣어서 글꼴이 없는 기기에서도 그대로 보여요. 움직임은 svg 안 CSS 뿐이고, 움직임 줄이기를 켜면 멈춰요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import base64
import io
import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import quoteattr

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
BOX = Path(__file__).resolve().parent / "readme-art"
SHAPE = json.loads((BOX / "shape.json").read_text(encoding="utf-8"))
NAME = json.loads((ROOT / "config/brand.json").read_text(encoding="utf-8"))["nameKo"]
LIMIT = 300 * 1024

INK, RED, GOLD, BONE, ONRED, DEEP = "#100e0d", "#c13623", "#c89b34", "#e6ddd0", "#fff4e8", "#6b1f17"
# 바탕에 따라 바뀌는 것만 여기에 둬요. 별 · 조각 · 띠의 색은 두 바탕이 같아요
TONE = {
    "dark": dict(ground=INK, text=BONE, muted="#b3a899", note="#e6ddd0", slab="#453d37", moon="#d8cebf", dust="#a79c8e", t0="#5a1a16", t1="#9c2c1f", s0=RED, s1="#8d5148", s2="#5b524c", edge="#0d1117", char="#3d3631", num="#ef6b53"),
    "light": dict(ground="#e6ddd0", text=INK, muted="#4f463e", note="#fbf6ec", slab="#2a2522", moon=BONE, dust="#6d6257", t0="#c98d7e", t1="#b8442f", s0=RED, s1="#a8604f", s2="#93887b", edge="#ffffff", char="#2a2522", num=RED),
}


RIM = ' stroke="#8f8373" stroke-width="1.3"'  # 밝은 바탕에서 뼈색 종이가 묻히지 않게 두르는 가는 선


def n(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def pts(p) -> str:
    return "M" + "L".join(f"{n(x)} {n(y)}" for x, y in p) + "Z"


def torn(x, y, w, h, seed, amp=2.0, step=15, side=None):
    """가위로 자른 듯한 종이. 곧은 토막선이고 꼭짓점마다 조금씩만 어긋나요."""
    r = random.Random(seed)
    side = amp * .6 if side is None else side
    out = []
    for (ax, ay), (bx, by), a in (((x, y), (x + w, y), amp), ((x + w, y), (x + w, y + h), side), ((x + w, y + h), (x, y + h), amp), ((x, y + h), (x, y), side)):
        k = max(2, round(math.hypot(bx - ax, by - ay) / step))
        for i in range(k):
            t = (i + (r.uniform(-.25, .25) if i else 0)) / k
            px, py, j = ax + (bx - ax) * t, ay + (by - ay) * t, r.uniform(-a, a)
            out.append((px + (j if ax == bx else 0), py + (j if ay == by else 0)))
    return out


@lru_cache
def _font(name: str):
    f = TTFont(str(BOX / f"{name}.woff2"))
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


@lru_cache
def _spare():
    f = TTFont(str(ROOT / "mods/look/font-700.woff2"))
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


def _run(font, words, size, gap):
    x = 0.0
    for ch in words:
        g, c, em = _font(font)
        if ord(ch) not in c:  # 이름을 바꿔서 줄인 글꼴에 없는 글자가 와도 빈칸이 되지 않게
            g, c, em = _font("hanja") if ch in "頭七" else _spare()
        if ord(ch) not in c:
            raise ValueError(f"그림 글꼴에 「{ch}」가 없어요. tools/readme-art 의 글꼴을 다시 줄여 주세요.")
        k = size / em
        yield g, g[c[ord(ch)]], k, x
        x += g[c[ord(ch)]].width * k + gap


def width(words, size, font="batang", gap=0.0):
    last = 0.0
    for _, g, k, x in _run(font, words, size, gap):
        last = x + g.width * k
    return last


def text(words, x, y, size, fill, font="batang", anchor="start", gap=0.0, tall=1.0, bold=0.0, edge=None, jitter=0, wide=1.0):
    """글자를 길로 바꿔요. tall 은 아래를 축으로 세로로 늘인 배율, edge 는 (색, 굵기) 테, jitter 는 글자마다 기울 씨앗."""
    full = width(words, size, font, gap) * wide
    x -= {"start": 0, "middle": full / 2, "end": full}[anchor]
    r = random.Random(jitter)
    d = ""
    for glyphs, g, k, gx in _run(font, words, size, gap):
        pen = SVGPathPen(glyphs, n)
        a = math.radians(r.uniform(-2.2, 2.2)) if jitter else 0
        dy = r.uniform(-1.6, 1.6) if jitter else 0
        c, s = math.cos(a), math.sin(a)
        kx, ky = k * wide, k * tall
        g.draw(TransformPen(pen, (c * kx, s * kx, s * ky, -c * ky, x + gx * wide, y + dy)))
        d += pen.getCommands()
    line = f' stroke="{fill}" stroke-width="{bold}" stroke-linejoin="round"' if bold else ""
    under = f'<path d="{d}" fill="{edge[0]}" stroke="{edge[0]}" stroke-width="{edge[1]}" stroke-linejoin="round"/>' if edge else ""
    return f'{under}<path d="{d}" fill="{fill}"{line}/>'


def vertical(words, cx, bottom, size, fill, step=1.16, bold=.5):
    """아래 끝에서 위로 세우는 세로 글. 띄어쓰기는 반 칸이에요."""
    out, y = "", bottom
    for c in reversed(words):
        if c == " ":
            y -= size * .5
            continue
        out += text(c, cx, y, size, fill, anchor="middle", bold=bold)
        y -= size * step
    return out


def star(kind, x, y, k, fill=RED, turn=0.0, cls=""):
    c = {"큰별_960": 480, "가시별_360": 180, "작은별_24": 0}[kind]
    return f'<g transform="translate({n(x)} {n(y)}) rotate({turn}) scale({k})"><g{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}><path transform="translate({-c} {-c})" d="{SHAPE[kind]}" fill="{fill}"/></g></g>'


def dust(spots, seed, fill, op=.7):
    """(가운데 x, y, 퍼짐 x, y, 알 수) 묶음으로 뭉쳐 흩어져요."""
    r, d = random.Random(seed), ""
    for cx, cy, sx, sy, k in spots:
        for _ in range(k):
            x, y, z = r.gauss(cx, sx), r.gauss(cy, sy), min(3.6, .5 + r.expovariate(1.25))
            a0, m = r.random() * 6.28, r.choice((4, 5, 6))
            d += pts([(x + z * r.uniform(.6, 1.1) * math.cos(a0 + i * 6.28 / m), y + z * r.uniform(.6, 1.1) * math.sin(a0 + i * 6.28 / m)) for i in range(m)])
    return f'<path class="dust" d="{d}" fill="{fill}" opacity="{op}"/>'


@lru_cache
def _ink(i: int) -> str:
    return "data:image/webp;base64," + base64.b64encode((BOX / f"ink-{i}.webp").read_bytes()).decode("ascii")


def bake_ink() -> None:
    """왼쪽 위 구석에서 번져 나온 먹을 숫자로 만들어요(사진이 아니에요). 물기를 따라 구불거린 테두리를 겹겹이 두고, 테마다 먹이 살짝 고여요."""
    import numpy as np
    from PIL import Image, ImageFilter

    N = 200
    for i in range(4):
        r = np.random.default_rng(700 + i)

        def fog(z):
            m = 3 * z + 2
            a = Image.fromarray((r.random((N + 2 * int(m), N + 2 * int(m))) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(z))
            a = np.asarray(a, "float32")[int(m):int(m) + N, int(m):int(m) + N]
            return (a - a.mean()) / (a.std() + 1e-6)

        yy, xx = np.mgrid[0:N, 0:N] / N
        cloud = np.abs(fog(9)) * .5 + np.abs(fog(4)) * .27 + np.abs(fog(2)) * .11  # 접힌 구름 결: 테두리가 몽글몽글하게 갈라져요
        far = np.hypot(xx * (1.05, .92, 1.15, .95)[i], yy * (1, 1.18, .92, 1.1)[i]) + fog(17) * .05 + cloud * .17
        out = np.zeros((N, N))
        for edge, deep, soft in ((.98, .1, .05), (.86, .15, .035), (.72, .26, .04), (.55, .4, .07), (.38, .6, .12)):
            q = edge - far
            body = np.clip(q / soft, 0, 1)
            rim = np.exp(-((q - soft) / .022) ** 2) * .1 * (q > 0)
            out = 1 - (1 - out) * (1 - np.clip(body * deep + rim, 0, .96))
        im = np.zeros((N, N, 4), "uint8")
        im[..., :3] = (20, 17, 15)
        im[..., 3] = np.clip(out * np.clip((1 - np.maximum(xx, yy)) / .08, 0, 1), 0, .97) * 255
        Image.fromarray(im).save(BOX / f"ink-{i}.webp", quality=30, alpha_quality=64, method=6)


def ink(x, y, size, corner, seed, op=1.0):
    """종이 구석에서 번진 먹. 구석에 따라 뒤집어 얹어요."""
    z = n(size * 1.75)
    return f'<g transform="translate({n(x)} {n(y)}) scale({-1 if "r" in corner else 1} {-1 if "b" in corner else 1})" opacity="{min(1, op):.2f}"><use href="#k{seed % 4}" transform="scale({float(z) / 300:.3f})"/></g>'


def n2(v):
    return f"{v:.2f}".lstrip("0")


class Art:
    def __init__(self, w, h, label, tone=None):
        self.w, self.h, self.label, self.t, self.body, self.defs, self.css, self.k = w, h, label, TONE.get(tone, {}), [], [], [], 0
        self.glyphs = {}

    def add(self, *s):
        self.body += s

    def id(self):
        self.k += 1
        return f"c{self.k}"

    def clip(self, poly):
        i = self.id()
        self.defs.append(f'<clipPath id="{i}"><path d="{pts(poly)}"/></clipPath>')
        return i

    def note(self, x, y, w, h, seed, turn, words="", fill=None, bloom=None, seen=None):
        """먹 번진 종이. words 는 종이 위에 얹을 svg 조각."""
        fill = fill or self.t["note"]
        p = torn(x, y, w, h, seed, 2.4, 13, 2)
        inner = ""
        if bloom:
            corner, size, deep = bloom
            inner = f'<g clip-path="url(#{self.clip(p)})">{ink(x + (w if "r" in corner else 0), y + (h if "b" in corner else 0), size, corner, seed, op=deep)}</g>'
        self.add(f'<g transform="rotate({turn} {n(x + w / 2)} {n(y + h / 2)})"><path d="{pts(p)}" fill="{fill}"/>{inner}<path d="{pts(p)}" fill="none"{RIM if self.t.get("edge") == "#ffffff" and fill != "#1f1a17" else ' stroke="none"'}/>{words}</g>')

    def write(self, words, x, y, size, fill, anchor="start", bold=0.0, gap=0.0):
        """본문 글. 같은 글자는 한 번만 담고 돌려 써서, 글이 많은 폰 안내 그림이 가벼워요."""
        x -= {"start": 0, "middle": .5, "end": 1}[anchor] * width(words, size, gap=gap)
        out = ""
        for glyphs, g, k, gx in _run("batang", words, size, gap):
            pen = SVGPathPen(glyphs, lambda v: str(round(v)))
            g.draw(pen)
            if d := pen.getCommands():
                if d not in self.glyphs:
                    self.glyphs[d] = f"t{len(self.glyphs)}"
                    self.defs.append(f'<path id="{self.glyphs[d]}" d="{d}"/>')
                out += f'<use href="#{self.glyphs[d]}" transform="translate({n(x + gx)} {n(y)}) scale({k:.4f} {-k:.4f})"' + (f' stroke-width="{bold / k:.0f}"' if bold else "") + "/>"
        return f'<g fill="{fill}"' + (f' stroke="{fill}" stroke-linejoin="round"' if bold else "") + f">{out}</g>"

    def threads(self, lines, op=1.0):
        """(x1, y1, x2, y2, 밝음 0/1) 실. 세 묶음으로 나눠 따로 흔들려요."""
        out = ["", "", ""]
        for i, (a, b, c, d, hi) in enumerate(lines):
            out[i % 3] += f'<path d="M{n(a)} {n(b)}L{n(c)} {n(d)}" stroke="{self.t["t1" if hi else "t0"]}" stroke-width="{1.5 if hi else 1.1}"/>'
        self.add(*(f'<g class="th th{i}" fill="none" opacity="{op}">{g}</g>' for i, g in enumerate(out)))
        self.css.append(".th{animation:th 9s ease-in-out infinite alternate}.th1{animation-duration:12s;animation-delay:-4s}.th2{animation-duration:15s;animation-delay:-7s}@keyframes th{from{transform:translateX(-2.5px)}to{transform:translateX(2.5px)}}")

    def smoke(self, line, wide, strands=20, w=.9, op=.75, seed=0):
        """가운데 길 line 을 따라 strands 가닥. wide 는 점마다의 폭(반대로 꼬이면 음수)."""
        g = f"g{self.id()}"
        self.defs.append(f'<linearGradient id="{g}" gradientUnits="userSpaceOnUse" x1="{n(line[0][0])}" y1="{n(line[0][1])}" x2="{n(line[-1][0])}" y2="{n(line[-1][1])}"><stop stop-color="{self.t["s0"]}"/><stop offset=".45" stop-color="{self.t["s1"]}"/><stop offset="1" stop-color="{self.t["s2"]}"/></linearGradient>')
        packs = ["", "", ""]
        for i in range(strands):
            u = i / (strands - 1) - .5
            q = []
            for j, (x, y) in enumerate(line):
                a, b = line[max(0, j - 1)], line[min(len(line) - 1, j + 1)]
                L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
                q.append((x - (b[1] - a[1]) / L * wide[j] * u, y + (b[0] - a[0]) / L * wide[j] * u))
            d = f"M{n(q[0][0])} {n(q[0][1])}"
            for j in range(len(q) - 1):  # 점을 지나는 부드러운 곡선
                p0, p1, p2, p3 = q[max(0, j - 1)], q[j], q[j + 1], q[min(len(q) - 1, j + 2)]
                d += f"C{n(p1[0] + (p2[0] - p0[0]) / 6)} {n(p1[1] + (p2[1] - p0[1]) / 6)} {n(p2[0] - (p3[0] - p1[0]) / 6)} {n(p2[1] - (p3[1] - p1[1]) / 6)} {n(p2[0])} {n(p2[1])}"
            packs[i % 3] += d
        o = f"{n(line[0][0])}px {n(line[0][1])}px"
        self.add(*(f'<path class="sm sm{i}" style="transform-origin:{o}" d="{d}" fill="none" stroke="url(#{g})" stroke-width="{w}" opacity="{op}"/>' for i, d in enumerate(packs)))
        self.css.append(".sm{animation:sm 11s ease-in-out infinite alternate}.sm1{animation-duration:14s;animation-delay:-5s}.sm2{animation-duration:17s;animation-delay:-9s}@keyframes sm{from{transform:rotate(-.9deg) skewX(-1.4deg)}to{transform:rotate(.9deg) skewX(1.4deg)}}")

    def slats(self, x, y, w, h, gap, seed, moon=None, fill=None, amp=.22):
        """세로로 어긋난 판자들. moon = (cx, cy, r) 이면 판자 안에만 달이 보여요."""
        r, px, i = random.Random(seed), x, 0
        while px < x + w - 14:
            q = min(r.uniform(26, 58), x + w - px)
            hh = h * r.uniform(1 - amp * 1.4, 1)
            yy = y + (h - hh) * r.random()
            p = torn(px, yy, q, hh, seed * 40 + i, 1.3, 20)
            out = f'<path d="{pts(p)}" fill="{fill or self.t["slab"]}"/>'
            if moon and px - moon[2] < moon[0] < px + q + moon[2]:
                out += f'<circle clip-path="url(#{self.clip(p)})" cx="{moon[0]}" cy="{n(moon[1] + r.uniform(-7, 7))}" r="{moon[2]}" fill="{self.t["moon"]}"/>'
            self.add(f'<g class="sl" style="animation-delay:-{i * 1.7 % 9:.1f}s">{out}</g>')
            px += q + r.uniform(gap * .7, gap * 1.4)
            i += 1
        self.css.append(SLAT)

    def done(self) -> str:
        used = sorted({int(k) for k in re.findall(r'href="#k(\d)"', "".join(self.body))})
        self.defs += [f'<image id="k{k}" width="300" height="300" href="{_ink(k)}"/>' for k in used]
        css = "".join(dict.fromkeys(self.css))
        if css:
            css += "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-label={quoteattr(self.label)}>\n'
                + (f"<style>{css}</style>\n" if css else "") + (f'<defs>{"".join(self.defs)}</defs>\n' if self.defs else "") + "\n".join(self.body).replace("/><", "/>\n<").replace("ZM", "Z\nM") + "\n</svg>\n")  # 줄이 길면 이름 맞추기 도구가 몇 분씩 걸려서 잘게 끊어요


SLAT = ".sl{animation:sl 8s ease-in-out infinite alternate}@keyframes sl{from{transform:translateY(-2.5px)}to{transform:translateY(2.5px)}}"
BREATH = ".big{animation:br 10s ease-in-out infinite alternate}@keyframes br{from{transform:rotate(-1deg) scale(.985)}to{transform:rotate(1deg) scale(1.02)}}"


# ===== 조각에 넣는 그림 — 모두 여기서 직접 그려요 =====
def curve(q):
    d = f"M{n(q[0][0])} {n(q[0][1])}"
    for j in range(len(q) - 1):
        p0, p1, p2, p3 = q[max(0, j - 1)], q[j], q[j + 1], q[min(len(q) - 1, j + 2)]
        d += f"C{n(p1[0] + (p2[0] - p0[0]) / 6)} {n(p1[1] + (p2[1] - p0[1]) / 6)} {n(p2[0] - (p3[0] - p1[0]) / 6)} {n(p2[1] - (p3[1] - p1[1]) / 6)} {n(p2[0])} {n(p2[1])}"
    return d


SWIRL = ("M160 236C158 214 190 206 184 180C178 156 140 164 136 128C132 88 178 66 208 92C232 114 214 152 186 146C164 140 168 112 188 116", "M168 206C200 190 236 186 232 142C230 112 214 78 178 72C140 66 108 92 112 132",
         "M150 226C120 214 88 208 92 170C96 144 126 146 122 168C118 184 100 180 104 168", "M196 210C222 212 262 214 262 184C262 164 238 166 242 180", "M44 236C16 214 20 176 46 170C66 166 70 190 54 194", "M44 236C60 246 78 244 90 236",
         "M276 238C304 216 302 176 276 170C256 166 252 190 268 194", "M22 150C10 126 34 108 26 82", "M296 152C312 126 288 108 298 82")
HANDS = ("M-6 306C22 300 38 286 56 268C70 254 92 250 106 254C116 258 112 268 100 272C88 276 80 284 78 294C96 290 124 284 142 288C152 291 150 300 140 302L104 308C122 306 138 306 146 311C152 316 146 323 136 323L102 326C116 326 130 328 134 334C137 341 130 346 120 345C94 344 70 352 44 372C30 382 12 390 -6 392",
         "M320 300C292 296 278 282 262 266C248 252 226 248 214 254C206 259 210 268 222 272C232 276 238 284 240 294C224 288 204 284 190 288C181 291 183 300 192 302L220 308C206 306 194 307 188 312C183 318 189 324 198 324L222 327C210 327 200 329 197 335C195 342 201 346 210 345C234 345 256 354 278 372C292 383 306 390 320 392")


def altar(gray=False):
    """314×392 칸의 향 그림: 두 손이 받친 향 한 대에서 연기가 말려 올라가요. 어둠 속에서 빛나는 선이에요."""
    a, b, c, e = ("#a59b8e", "#5a534b", "#26221f", "#57504a") if gray else ("#e2461f", "#8f2415", "#1c2c5c", "#31448c")
    k = "g" if gray else "c"
    out = (f'<radialGradient id="al{k}1"><stop stop-color="{c}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient><radialGradient id="al{k}2"><stop stop-color="{b}"/><stop offset="1" stop-color="{b}" stop-opacity="0"/></radialGradient>'
           '<rect x="-20" y="-20" width="354" height="432" fill="#060505"/>')
    for g, x, y, r, z in ((1, 14, 96, 92, 118), (2, 4, 176, 66, 74), (1, 304, 84, 80, 110), (2, 312, 168, 64, 84), (2, 157, 178, 96, 120), (1, 40, 372, 90, 60), (2, 276, 372, 96, 56)):
        out += f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{z}" fill="url(#al{k}{g})" opacity="{.62 if y != 178 else .5}"/>'
    out += f'<path d="M66 -12A92 60 0 0 0 250 -12Z" fill="{a if gray else RED}"/><path d="M52 -12A106 76 0 0 0 264 -12" fill="none" stroke="{b}" stroke-width="4"/>'
    for w, color, op, dx in ((15, a, .1, 0), (9, b, .55, 0), (4.6, e, .9, -4), (4.8, a, 1, 0)):  # 번진 빛 → 어긋난 푸른 선 → 밝은 선
        out += f'<path d="{"".join(SWIRL + HANDS)}" transform="translate({dx} {-dx * .75})" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}"/>'
    out += f'<rect x="149" y="242" width="5" height="170" fill="{e}"/><rect x="154" y="240" width="13" height="172" fill="{a}"/><circle cx="160.5" cy="238" r="17" fill="{a}" opacity=".35"/><circle class="em" cx="160.5" cy="238" r="8.5" fill="{"#d8cebf" if gray else "#ffd9a0"}"/>'
    return out


def altar_five(a, x, y, w, h, seed, back=None, move=True, dy=0.0):
    """향 그림을 다섯 조각에 나눠 걸어요. 넷째 조각만 잿빛이에요."""
    a.defs += [f'<g id="{i}">{altar(g)}</g>' for i, g in (("al0", False), ("al1", True))]
    five(a, x, y, w, h, [(lambda *b, g=(i == 3): f'<use href="#al{int(g)}" transform="translate({x} {n(y + dy)}) scale({w / 314:.4f} {(w if dy else h) / (314 if dy else 392):.4f})"/>') for i in range(5)], seed, back, move)
    a.css.append(".em{animation:em 3.6s ease-in-out infinite alternate}@keyframes em{from{opacity:.55}to{opacity:1}}")


def branches(r, x, y, a, L, w, out, deep=0):
    """가지. 짧은 토막을 이어 삐뚤게 자라요."""
    q = [(x, y)]
    for _ in range(4):
        a += r.uniform(-.22, .22)
        x, y = x + math.cos(a) * L / 4, y + math.sin(a) * L / 4
        q.append((x, y))
        if deep < 2 and r.random() < .62:
            branches(r, x, y, a + r.choice((-1, 1)) * r.uniform(.45, .95), L * r.uniform(.45, .7), w * .55, out, deep + 1)
    left, right = [], []
    for i, (px, py) in enumerate(q):
        z = w * (1 - i / 4.4) / 2
        left.append((px + math.sin(a) * z, py - math.cos(a) * z))
        right.append((px - math.sin(a) * z, py + math.cos(a) * z))
    out.append(pts(left + right[::-1]))


def wood(x, y, w, h, seed, back, dark, trunk=.34):
    """나무 한 조각: 굵은 줄기 하나와 가지, 껍질의 긴 틈."""
    r = random.Random(seed)
    cx, tw = x + w * r.uniform(.4, .75), w * trunk
    L, R = [], []
    lean = r.uniform(-.16, .16) * w
    for i in range(15):
        t = i / 14
        c = cx + lean * (t - .5) * 2
        z = tw * (.4 + .2 * t)
        L.append((c - z + r.uniform(-2.6, 2.6), y - 6 + (h + 12) * t))
        R.append((c + z + r.uniform(-2.6, 2.6), y - 6 + (h + 12) * t))
    out = []
    for _ in range(5):
        t = r.uniform(.12, .75)
        s = r.choice((-1, 1))
        branches(r, cx + lean * (t - .5) * 2, y + h * t, -math.pi / 2 + s * r.uniform(.4, 1.1), h * r.uniform(.3, .5), w * .13, out)
    bark = "".join(f"M{n(cx + r.uniform(-.3, .3) * tw)} {n(yy)}l{n(r.uniform(-2, 2))} {n(r.uniform(14, 40))}" for yy in [y + h * r.random() for _ in range(13)])
    twigs = "".join('<path d="' + o + '"/>' for o in out)
    return f'<rect x="{n(x - 6)}" y="{n(y - 8)}" width="{n(w + 12)}" height="{n(h + 16)}" fill="{back}"/><path d="{pts(L + R[::-1])}" fill="{dark}"/><g fill="{dark}">{twigs}</g><path d="{bark}" stroke="{back}" stroke-width="1.3" fill="none" opacity=".35"/>'


CUT5 = ((0, .188, .108, .84), (.20, .396, .027, .95), (.41, .686, .068, 1.0), (.70, .877, -.006, .85), (.891, 1.0, .072, .92))


def five(a: Art, x, y, w, h, pics, seed, back=None, move=True):
    """세로로 어긋난 다섯 조각. pics 는 조각마다의 그림(칸 좌표 → svg). back 은 별과 떼어 줄 바탕색."""
    for i, (l, r, t, b) in enumerate(CUT5):
        px, py, pw, ph = x + w * l, y + h * t, w * (r - l), h * (b - t)
        p = torn(px, py, pw, ph, seed + i, 1.6, 17, 1)
        under = f'<path d="{pts(torn(px - 4, py - 4, pw + 8, ph + 8, seed + 50 + i, 1.2, 24, .8))}" fill="{back}"/>' if back else ""
        a.add(f'<g{f" class={chr(34)}sl{chr(34)} style={chr(34)}animation-delay:-{i * 2.3:.1f}s{chr(34)}" if move else ""}>{under}<g clip-path="url(#{a.clip(p)})">{pics[i](px, py, pw, ph)}</g></g>')
    if move:
        a.css.append(SLAT)


def moon_hill(x, y, w, h):
    r = w * .4
    cx, cy = x + w * .56, y + h * .3
    return (f'<rect x="{n(x - 6)}" y="{n(y - 8)}" width="{n(w + 12)}" height="{n(h + 16)}" fill="#d8cbb8"/><path d="M{n(cx + r * .2)} {n(cy - r)}A{n(r)} {n(r)} 0 1 0 {n(cx + r * .92)} {n(cy + r * .55)}A{n(r * .98)} {n(r * .98)} 0 0 1 {n(cx + r * .2)} {n(cy - r)}Z" fill="{INK}"/>'
            f'<path d="M{n(x - 6)} {n(y + h * .63)}C{n(x + w * .3)} {n(y + h * .58)} {n(x + w * .55)} {n(y + h * .72)} {n(x + w + 6)} {n(y + h * .67)}V{n(y + h + 8)}H{n(x - 6)}Z" fill="{RED}"/>')


def dark_hill(x, y, w, h):
    return (f'<rect x="{n(x - 6)}" y="{n(y - 8)}" width="{n(w + 12)}" height="{n(h + 16)}" fill="{DEEP}"/><path d="M{n(x - 6)} {n(y + h * .36)}C{n(x + w * .4)} {n(y + h * .32)} {n(x + w * .5)} {n(y + h * .54)} {n(x + w + 6)} {n(y + h * .53)}V{n(y + h + 8)}H{n(x - 6)}Z" fill="#14110f"/>'
            f'<path d="M{n(x - 6)} {n(y + h * .72)}Q{n(x + w * .5)} {n(y + h * .69)} {n(x + w + 6)} {n(y + h * .71)}V{n(y + h + 8)}H{n(x - 6)}Z" fill="#d8cbb8"/>')


def woods(s):
    return [lambda *b: wood(*b, s, "#d8cbb8", "#1d1815"), moon_hill, lambda *b: wood(*b, s + 4, "#d3402a", "#14100e", .24), lambda *b: wood(*b, s + 9, "#cfc2af", "#1d1815"), dark_hill]


def facts():
    """README 「개요」 표의 네 줄 [(이름, 값)]."""
    part = (ROOT / "README.md").read_text(encoding="utf-8").partition('id="01-개요"')[2].partition('id="02-설치"')[0]
    rows = [[c.strip() for c in row.strip("|").split("|")] for row in re.findall(r"^\|.+\|$", part, re.M)][2:]
    if len(rows) != 4 or any(len(r) != 2 or not all(r) for r in rows):
        raise ValueError("README 「개요」 표는 머리글 아래 네 줄 · 두 칸이어야 머리 그림에 넣을 수 있어요.")
    return [(a, b.split(" · ")[0]) for a, b in rows]


# ===== 그림 하나하나 =====
TIPS = [(398, 57.9), (575.1, 148.4), (800.5, 136.3), (765.3, 387.3), (875.1, 542.6)]
HANG = (("본편", "red"), ("DLC", "bone"), ("모드팩", "gold"), ("폰으로 하기", "char"))  # 이 파일 하나에 든 것


def head(phone=False):
    """머리 그림. 원작처럼 어두운 종이 한 장이라 밝은 화면에서도 그대로 써요. 폰에는 세로로 긴 꼴이 따로 나와요."""
    tone = "dark"
    W, H = (720, 1010) if phone else (1200, 690)
    a = Art(W, H, f"{NAME} 한국어 패치", tone)
    t, G = a.t, a.t["ground"]
    frame = torn(4, 4, W - 8, H - 8, 9, 3.6, 25, 3.6)
    a.add(f'<path d="{pts(frame)}" fill="{G}"/><g clip-path="url(#{a.clip(frame)})">')
    HX, HY, K = (330, 338, .7) if phone else (372, 330, .72)
    a.add(dust([(70, 90, 36, 40, 16), (660, 330, 30, 60, 16), (60, 480, 24, 60, 12), (560, 90, 50, 30, 12)] if phone else [(80, 130, 40, 50, 20), (640, 96, 60, 40, 20), (640, 600, 60, 30, 16), (1130, 330, 26, 60, 14), (50, 420, 26, 70, 14), (1100, 640, 50, 18, 14)], 4, t["dust"]))
    P = [(HX, HY), (HX - 84, HY - 74), (HX - 214, HY - 132), (HX - 262, HY - 214), (HX - 214, HY - 290), (HX - 236, HY - 360)]
    a.smoke(P, (0, 26, 60, 46, 30, 64), 26, .9, .85)
    # 매달린 띠가 가리는 오른쪽 위를 비우고 쪽지를 어긋나게 걸어요
    notes = ([(40, 700, 308, 132, -2.4, ("tr", 72, 1)), (372, 682, 308, 132, 1.8, ("br", 78, 1)), (56, 846, 300, 128, 1.6, ("br", 70, 1)), (380, 832, 300, 128, -2, ("tr", 80, .95))] if phone else
             [(700, 236, 226, 178, -3, ("tr", 60, 1)), (940, 262, 206, 176, 2.6, ("br", 58, 1)), (716, 428, 214, 178, 2, ("br", 50, 1)), (946, 452, 200, 172, -2.6, ("tr", 84, .95))])
    tip = lambda i: (HX + (TIPS[i][0] - 480) * K, HY + (TIPS[i][1] - 480) * K)
    r = random.Random(23)
    mid = lambda i: (notes[i][0] + r.uniform(30, notes[i][2] - 30), notes[i][1] + r.uniform(20, 60))
    L = [(r.uniform(W * .46, W * .96), -6, *mid(k % (2 if phone else 4)), 0) for k in range(20)] + [(r.uniform(W * .5, W), -6, *mid(k % (2 if phone else 4)), 1) for k in range(10)]
    L += [(*tip(2), *mid(i), 1) for i in ((1, 1, 0) if phone else (0, 1, 0, 2, 3))] + [(*tip(3), *mid(i), 1) for i in ((1, 1) if phone else (0, 2))] + [(*tip(1), W * .62, -6, 1), (*tip(2), W * .82, -6, 1), (*tip(2), W * .71, -6, 1), (*tip(4), *mid(1 if phone else 2), 1)]
    a.threads(L)
    a.add(f'<path d="M{HX + 1} {HY + 130}L{HX + 9} {H + 10}" stroke="{BONE}" stroke-width="5.4"/>', star("큰별_960", HX, HY, K, cls="big"))
    a.css.append(BREATH)
    w, h = (258, 320) if phone else (266, 330)
    altar_five(a, HX - w * .49, HY - h * .54, w, h, 70, G)
    big, y1, y2, cap = (50, 46, 106, 35) if phone else (62, 52, 134, 31)
    for i, ((x, y, w, h, turn, bloom), (k, v)) in enumerate(zip(notes, facts())):
        dark = i == 3
        c, m = (BONE, BONE) if dark else (INK, "#3c342d")
        z = min(big, big * (w - 44) / width(v, big, "kirang"))
        words = text(k, x + 24, y + y1, cap, m, bold=.7) + text(v, x + 24, y + y2, z, c, "kirang", tall=1.36, jitter=int(x))
        a.note(x, y, w, h, 31 + i * 7, turn, words, "#2f2a26" if dark else None, bloom)
    tx, ty, tz = (28, 640, 176) if phone else (40, 636, 184)
    tz = min(tz, tz * (270 if phone else 300) / width(NAME, tz, "kirang"))
    a.add(text(NAME, tx, ty, tz, t["text"], "kirang", tall=1.46, edge=(G, 24), jitter=5))
    z = 38 if phone else 37
    w = width("비공식 한국어 패치", z) + 46
    x, y = (W - w - 36, 566) if phone else (398, 566)
    a.add(f'<g transform="rotate({-2.6 if phone else 2.4} {n(x + w / 2)} {y + 32})"><path d="{pts(torn(x, y, w, 64, 5, 3, 18, 2.4))}" fill="{BONE}"/>{text("비공식 한국어 패치", x + w / 2, y + 45, z, INK, anchor="middle", bold=.9)}</g>')
    # 위에서 매달린 띠
    z, bw, gap = (32, 60, 66) if phone else (27, 52, 60)
    for i, (words, kind) in enumerate(HANG):
        fill, c = {"red": (RED, ONRED), "char": ("#3d3631", BONE), "gold": (GOLD, INK), "bone": (BONE, INK)}[kind]
        long = (150, 128, 172, 214)[i] if not phone else (156, 136, 186, 234)[i]
        cx = W - (46 if phone else 60) - gap * (3 - i)
        body = vertical(words, cx, long - 17, z, c, 1.08) if words != "DLC" else vertical(words, cx, long - 17, z, c, 1.0)
        a.add(f'<g class="hang" style="transform-origin:{cx}px 0;animation-delay:-{i * 1.9:.1f}s"><g transform="rotate({(-1.1, .8, -.7, 1)[i]} {cx} 0)"><path d="{pts(torn(cx - bw / 2, -8, bw, long + 8, 300 + i, 2.6, 15, 1.7))}" fill="{fill}"/>{body}</g></g>')
    a.css.append(".hang{animation:hg 7s ease-in-out infinite alternate}@keyframes hg{from{transform:rotate(-.7deg)}to{transform:rotate(.7deg)}}")
    a.add("</g>")
    return a.done()


def button(words, fill, ink_, w, seed, mark):
    a = Art(w, 72, words)
    a.add(f'<g transform="rotate({-.8 if seed % 2 else .8} {w / 2} 36)"><path d="{pts(torn(5, 6, w - 10, 60, seed, 2.6, 17, 2.4))}" fill="{fill}"{RIM if fill == BONE else ""}/>')
    tw = width(words, 27)
    x = (w - tw - 34) / 2
    if mark == "star":
        a.add(star("작은별_24", x + 9, 36, 1.5, ink_, 8))
    else:
        a.add(f'<path d="M{n(x)} 21h18v31h-18zM{n(x + 6.500)} 47.500h5" fill="none" stroke="{ink_}" stroke-width="2.6"/>')
    a.add(text(words, x + 34, 45.5, 27, ink_, bold=.9) + "</g>")
    return a.done()


TABS = (("01", "개요", 108, "red"), ("02", "설치", 130, "char"), ("03", "모드", 112, "bone"), ("04", "갱신 원복", 176, "gold"), ("05", "수칙", 122, "char"), ("06", "이용 안내", 178, "bone"))


def tab(i, tone):
    """실에 매달린 띠 하나. 여섯을 틈 없이 붙이면 실이 이어져요."""
    num, words, long, kind = TABS[i]
    a = Art(54, 196, f"{num} {'수칙 · Q&A' if i == 4 else words.replace('갱신 원복', '갱신 · 원복')}", tone)
    fill, c = {"red": (RED, ONRED), "char": (a.t["char"], BONE), "gold": (GOLD, INK), "bone": (BONE, INK)}[kind]
    sag = [6, 8.5, 10, 10, 8.5, 6]
    y0, y1, ym = (4, 6.8, 8.2, 8.6, 8.2, 6.8, 4)[i], (4, 6.8, 8.2, 8.6, 8.2, 6.8, 4)[i + 1], sag[i]
    a.add(f'<path d="M0 {y0}L54 {y1}" stroke="{a.t["t1"]}" stroke-width="1.8"/>')
    turn = (-1.2, .7, -.8, 1.2, -.5, .9)[i]
    a.add(f'<g class="hang" style="transform-origin:27px 5px;animation-delay:-{i * 1.9:.1f}s"><g transform="rotate({turn} 27 5)"><path d="{pts(torn(6, 1, 42, long, 300 + i, 2.6, 15, 1.6))}" fill="{fill}"{RIM if kind == "bone" and tone == "light" else ""}/>{text(num, 27, 33, 20, c, "kirang", "middle", tall=1.25)}{vertical(words, 27, long - 14, 23, c, 1.08)}</g></g>')
    a.css.append(".hang{animation:hg 7s ease-in-out infinite alternate}@keyframes hg{from{transform:rotate(-.7deg)}to{transform:rotate(.7deg)}}")
    return a.done()


def chapter(num, title, motif, tone, label=None):
    a = Art(880, 176, label or (f"{num} {title}" if num else title), tone)
    t = a.t
    x = 8
    if num:
        a.add(text(num, x, 152, 98, t["num"], "kirang", tall=1.6, jitter=int(num)))
        x += width(num, 98, "kirang") + 24
    a.add(text(title, x, 152, 90, t["text"], "kirang", tall=1.42, jitter=7 + len(title)))
    end = x + width(title, 90, "kirang") + 26
    motif(a, end)
    a.add(f'<path d="M0 171L{n(end)} 169.5L880 172.500" stroke="{t["t1"]}" stroke-width="1.6" fill="none"/>'.replace("172.500", "172.5"))
    return a.done()


def m_slats(a, x):
    a.add(dust([(x + 60, 40, 40, 16, 10), (840, 26, 20, 14, 8)], 3, a.t["dust"]))
    a.slats(max(x + 20, 470), 22, 872 - max(x + 20, 470), 132, 9, 5, moon=(752, 84, 38))


def m_wood(a, x):
    a.add(dust([(x + 70, 50, 40, 20, 12), (850, 130, 14, 20, 7)], 8, a.t["dust"]))
    i = a.id()
    X, Y, W, H = 520, 16, 246, 146
    holes = "".join(f'<path d="{pts(torn(X + W * l - 5, Y + H * t - 5, W * (r - l) + 10, H * (b - t) + 10, 9, 1, 24))}" fill="#000"/>' for l, r, t, b in CUT5)
    a.defs.append(f'<mask id="{i}" maskUnits="userSpaceOnUse" x="0" y="0" width="880" height="176"><rect width="880" height="176" fill="#fff"/>{holes}</mask>')
    a.add(f'<g mask="url(#{i})">{star("가시별_360", 792, 88, .55)}</g>')
    five(a, X, Y, W, H, woods(3), 90, move=False)


def m_strips(a, x):
    a.add(dust([(x + 60, 60, 46, 26, 14), (846, 140, 16, 14, 8)], 6, a.t["dust"]))
    cols = (RED, a.t["char"], BONE, GOLD, a.t["char"], BONE, RED, GOLD)
    for i, h in enumerate((92, 138, 112, 150, 84, 128, 104, 142)):
        w = (34, 30, 36, 28, 34, 30, 32, 34)[i]
        X = 556 + i * 40
        a.add(f'<g class="hang" style="transform-origin:{X + w / 2}px 0;animation-delay:-{i * 1.3:.1f}s"><g transform="rotate({(-1.4, .7, -.8, 1.3, 0, -.8, .7, -1.1)[i]} {X + w / 2} 0)"><path d="{pts(torn(X, -8, w, h + 8, 500 + i, 2.4, 14, 1.5))}" fill="{cols[i]}"{RIM if cols[i] == BONE and a.t["edge"] == "#ffffff" else ""}/>{star("작은별_24", X + w / 2, h - 20, 1.05, ONRED if i == 0 else RED, 10) if i in (0, 5) else ""}</g></g>')
    a.css.append(".hang{animation:hg 7s ease-in-out infinite alternate}@keyframes hg{from{transform:rotate(-.8deg)}to{transform:rotate(.8deg)}}")


def m_phases(a, x):
    """기울었다 다시 차는 달 다섯 — 갱신과 원복."""
    a.add(dust([(x + 40, 40, 30, 16, 8), (850, 40, 14, 20, 7)], 12, a.t["dust"]))
    r = random.Random(4)
    X0 = max(x + 16, 500)
    step = (876 - X0) / 5
    for i, ph in enumerate((1, .5, 0, -.5, -1)):
        cx, cy = X0 + step * (i + .5), 86 + (6, -5, 3, -6, 5)[i]
        for j, (dx, w) in enumerate(((-step * .46, step * .4), (-step * .02, step * .42))):
            p = torn(cx + dx, 22 + r.uniform(0, 16), w, 118 + r.uniform(-14, 6), 700 + i * 2 + j, 1.4, 19)
            R = step * .3
            k = "" if ph == 0 else f'<ellipse cx="{n(cx + math.copysign(R * (.6 if abs(ph) == 1 else 1.15), ph))}" cy="{n(cy + j * 5)}" rx="{n(R)}" ry="{n(R)}" fill="{a.t["slab"]}"/>'
            lit = f'<circle cx="{n(cx)}" cy="{n(cy + j * 5)}" r="{n(R)}" fill="{RED if ph == 0 else a.t["moon"]}"/>'
            a.add(f'<g class="sl" style="animation-delay:-{(i * 2 + j) * 1.1:.1f}s"><path d="{pts(p)}" fill="{a.t["slab"]}"/><g clip-path="url(#{a.clip(p)})">{lit}{k}</g></g>')
    a.css.append(SLAT)


def m_notes(a, x):
    sp = [(560, 26, 84, 74, -4, ("br", 27, 1)), (642, 62, 88, 80, 3, ("bl", 26, 1)), (728, 18, 86, 78, -2, ("tr", 30, 1)), (796, 78, 76, 72, 4, None)]
    r = random.Random(3)
    a.threads([(r.uniform(500, 880), -6, sp[k % 4][0] + r.uniform(16, 60), sp[k % 4][1] + 26, k % 2) for k in range(16)])
    a.add(dust([(x + 60, 50, 36, 20, 10), (600, 140, 30, 10, 8)], 9, a.t["dust"]))
    for i, (px, py, w, h, turn, bl) in enumerate(sp):
        a.note(px, py, w, h, 800 + i, turn, star("작은별_24", px + w / 2, py + h / 2, 1.3, RED, 14) if i == 3 else text("?", px + w * .47, py + h * .72, 40, INK, "kirang", "middle", tall=1.25, jitter=i + 2), "#1f1a17" if i == 3 else (BONE if a.t["edge"] == "#ffffff" else None), bl)


def incense(a, x, y, line, wide, k=.62, strands=20):
    a.smoke(line, wide, strands, 1, .85)
    a.add(f'<path d="M{x} {y}L{x + 3} 190" stroke="{a.t["text"]}" stroke-width="2.6"/><g transform="translate({x} {y}) scale({k})"><g class="tw"><path transform="translate(-119 -697)" d="{SHAPE["향_420x900"]["별"]}" fill="{RED}"/></g></g>')
    a.css.append(".tw{animation:tw 9s ease-in-out infinite alternate}@keyframes tw{from{transform:rotate(-2deg) scale(.96)}to{transform:rotate(2deg) scale(1.03)}}")


def m_smoke(a, x):
    a.add(dust([(x + 110, 44, 60, 20, 16), (800, 130, 30, 16, 12)], 15, a.t["dust"]))
    x0 = max(x + 60, 420)
    incense(a, x0, 116, [(x0, 112), (x0 + 40, 74), (x0 + 120, 62), (x0 + 210, 98), (x0 + 300, 92), (x0 + 370, 44), (900, 20)], (1, 10, 26, 34, 18, 26, 44))


def m_altar(a, x):
    a.add(dust([(x + 40, 50, 30, 18, 9), (850, 60, 14, 26, 8)], 27, a.t["dust"]))
    altar_five(a, 600, 12, 216, 156, 170, dy=-70)


def m_star(a, x):
    a.add(dust([(x + 60, 50, 40, 18, 10), (560, 130, 30, 14, 8)], 21, a.t["dust"]))
    c = (786, 86)
    a.threads([(c[0], c[1], X, Y, k % 2) for k, (X, Y) in enumerate(((560, -4), (610, -4), (660, -4), (720, -4), (830, -4), (884, 20), (884, 90), (884, 150), (520, 30), (500, 170)))])
    a.add(star("가시별_360", c[0], c[1], .55))
    a.note(616, 88, 118, 52, 77, -4, text("깡통", 675, 124, 30, INK, anchor="middle", bold=.8), BONE, ("bl", 26, 1))


CHAPTERS = (("01", "개요", m_slats), ("02", "설치", m_wood), ("03", "모드", m_strips), ("04", "갱신 · 원복", m_phases), ("05", "수칙 · Q&A", m_notes), ("06", "이용 안내", m_star), ("", "바뀐 점", m_smoke), ("", "원작 · 글꼴 표시", m_altar))
FILES = ("01", "02", "03", "04", "05", "06", "news", "credit")
THANKS = ("디자인 허락해 준 두칠 테마 깡에게", "정말 고마워!!! 깡싸에 두칠붐 와라!")


def thanks(tone):
    a = Art(880, 300, " ".join(THANKS), tone)
    a.add(dust([(40, 40, 26, 22, 12), (640, 266, 40, 16, 12), (850, 40, 18, 26, 8)], 33, a.t["dust"]))
    X, Y, W, H = 646, 44, 208, 214
    a.threads([(x, -4, 120 + k * 42, 110, k % 2) for k, x in enumerate((60, 190, 160, 330, 300, 420, 520, 470, 640, 610, 700))])
    a.add(star("가시별_360", X + W / 2, Y + H / 2 - 6, .86))
    five(a, X, Y, W, H, woods(3), 90, None)
    words = text(THANKS[0], 60, 146, 43, INK, "kirang", tall=1.36, jitter=3) + text(THANKS[1], 60, 226, 43, "#a32a19", "kirang", tall=1.36, jitter=8)
    a.note(26, 58, 610, 206, 41, -1.2, words, BONE, ("br", 62, 1))
    a.add(f'<g transform="rotate(-3 130 48)"><path d="{pts(torn(42, 24, 178, 52, 6, 2.6, 16, 2))}" fill="{RED}"/>{text("고마운 깡", 131, 60, 28, ONRED, anchor="middle", bold=.8)}</g>')
    return a.done()


def foot(tone):
    a = Art(880, 220, "향에서 피어오르는 연기", tone)
    a.add(dust([(300, 60, 60, 24, 16), (640, 150, 80, 26, 20), (840, 60, 20, 30, 8)], 51, a.t["dust"]))
    incense(a, 110, 142, [(110, 138), (126, 96), (190, 74), (290, 96), (400, 140), (510, 132), (610, 84), (720, 60), (820, 78), (900, 40)], (1, 9, 26, 38, 30, 14, 26, 38, 30, 40), .72, 22)
    return a.done()


def phone_head(tone):
    a = Art(880, 330, f"{NAME}을 폰으로 하기" if (ord(NAME[-1]) - 0xAC00) % 28 else f"{NAME}를 폰으로 하기", tone)
    t, G = a.t, a.t["ground"]
    frame = torn(3, 3, 874, 324, 19, 3, 21, 3)
    a.add(f'<path d="{pts(frame)}" fill="{G}"/><g clip-path="url(#{a.clip(frame)})">')
    a.add(dust([(60, 60, 30, 26, 12), (470, 60, 60, 20, 14), (840, 290, 26, 20, 10), (440, 290, 50, 16, 10)], 61, t["dust"]))
    a.threads([(X, -6, Y, 120, k % 2) for k, (X, Y) in enumerate(((420, 640), (500, 600), (560, 720), (610, 560), (680, 700), (740, 610), (800, 760), (850, 700), (900, 790), (470, 760)))])
    a.add(star("가시별_360", 716, 150, 1.12))
    # 눕힌 폰 안에 다섯 조각
    a.add(f'<g transform="rotate(-4 690 176)"><path d="{pts(torn(520, 84, 336, 184, 15, 1.6, 26, 1.4))}" fill="{"#2a2522" if tone == "light" else "#3d3631"}"/><path d="{pts(torn(544, 98, 288, 156, 16, 1, 30, 1))}" fill="#070505"/>')
    five(a, 560, 108, 256, 134, woods(12), 130, "#070505", move=False)
    a.add("</g>")
    label = a.label.removesuffix(" 폰으로 하기")
    a.add(text(label, 44, 164, min(96, 96 * 440 / width(label, 96, "kirang")), t["text"], "kirang", tall=1.4, jitter=3, edge=(G, 14)), text("폰으로 하기", 44, 286, 78, "#a32a19" if tone == "light" else "#e0533c", "kirang", tall=1.4, jitter=11, edge=(G, 14)), "</g>")
    return a.done()


def small(words, seed, tone):
    """글 사이에 붙이는 작은 딱지."""
    w = round(width(words, 30) + 74)
    a = Art(w, 62, words, tone)
    a.add(f'<g transform="rotate(-1.6 {w / 2} 31)"><path d="{pts(torn(6, 7, w - 12, 48, seed, 2.4, 16, 2))}" fill="{BONE if tone == "dark" else INK}"/>{star("작은별_24", 28, 31, 1.15, RED if tone == "dark" else "#e0533c", 8)}{text(words, 50, 41.5, 28, INK if tone == "dark" else BONE, bold=.8)}</g>')
    return a.done().replace(f'width="{w}" height="62"', f'width="{w * .8:.0f}" height="50"', 1)


def slip(i):
    """펼치는 줄 앞에 붙는 쪽지. 0 은 별이에요. 첫 글줄 높이에 맞게 위로 붙여 그리고, 그림 높이 44 가 그대로 누르는 높이가 돼요."""
    a = Art(34, 44, str(i) if i else "펼치기")
    fill, line = (BONE, "#93887b") if i else (RED, RED)
    a.add(f'<g transform="rotate({(-4, 3, -2, 4, -3)[i % 5]} 17 13)"><path d="{pts(torn(2, 1, 30, 25, 400 + i, 1.3, 9, 1.2))}" fill="{fill}" stroke="{line}" stroke-width="1.2"/>'
          + (text(str(i), 16.5, 20.2, 17, INK, "kirang", "middle", tall=1.3) if i else star("작은별_24", 17, 13, 1, ONRED, 8)) + "</g>")
    return a.done()


SMALL = {"names": "인물 이름 표기", "change": "바뀐 점", "check": "확인한 것과 못 한 것"}


# ===== 폰 안내 그림 — 원고(docs/play-on-phone/*.svg)의 자리와 글은 그대로 두고 꼴만 바꿔요 =====
def restyle(raw: str, seed: int = 1) -> str:
    """원고 한 장을 찢긴 종이 · 주홍 딱지 · 먹으로 다시 그려요. 글자는 길로 바꿔요."""
    from xml.etree import ElementTree

    root = ElementTree.fromstring(raw)
    W, H = (int(v) for v in root.get("viewBox").split()[2:])
    tag = lambda e: e.tag.rsplit("}", 1)[-1]
    f = lambda e, k, d=0.0: float(e.get(k, d))
    label = next((e.text for e in root if tag(e) == "title"), "")
    a = Art(W, H, label, "dark")
    a.add(f'<rect width="{W}" height="{H}" fill="{INK}"/>', dust([(40, 30, 40, 22, 12), (W - 40, H - 30, 40, 22, 12), (W - 30, 40, 24, 30, 8), (30, H - 60, 16, 40, 8)], seed + 90, "#a79c8e", .6))
    paper, soft, frame = BONE, "#cdc1b0", "#3d3631"
    FILL = {"#F6F2F5": INK, "#FFFFFF": paper, "#35303A": frame, "#F1EBEF": soft, "#E9E1E7": soft, "#E6DEE4": "#b9ad9d", "#CDBFC9": "#9a8d7e", "#F6E3EC": "#efd3c4", "#A83F6F": RED, "#2B2230": INK, "#CFC3CC": "#9a8d7e", "#665A66": "#4a4038"}
    seen: list = []  # 지금까지 칠한 네모 (x, y, w, h, 색). 글자색은 그 밑의 색을 보고 골라요
    kids, i, k = [e for e in root if tag(e) != "title"], 0, 0

    def under(x, y):
        return next((c for X, Y, w, h, c in reversed(seen) if X <= x <= X + w and Y <= y <= Y + h), INK)

    def words(e):
        x, y, z = f(e, "x"), f(e, "y"), f(e, "font-size")
        want, strong = e.get("fill").upper(), float(e.get("font-weight", 400)) >= 600
        at = {"middle": "middle", "end": "end"}.get(e.get("text-anchor"), "start")
        ground = under(x + (4 if at == "start" else 0), y - z * .35)
        if ground == RED:
            c = ONRED
        elif ground in (INK, frame):
            c = {"#A83F6F": "#ff8178", "#665A66": "#c4b9aa"}.get(want, BONE)
        else:
            c = {"#A83F6F": "#8f2116", "#665A66": "#4a4038"}.get(want, INK)
        return a.write(e.text, x, y, z, c, at, 1.1 if strong else .35, -.4)

    while i < len(kids):
        e = kids[i]
        k += 1
        t = tag(e)
        if t == "rect":
            x, y, w, h, c = f(e, "x"), f(e, "y"), f(e, "width"), f(e, "height"), FILL.get(e.get("fill", "").upper(), e.get("fill"))
            if w == W and h == H:
                i += 1
                continue
            if c == paper and e.get("stroke", "").upper() == "#A83F6F":
                a.add(f'<path d="{pts(torn(x - 3, y - 3, w + 6, h + 6, seed * 60 + k + 7, 1.6, 15, 1.4))}" fill="{RED}"/>')
            elif c == paper and under(x + w / 2, y + h / 2) == paper:
                a.add(f'<path d="{pts(torn(x - 2, y - 2, w + 4, h + 4, seed * 60 + k + 7, 1.4, 15, 1.2))}" fill="#9a8d7e"/>')
            if h == 42 and w == 76:  # 켜고 끄는 단추
                a.add(f'<path d="{pts(torn(x, y, w, h, seed * 60 + k, 1.8, 12, 1.6))}" fill="{RED}"/>')
            else:
                p = torn(x, y, w, h, seed * 60 + k, min(2.4, h * .06), 17, min(2, h * .05))
                a.add(f'<path d="{pts(p)}" fill="{c}"/>')
                if c == paper and w > 600 and h > 90:  # 줄마다 구석에 번진 먹
                    left = k % 2
                    a.add(f'<g clip-path="url(#{a.clip(p)})">{ink(x + (0 if left else w), y + h, 34, "bl" if left else "br", seed * 9 + k)}</g>')
            seen.append((x, y, w, h, c))
        elif t == "circle" and f(e, "r") == 26 and i + 1 < len(kids) and tag(kids[i + 1]) == "text":
            x, y = f(e, "cx"), f(e, "cy")  # 차례 숫자: 삐뚤게 붙은 주홍 딱지에 손글씨
            a.add(f'<g transform="rotate({(-6, 5, -4, 7)[k % 4]} {x} {y})"><path d="{pts(torn(x - 25, y - 26, 50, 52, seed * 70 + k, 2.4, 12, 2.2))}" fill="{RED}" stroke="{INK}" stroke-width="2"/>{text(kids[i + 1].text, x, y + 17, 34, ONRED, "kirang", "middle", tall=1.35)}</g>')
            i += 1
        elif t == "text":
            a.add(words(e))
        elif t == "circle" and f(e, "r") == 16:
            a.add(star("작은별_24", f(e, "cx"), f(e, "cy"), 1.7, ONRED, 10))
        elif t == "circle" and f(e, "r") == 20:  # 고르는 자리: 뼈색 딱지, 고른 것에는 별
            x, y, on = f(e, "cx"), f(e, "cy"), e.get("stroke").upper() == "#A83F6F"
            a.add(f'<path d="{pts(torn(x - 20, y - 20, 40, 40, seed * 80 + k, 2, 11, 2))}" fill="{INK if on else "#b9ad9d"}"/>' + (star("작은별_24", x, y, 1.6, "#e0533c", 10) if on else ""))
            i += 1 if on and i + 1 < len(kids) and tag(kids[i + 1]) == "circle" else 0
        else:
            ground = under(f(e, "cx", 360), f(e, "cy", 300)) if t == "circle" else None
            out = ElementTree.tostring(e, encoding="unicode").replace("ns0:", "").replace(' xmlns:ns0="http://www.w3.org/2000/svg"', "")
            on_dark = t == "path" and e.get("stroke", "").upper() == "#2B2230" and not e.get("fill")
            out = re.sub(r"#[0-9A-Fa-f]{6}", lambda m: BONE if on_dark else FILL.get(m[0].upper(), m[0]), out)
            a.add(out)
        i += 1
    return a.done()


def every() -> dict[str, str]:
    out = {}
    for t in TONE:
        for i in range(6):
            out[f"docs/readme/tab-{TABS[i][0]}-{t}.svg"] = tab(i, t)
        for f, (num, title, motif) in zip(FILES, CHAPTERS):
            out[f"docs/readme/chapter-{f}-{t}.svg"] = chapter(num, title, motif, t)
        for f, i in (("thanks", thanks), ("foot", foot)):
            out[f"docs/readme/{f}-{t}.svg"] = i(t)
        for k, (f, words) in enumerate(SMALL.items()):
            out[f"docs/readme/tag-{f}-{t}.svg"] = small(words, 900 + k, t)
    for i in range(11):
        out[f"docs/readme/slip-{i or 'star'}.svg"] = slip(i)
    out["docs/head.svg"], out["docs/readme/head-phone.svg"], out["docs/readme/phone.svg"] = head(), head(True), phone_head("dark")  # 원작처럼 어두운 종이 한 장. 바탕이 제 것이라 밝은 화면에서도 그대로 써요
    out["docs/readme/button-download.svg"] = button("최신 패치 받기", RED, ONRED, 320, 3, "star")
    out["docs/readme/button-zip.svg"] = button("패치 파일 받기", RED, ONRED, 320, 5, "star")
    out["docs/readme/button-phone.svg"] = button("폰으로 하기", BONE, INK, 320, 4, "phone")
    if big := [f"{k} {len(v.encode('utf-8')) // 1024}KB" for k, v in out.items() if len(v.encode("utf-8")) > LIMIT]:
        raise ValueError(f"그림이 300KB 를 넘었어요: {', '.join(big)}")
    return out


SKIN = ("menu", "talk", "choice", "save", "config", "mods")


def shots(folder: Path) -> dict[str, bytes]:
    """스킨 화면 여섯 장(skin-<이름>.png · 16:9)의 가장자리를 찢긴 종이처럼 잘라 {skin-<이름>.webp: 내용} 으로 돌려줘요."""
    from PIL import Image, ImageDraw

    made = {}
    for i, name in enumerate(SKIN):
        fp = folder / f"skin-{name}.png"
        if not fp.is_file():
            raise ValueError(f"{fp.name} 이 없어요. 여섯 장: {', '.join(f'skin-{v}.png' for v in SKIN)}")
        w, h, k = 1280, 720, 3
        im = Image.open(fp).convert("RGB").resize((w, h), Image.LANCZOS)
        mask = Image.new("L", (w * k, h * k))
        ImageDraw.Draw(mask).polygon([(x * k, y * k) for x, y in torn(5, 5, w - 10, h - 10, 600 + i, 4, 26, 4)], fill=255)
        im.putalpha(mask.resize((w, h), Image.LANCZOS))
        im.save(box := io.BytesIO(), "WEBP", quality=84, method=6)
        made[f"skin-{name}.webp"] = box.getvalue()
    return made


def page_problems() -> list[str]:
    """글에 적힌 그림이 빠졌거나, 머리 그림의 숫자가 설명(alt)과 다른 곳."""
    out = []
    for page in ("README.md", "docs/play-on-phone.md"):
        words = (ROOT / page).read_text(encoding="utf-8")
        for src in sorted({*re.findall(r'(?:src|srcset)="([^":]+)"', words), *re.findall(r"!\[[^]]*\]\(([^):]+)\)", words)}):
            if not ((ROOT / page).parent / src).is_file():
                out.append(f"{page}: 그림 {src} 이 없어요")
        if page == "README.md":
            alt = re.search(r'src="docs/head\.svg" alt="([^"]*)"', words)
            out += [f"README.md: 머리 그림 설명에 「{k} {v}」가 없어요" for k, v in facts() if not alt or f"{k} {v}" not in alt[1]]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="README 그림 그리기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 견주기만 해요")
    ap.add_argument("--shots", type=Path, help="스킨 화면 여섯 장(skin-menu.png 등)이 든 폴더. README 의 화면 그림을 바꿔 끼워요")
    ap.add_argument("--ink", action="store_true", help="먹 번짐 그림도 새로 구워요")
    args = ap.parse_args()
    check, bad = args.check, []
    if check and (args.shots or args.ink):
        ap.error("--check 는 --shots · --ink 와 함께 못 써요")
    sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
    if args.ink:
        bake_ink()
    pages = shots(args.shots) if args.shots else {}
    drawn = every()  # 그림이 모두 만들어진 뒤에만 파일을 바꿔요
    (ROOT / "docs/readme").mkdir(parents=True, exist_ok=True)
    for name, raw in pages.items():
        (ROOT / "docs/readme" / name).write_bytes(raw)
    if pages:
        print("바꿔 끼운 화면:", " · ".join(pages))
    for rel, svg in drawn.items():
        raw = svg.encode("utf-8")
        fp = ROOT / rel
        if check:
            if not fp.is_file() or fp.read_bytes().replace(b"\r\n", b"\n") != raw:
                bad.append(f"{rel}: 대본과 달라요")
        else:
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_bytes(raw)
    bad += page_problems()
    print("\n".join(bad) or "README 그림이 모두 대본과 같아요.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
