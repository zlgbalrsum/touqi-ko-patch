"""《두칠(頭七)》 이미지 속 한글을 명세대로 다시 그리는 도구.

원작 이미지에서 중국어 글자만 지우고, `translations/image-text.json` 의 문구를
원작 글자의 자리·색·굵기에 맞춰 그려요. 원작 이미지는 저장소에 없으니
`--orig` 폴더(백업 팩에서 풀어 낸 원본)를 따로 줘야 해요.

- pixel : Fusion Pixel 12px 을 정수배(2배)로 그려 획이 고른 도트 글씨
- serif : Hahmlet Black 을 좁혀 원작의 굵은 목판 송체에 맞춘 글씨

이름 표기가 두 벌이라 `images/all`(중국어 발음)과, 글자가 달라지는 장만 담은
`images/hanja`(한자 독음) 를 함께 만들어요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import functools
import json
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from build_hanja_delta import RAW_RULES, _apply_no_zh_flags, _sorted_rules, convert_text
from pack import default_work_dir

PIXEL_FONT = "fonts/source/fusion-pixel-12px-monospaced-ko.ttf"
SERIF_FONT = "fonts/source/hahmlet.ttf"
SS = 4  # serif 초과표본 배율
_RULES = _sorted_rules(_apply_no_zh_flags(RAW_RULES))


def to_hanja(text: str, zh_hint: str) -> str:
    return convert_text(zh_hint or "-", text, _RULES)[0] if text else text


# ---------------------------------------------------------------- 도트 글씨
class Pixel:
    def __init__(self, path: Path, scale: int = 2, space: int = 5):
        self.f = ImageFont.truetype(str(path), 12)
        self.k, self.space = scale, space

    @functools.lru_cache(maxsize=None)
    def glyph(self, ch: str) -> tuple[np.ndarray, int]:
        adv = self.space if ch == " " else round(self.f.getlength(ch))
        im = Image.new("1", (max(adv, 1), 14))
        d = ImageDraw.Draw(im)
        d.fontmode = "1"
        d.text((0, 0), ch, font=self.f, fill=1)
        return np.kron(np.asarray(im).astype(np.uint8), np.ones((self.k, self.k), np.uint8)), adv * self.k

    def width(self, s: str) -> int:
        return sum(self.glyph(c)[1] for c in s)

    def mask(self, s: str, bold: bool = False) -> np.ndarray:
        out = np.zeros((14 * self.k, self.width(s) + 2), np.uint8)
        x = 0
        for c in s:
            g, adv = self.glyph(c)
            out[:, x : x + g.shape[1]] |= g
            x += adv
        if bold:
            out[:, 1:] |= out[:, :-1]
        return out * 255


# ---------------------------------------------------------------- 굵은 바탕체
@functools.lru_cache(maxsize=None)
def _serif(path: str, px: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, px)
    f.set_variation_by_axes([weight])
    return f


def serif_mask(path: Path, s: str, size: float, sx: float, weight: int, gap: float = 0.0) -> np.ndarray:
    """글자 하나하나를 좁혀 이어 붙인 8비트 마스크. 세로 기준은 글꼴 줄 상자예요."""
    f = _serif(str(path), round(size * SS), weight)
    asc, desc = f.getmetrics()
    adv = [f.getlength(c) * sx * (0.72 if c == " " else 1) + gap * SS for c in s]
    big = Image.new("L", (int(f.getlength(s) + size * SS * 2), asc + desc))
    canvas = np.zeros((asc + desc, int(sum(adv)) + round(size * SS)), np.uint8)
    x = 0.0
    for c, a in zip(s, adv):
        if c != " ":
            cell = Image.new("L", (int(f.getlength(c)) + 2 * SS, asc + desc))
            ImageDraw.Draw(cell).text((SS, 0), c, font=f, fill=255)
            cell = cell.resize((max(1, round(cell.width * sx)), cell.height), Image.LANCZOS)
            g = np.asarray(cell)
            x0 = max(0, round(x))
            w = min(g.shape[1], canvas.shape[1] - x0)
            canvas[:, x0 : x0 + w] = np.maximum(canvas[:, x0 : x0 + w], g[:, :w])
        x += a
    del big
    h, w = canvas.shape
    im = Image.fromarray(canvas).resize((max(1, w // SS), max(1, h // SS)), Image.LANCZOS)
    return np.asarray(im)


def ink_box(m: np.ndarray, th: int = 48) -> tuple[int, int, int, int]:
    ys, xs = np.where(m >= th)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def crop_ink(m: np.ndarray) -> np.ndarray:
    x0, y0, x1, y1 = ink_box(m, 8)
    return m[y0:y1, x0:x1]


# ---------------------------------------------------------------- 줄바꿈
def wrap(paras: list[str], width: float, measure) -> list[str]:
    """낱말 단위로 채우되, 마지막 줄이 한두 글자만 남으면 앞줄을 당겨 고르게 나눠요."""
    out: list[str] = []
    for p in paras:
        words = p.split(" ")

        def fill(w: float) -> list[str]:
            lines, cur = [], ""
            for x in words:
                t = f"{cur} {x}" if cur else x
                if cur and measure(t) > w:
                    lines.append(cur)
                    cur = x
                else:
                    cur = t
            return lines + [cur]

        base = fill(width)
        if len(base) > 1 and measure(base[-1]) < width * 0.3:
            w = width
            while w > width * 0.6:
                w -= width * 0.02
                t = fill(w)
                if len(t) != len(base):
                    break
                base = t
                if measure(t[-1]) >= width * 0.3:
                    break
        out += base
    return out


# ---------------------------------------------------------------- 배경 복원
def lum(a: np.ndarray) -> np.ndarray:
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def paint(dst: np.ndarray, mask: np.ndarray, x: int, y: int, color, alpha: float = 1.0) -> None:
    """RGBA(float) 위에 색 글자를 곧은 알파로 얹어요."""
    H, W = dst.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + mask.shape[1]), min(H, y + mask.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    m = mask[y0 - y : y1 - y, x0 - x : x1 - x].astype(np.float32) / 255 * alpha
    d = dst[y0:y1, x0:x1]
    a0 = d[..., 3] / 255
    a1 = m + a0 * (1 - m)
    c = np.asarray(color[:3], np.float32)
    rgb = (c * m[..., None] + d[..., :3] * (a0 * (1 - m))[..., None]) / np.maximum(a1, 1e-6)[..., None]
    d[..., :3] = np.where((m > 0)[..., None], rgb, d[..., :3])
    d[..., 3] = a1 * 255


def split_text(orig: np.ndarray, prev: np.ndarray, box, th: int = 14):
    """원작(orig)과 예전 한글본(prev)이 다른 곳 = 둘 중 하나의 글자.

    글자 쪽이 아닌 픽셀을 골라 배경을 되살리고, 두 글자가 겹쳐 배경을 알 수 없는
    곳만 주변으로 메워요. (배경, 원작 글자 마스크 0~1) 을 돌려줘요.
    """
    import cv2

    x, y, w, h = box
    o, k = orig[y : y + h, x : x + w].copy(), prev[y : y + h, x : x + w]
    diff = (np.abs(o - k).max(2) > th) & (np.maximum(o[..., 3], k[..., 3]) > 6)
    bg = o.copy()
    if not diff.any():
        return bg, np.zeros((h, w), np.float32), diff
    da = np.abs(o[..., 3] - k[..., 3])
    transparent = np.median(da[diff]) > 60
    if transparent:
        take_k = k[..., 3] < o[..., 3]
        bg[take_k] = k[take_k]
        text_px = diff & take_k
        hole = np.zeros_like(diff)
        near = cv2.dilate(diff.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        solid = (bg[..., 3] > 40) & near
        # 글자색과 같은 불투명 조각이 남으면 두 글자의 겹침이라 지워요
        if text_px.any():
            col = np.median(o[text_px & (o[..., 3] > 150)][:, :3], axis=0) if (text_px & (o[..., 3] > 150)).any() else None
            if col is not None:
                hole = solid & (np.abs(bg[..., :3] - col).max(2) < 60)
                bg[hole] = 0
        m = np.clip((o[..., 3] - bg[..., 3]) / 255, 0, 1)
        return bg, m.astype(np.float32), diff
    lo, lk = lum(o), lum(k)
    ring = (cv2.dilate(diff.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0) & ~diff
    base = np.median(lo[ring]) if ring.any() else np.median(lo)
    d_o = lo[diff]
    ext = d_o[np.argmax(np.abs(d_o - base))] if len(d_o) else base
    dark = np.percentile(d_o, 10) - base + (np.percentile(d_o, 90) - base) < 0
    pick_k = (lk > lo) if dark else (lk < lo)
    bg[diff & pick_k] = k[diff & pick_k]
    tl = np.percentile(d_o, 5 if dark else 95)
    lim = base + (tl - base) * 0.45
    lb = lum(bg)
    near = cv2.dilate(diff.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    hole = near & ((lb < lim) if dark else (lb > lim))
    if hole.any():
        hm = cv2.dilate(hole.astype(np.uint8), np.ones((3, 3), np.uint8))
        rgb = np.clip(bg[..., :3], 0, 255).astype(np.uint8)
        fill = cv2.inpaint(rgb, hm, 3, cv2.INPAINT_TELEA)
        bg[..., :3] = np.where(hm[..., None] > 0, fill, bg[..., :3])
    m = np.clip(np.abs(lo - lum(bg)) / max(abs(tl - base), 1), 0, 1)
    m[m < 0.12] = 0
    del ext
    return bg, m.astype(np.float32), diff


def fill_rows(o: np.ndarray, k: np.ndarray, th: int) -> tuple[np.ndarray, np.ndarray]:
    """글자 픽셀을 같은 줄의 양옆 배경으로 이어 채워요."""
    d = np.abs(o - k).max(2) > th
    d[:, 1:] |= d[:, :-1]
    d[:, :-1] |= d[:, 1:]
    bg = o.copy()
    xs = np.arange(o.shape[1])
    for r in range(o.shape[0]):
        if d[r].any() and not d[r].all():
            for c in range(4):
                bg[r, d[r], c] = np.interp(xs[d[r]], xs[~d[r]], o[r, ~d[r], c])
    diff = np.abs(o - bg).max(2)
    top = np.percentile(diff[d], 95) if d.any() else 1
    m = np.clip(diff / max(top, 1), 0, 1)
    m[m < 0.15] = 0
    return bg, m.astype(np.float32)


def erase_bubble(out: np.ndarray, orig: np.ndarray, seed: tuple[int, int], margin: int = 3, oval=None, trim: bool = False):
    """말풍선 테두리는 원작 그대로 두고 안쪽 글자만 지워요. (안쪽 상자, 글자색)"""
    import cv2

    a = (orig[..., 3] > 60).astype(np.uint8)
    solid = cv2.morphologyEx(np.pad(a, 12), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    cs, _ = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for c in cs:
        if cv2.contourArea(c) < 1500 or cv2.pointPolygonTest(c, (seed[0] + 12.0, seed[1] + 12.0), False) < 0:
            continue
        sil = np.zeros_like(solid)
        cv2.drawContours(sil, [c], -1, 1, -1)
        k = 2 * margin + 1
        if trim:  # 원작 글자가 말풍선 밖으로 삐져나온 조각을 다듬어요
            (cx, cy), axes, ang = cv2.fitEllipse(cv2.convexHull(c))
            body = np.zeros_like(sil)
            cv2.ellipse(body, ((cx, cy), (axes[0], axes[1]), ang), 1, -1)
            out[((sil > 0) & (cv2.dilate(body, np.ones((3, 3), np.uint8)) == 0))[12:-12, 12:-12]] = 0
            body &= sil
            sil = body
        inner = cv2.erode(sil, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))[12:-12, 12:-12] > 0
        if oval is not None:  # 둘이 붙은 말풍선: 준 상자에 꼭 맞는 타원 안만 지워요
            yy, xx = np.mgrid[0 : orig.shape[0], 0 : orig.shape[1]]
            ex, ey = (oval[0] + oval[2]) / 2, (oval[1] + oval[3]) / 2
            inner = ((xx - ex) / ((oval[2] - oval[0]) / 2)) ** 2 + ((yy - ey) / ((oval[3] - oval[1]) / 2)) ** 2 < 1
        o = orig[inner]
        op = o[:, 3] > 150
        L = lum(o)
        filled = op.mean() > 0.6
        if filled:
            base = np.median(o[op & (L <= np.percentile(L[op], 50))], axis=0)
            txt = op & (L > max(np.percentile(L[op], 80), lum(base) + 22))
        else:
            base = np.zeros(4)
            txt = op
        color = np.median(o[txt][:, :3], axis=0) if txt.any() else np.array([150, 0, 0])
        out[inner] = base
        ys, xs = np.where(inner)
        # 꼬리를 빼려고 가운데 절반 높이의 좌우 중앙값으로 몸통 폭을 재요
        y0, y1 = ys.min(), ys.max() + 1
        mid = [np.where(inner[r])[0] for r in range(int(y0 + (y1 - y0) * 0.35), int(y0 + (y1 - y0) * 0.65))]
        x0 = float(np.median([r.min() for r in mid]))
        x1 = float(np.median([r.max() for r in mid])) + 1
        return (x0, float(y0), x1, float(y1)), color
    raise SystemExit(f"말풍선을 못 찾았어요: {seed}")


def row_colors(o: np.ndarray, m: np.ndarray, gradient: bool) -> np.ndarray:
    """원작 글자색. gradient 면 줄마다(세로 그라데이션) 뽑아 매끈하게 이어요."""
    core = m >= max(0.75, np.percentile(m[m > 0], 70)) if (m > 0).any() else m > 0
    col = np.median(o[core][:, :3], axis=0) if core.any() else np.zeros(3)
    H = o.shape[0]
    if not gradient or not core.any():
        return np.repeat(col[None], H, 0)
    ys = [y for y in range(H) if core[y].sum() >= 2]
    cs = np.array([np.median(o[y][core[y]][:, :3], axis=0) for y in ys])
    out = np.stack([np.interp(np.arange(H), ys, cs[:, i]) for i in range(3)], 1)
    k = np.ones(9) / 9
    pad = np.pad(out, ((4, 4), (0, 0)), "edge")
    return np.stack([np.convolve(pad[:, i], k, "valid") for i in range(3)], 1)


def rough(m: np.ndarray, seed: int, amt: float) -> np.ndarray:
    """붓·도장 느낌: 가장자리를 잔물결로 흔들어요."""
    import cv2

    rng = np.random.default_rng(seed)
    pad = 3
    m = np.pad(m, pad).astype(np.float32)
    h, w = m.shape
    n = [cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 1.6) for _ in range(2)]
    n = [a / (a.std() + 1e-6) * amt for a in n]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return np.clip(cv2.remap(m, xx + n[0], yy + n[1], cv2.INTER_LINEAR), 0, 255).astype(np.uint8)


def render_serif(orig: np.ndarray, prev: np.ndarray, spec: dict, font: Path, px: Pixel, tr) -> np.ndarray:
    H, W = orig.shape[:2]
    blocks = spec["blocks"]
    # base=prev 면 명세에 없는 글자(붓글씨 제목 등)는 예전 한글본을 그대로 둬요
    out = (prev if spec.get("base") == "prev" else orig).copy()
    for b in blocks:  # 붙은 말풍선이 서로의 새 글자를 지우지 않게 먼저 다 비워요
        if "bubble" in b and "ink" in b:
            erase_bubble(out, orig, b["bubble"], b.get("margin", 3), b["ink"])
    for i, b in enumerate(blocks):
        box = b.get("box") or [0, 0, W, H]
        x, y, w, h = box
        if "bubble" in b:
            ink, col = erase_bubble(orig.copy() if "ink" in b else out, orig, b["bubble"], b.get("margin", 3), b.get("ink"), b.get("trim", False))
            ink = b.get("ink") or ink
            iw, ih = ink[2] - ink[0], ink[3] - ink[1]
            nc = b["text"].count("\n") + 1
            b = {**b, "v": 1, "ink": ink, "color": [float(v) for v in col], "maxh": b.get("maxh", ih * 0.8)}
            b.setdefault("cw", min(24, iw * (0.62 if nc == 1 else 0.36)))
            b["wght"] = b.get("wght", 900 if b["cw"] >= 18 else 750)
            m = np.ones((1, 1), np.float32)
            x, y, w, h = 0, 0, 1, 1
        elif b.get("wipe"):  # 글자뿐인 투명 이미지: 통째로 비우고 다시 써요
            src = orig[y : y + h, x : x + w]
            bg, m = np.zeros_like(src), src[..., 3] / 255
            if "ellipse" in b:  # 도장 테두리 안쪽만 비워요: [중심x, 중심y, 반지름x, 반지름y]
                ex, ey, rx, ry = b["ellipse"]
                yy, xx = np.mgrid[y : y + h, x : x + w]
                keep = ((xx - ex) / rx) ** 2 + ((yy - ey) / ry) ** 2 > 1
                bg[keep] = src[keep]
                m = np.where(keep, 0, m)
        elif b.get("fill_rows"):  # 가로로 고른 배경(세로 그라데이션): 줄마다 양옆에서 이어 채워요
            bg, m = fill_rows(orig[y : y + h, x : x + w], prev[y : y + h, x : x + w], b.get("th", 14))
        else:
            bg, m, _ = split_text(orig, prev, box, b.get("th", 14))
        if "bubble" not in b:
            out[y : y + h, x : x + w] = bg
        if "ink" in b:
            ix0, iy0, ix1, iy1 = b["ink"]
        else:
            t = m > 0.35
            ys, xs = np.where(t)
            if not len(ys):
                raise SystemExit(f"글자 자리를 못 찾았어요: {b}")
            ix0, iy0, ix1, iy1 = x + xs.min(), y + ys.min(), x + xs.max() + 1, y + ys.max() + 1
        ow, oh = ix1 - ix0, iy1 - iy0
        cx, cy = (ix0 + ix1) / 2 + b.get("dx", 0), (iy0 + iy1) / 2 + b.get("dy", 0)
        cols = row_colors(orig[y : y + h, x : x + w], m, b.get("grad", False))
        if "tint" in b:  # 원작 제목이 짧아 아래쪽 색을 모를 때: 이 이미지 줄마다의 색 [[y, r, g, b], ...]
            tint = np.array(b["tint"], float)
            cols = np.stack([np.interp(np.arange(y, y + h), tint[:, 0], tint[:, i]) for i in (1, 2, 3)], 1)
        if "color" in b:
            cols[:] = b["color"]
        text = tr(b["text"])
        if b.get("stamp"):  # 원작 글자 하나를 그대로 옮겨 써요: [x, y, 폭, 높이, 새 x, 새 y]
            sx_, sy_, sw, sh, nx, ny = b["stamp"]
            out[ny : ny + sh, nx : nx + sw] = orig[sy_ : sy_ + sh, sx_ : sx_ + sw]
        if b.get("font") == "pixel":
            bx, by = b.get("at") or [ix0, iy0]
            lines = text.split("\n")
            if b.get("wrap"):
                lines = wrap(lines, b["wrap"], px.width)
            if b.get("v"):  # 도트 세로쓰기: 원작 첫 글자 자리에서 한 글자씩 내려써요
                yy = float(iy0)
                for c in lines[0]:
                    g = px.mask(c, b.get("bold", False))
                    if c in "-()":
                        g = np.rot90(g, -1)
                    if c != " ":
                        paint(out, g, round(cx - 12 if c not in "-()" else cx - g.shape[1] / 2), round(yy), cols[0])
                    yy += b["pitch"] * (0.4 if c == " " else 0.6 if c in "-()" else 1)
                continue
            for li, s in enumerate(lines):
                lw = px.width(s)
                lx = bx - (lw // 2 if b.get("align") == "c" else lw if b.get("align") == "r" else 0)
                paint(out, px.mask(s, b.get("bold", False)), lx, round(by + li * b.get("pitch", 35)), cols[0])
            continue
        weight = b.get("wght", 900)
        alpha = b.get("alpha", 1.0)
        marks: list[tuple[np.ndarray, int, int]] = []
        if b.get("v"):
            lines = text.split("\n")
            cw = b.get("cw", ow / len(lines))
            n = max(sum(map(_vadv, c)) for c in lines)
            maxh = b.get("maxh", oh)
            # 글자 크기는 원작 글자 폭에서, 간격은 원작이 차지하던 높이에서 정해요
            cell = min(cw * 1.32, maxh / n)
            pitch = min(b.get("pitch", cell * 1.35), maxh / n)
            gh, gw = cell * b.get("fill", 0.9), min(cw * b.get("wfill", 0.98), cell * 1.02)
            step = b.get("colstep", cw * 1.12)
            for li, s in enumerate(lines):
                lx = cx + (li - (len(lines) - 1) / 2) * step
                tot = pitch * sum(map(_vadv, s))
                top = iy0 + b.get("dy", 0) if b.get("top") else cy - tot / 2
                for c in s:
                    adv = pitch * _vadv(c)
                    if c == " ":
                        top += adv
                        continue
                    em = gh / 0.86
                    g = serif_mask(font, c, em, gw / (em * 0.86), weight)
                    a, bb, c1, d1 = ink_box(g)
                    if c in "~…—-":  # 가로로 긴 부호는 세로쓰기에 맞춰 돌려요
                        g = np.rot90(g[bb:d1, a:c1], -1)
                        marks.append((g, round(lx - g.shape[1] / 2), round(top + (adv - g.shape[0]) / 2)))
                    elif c in ".,":
                        marks.append((g[bb:d1, a:c1], round(lx - (c1 - a) / 2), round(top)))
                    else:
                        marks.append((g[:, a:c1], round(lx - (c1 - a) / 2), round(top + adv / 2 - em * 0.72)))
                    top += adv
        else:
            lines = text.split("\n")
            size = b.get("size") or oh / len(lines) / 0.9
            sx = b.get("sx", 0.78)
            gap = b.get("gap", size * 0.04)
            maxw = b.get("maxw", max(ow * 1.3, 1))
            if b.get("wrap"):
                lines = wrap(lines, maxw, lambda s: _w(font, s, size, sx, weight, gap))
            ws = [_w(font, s, size, sx, weight, gap) for s in lines]
            if max(ws) > maxw:
                r = maxw / max(ws)
                sx, gap = sx * r, gap * r
                if sx < 0.62:
                    size, sx = size * sx / 0.62, 0.62
                ws = [_w(font, s, size, sx, weight, gap) for s in lines]
            pitch = b.get("pitch", size * 1.3)
            for li, s in enumerate(lines):
                g = serif_mask(font, s, size, sx, weight, gap)
                a, _, c1, _ = ink_box(g)
                g = g[:, a:c1]
                ly = cy + (li - (len(lines) - 1) / 2) * pitch
                if b.get("top"):
                    ly = iy0 + size * 0.45 + li * pitch + b.get("dy", 0)
                al = b.get("align", "c")
                lx = ix0 + b.get("dx", 0) if al == "l" else (ix1 - g.shape[1] if al == "r" else cx - g.shape[1] / 2)
                marks.append((g, round(lx), round(ly - size * 0.72)))
        for j, (g, gx, gy) in enumerate(marks):
            if b.get("rough"):
                g, gx, gy = rough(g, i * 100 + j, b["rough"]), gx - 3, gy - 3
            if b.get("glow"):  # 글자 둘레의 번진 빛: [흐림 반지름, 색, 세기]
                import cv2

                gr, gc, gs = b["glow"]
                q = int(gr * 3)
                gm = np.pad(g, q).astype(np.float32)
                gm = np.clip(cv2.GaussianBlur(cv2.dilate(gm, np.ones((3, 3), np.uint8)), (0, 0), gr) * gs, 0, 255)
                paint(out, gm, gx - q, gy - q, gc)
            if b.get("shadow"):
                sdx, sdy, sc, sa = b["shadow"]
                paint(out, g, gx + sdx, gy + sdy, sc, sa)
            # 줄마다 색이 다르면 한 줄씩 얹어요
            if b.get("grad"):
                for r in range(g.shape[0]):
                    yy = min(max(gy + r - y, 0), len(cols) - 1)
                    paint(out, g[r : r + 1], gx, gy + r, cols[yy], alpha)
            else:
                paint(out, g, gx, gy, cols[0], alpha)
    return out


def _vadv(c: str) -> float:
    """세로쓰기에서 글자 하나가 차지하는 칸."""
    return 0.45 if c == " " else 0.4 if c in ".," else 0.75 if c in "?!…" else 1.0


def _w(font: Path, s: str, size: float, sx: float, weight: int, gap: float) -> float:
    f = _serif(str(font), round(size * SS), weight)
    return sum(f.getlength(c) * sx * (0.72 if c == " " else 1) / SS + gap for c in s)


def render_pixel(orig: np.ndarray, b: dict, px: Pixel, tr) -> np.ndarray:
    """원작 글자를 모두 지우고 같은 자리에서 시작하는 도트 문단을 그려요."""
    H, W = orig.shape[:2]
    out = orig.copy()
    x0, top = b["at"]
    keep = b.get("keep", 0)  # 왼쪽 그림 폭
    bd = b.get("border", 4)  # 원작 테두리 두께(그대로 둬요)
    out[bd : H - bd, (keep + bd if keep else bd) : W - bd] = 0
    fr = b.get("frame")
    if fr:
        out = orig.copy()
        out[fr[1] : fr[3], fr[0] : fr[2]] = 0
    right = b.get("right", W - 8)
    paras = [tr(p) for p in b["paras"]]
    lines = wrap(paras, right - x0, px.width)
    n = len(lines)
    pitch = b.get("pitch", 35)
    glyph = 12 * px.k
    if n > 1:
        pitch = min(pitch, (H - 10 - glyph) / (n - 1))
    y = min(top, (H - 5 - glyph) - pitch * (n - 1)) if n > 1 else top
    y = max(y, 3)
    if pitch < glyph + 1:
        raise SystemExit(f"줄이 넘쳐요({n}줄, 간격 {pitch:.1f}): {lines}")
    for i, s in enumerate(lines):
        mt = re.match(r"^「[^」]*」", s) if b.get("title") else None
        xx = x0
        if mt:
            g = px.mask(mt.group(0), bold=True)
            paint(out, g, xx, round(y), b["color"])
            xx += px.width(mt.group(0)) + 4
            s = s[mt.end() :].lstrip()
        paint(out, px.mask(s), xx, round(y + i * pitch), b["color"])
        right_end = xx + px.width(s)
    if b.get("badge"):  # 제목 뒤에 붙는 표시(생방송 등)를 한글 길이에 맞춰 옮겨요
        bx, by, bw, bh = b["badge"]
        bx2 = min(right_end + 14, W - bw - 4)
        out[by : by + bh, bx2 : bx2 + bw] = b["_badge_src"][by : by + bh, bx : bx + bw]
    return out


# ---------------------------------------------------------------- 실행
def load_rgba(p: Path) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float32)


def save_like(a: np.ndarray, p: Path) -> None:
    im = Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8), "RGBA")
    tmp = p.with_name(p.name + ".tmp")
    if p.suffix.lower() in (".jpg", ".jpeg"):
        im.convert("RGB").save(tmp, "JPEG", quality=95, subsampling=0)
    else:
        im.save(tmp, "PNG", optimize=True)
    os.replace(tmp, p)


def main() -> int:
    work = default_work_dir()
    ap = argparse.ArgumentParser(description="《두칠》 이미지 한글 다시 그리기")
    ap.add_argument("--work-dir", type=Path, default=work)
    ap.add_argument("--orig", type=Path, required=True, help="원작 이미지 폴더(한글본과 같은 파일 이름)")
    ap.add_argument("--prev", type=Path, required=True, help="예전 한글 이미지 폴더(배경 복원에 써요)")
    ap.add_argument("--out", type=Path, default=None, help="기본값: images/all")
    ap.add_argument("--out-hanja", type=Path, default=None, help="기본값: images/hanja")
    ap.add_argument("--only", default="", help="파일 이름 정규식")
    args = ap.parse_args()

    spec = json.loads((args.work_dir / "translations/image-text.json").read_text(encoding="utf-8"))["images"]
    out_p = args.out or args.work_dir / "images/all"
    out_h = args.out_hanja or args.work_dir / "images/hanja"
    out_p.mkdir(parents=True, exist_ok=True)
    out_h.mkdir(parents=True, exist_ok=True)
    px = Pixel(args.work_dir / PIXEL_FONT)
    serif = args.work_dir / SERIF_FONT
    n = nh = 0
    for name, s in spec.items():
        if args.only and not re.search(args.only, name):
            continue
        plate = s.get("plate", name)  # 배경이 같은 그림끼리는 제목이 가장 짧은 장을 바탕으로 써요
        orig = load_rgba(args.orig / plate)
        prev = load_rgba(args.prev / plate)

        def draw(tr):
            if s["style"] == "pixel":
                s["_badge_src"] = prev
                return render_pixel(orig, s, px, tr)
            return render_serif(orig, prev, s, serif, px, tr)

        texts = s["paras"] if s["style"] == "pixel" else [b["text"] for b in s["blocks"]]
        hint = s.get("zh", "")
        try:
            save_like(draw(lambda t: t), out_p / name)
            n += 1
            if any(to_hanja(t, hint) != t for t in texts):
                save_like(draw(lambda t: to_hanja(t, hint)), out_h / name)
                nh += 1
        except (SystemExit, Exception) as e:
            print(f"[실패] {name}: {e}", file=sys.stderr)
            raise
    print(f"다시 그린 이미지 {n}장, 한자 독음판 {nh}장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
