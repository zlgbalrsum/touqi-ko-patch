"""명세(`image-text.json`)에 없는 옛 그림 속 이름을 한자 독음으로 바꿔 `images/hanja` 에 담는 도구.

가입 화면의 기본 이름 · 쪽지 · 신문 · 전단처럼 명세 없이 그린 그림은 독음판이 안 만들어져서,
독음을 골라도 그림에만 중국어 발음이 남았어요. 한글본에서 옛 글자의 크기와 자리를 재고, 이름이 든 자리만 다시 써요.
이름 앞의 글자와 배경은 한 점도 안 바꿔요. 글이 안 읽히게 줄여 둔 목록 그림은 그대로 둬요. 원작 그림은 읽지 않아요.

글꼴은 처음 그릴 때 쓴 것과 같아요(동해독도 · 송명 · Noto Sans KR, 모두 SIL OFL). `--fonts` 폴더에
`dokdo*` · `song*` · `noto400*` · `noto500*` · `noto700*` 이름으로 둬요. 조각 글꼴 여러 개로 나뉘어 있어도 돼요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import functools
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pack import default_work_dir
from render_images import PIXEL_FONT, Pixel, load_rgba, lum, save_like

SS = 8  # 초과표본 배율

# (그림, 지금 글자, 새 글자)
PIXEL_NAMES = (
    ("reg-preset-m-full.png", "리위팅", "이우정"),
    ("reg-preset-f-full.png", "리위팅", "이우정"),
    ("reg-preset-m-short.png", "아위", "아우"),
    ("reg-preset-f-short.png", "아위", "아우"),
)

SPLIT = ("interview-1.png", "interview-2.png", "w9-08.png")  # 붉은 · 푸른색이 어긋나게 찍힌 그림
EVEN = ("interview-2.png",)  # 그중 글자가 안 바랜 그림. 줄에서 가장 짙은 먹으로 써요

# (그림들, 찾을 상자 x y w h, 글꼴, 크기 범위, 지금 줄, 새 줄)
LINES = (
    (("interview-1.png",), (160, 110, 150, 50), "dokdo", (40, 47), "가오판이", "고범이"),
    (("interview-1.png",), (85, 430, 700, 30), "noto500", (17, 20), "답변: 네! 안녕하세요, 저는 가오판이이고 올해 열한 살이에요!", "답변: 네! 안녕하세요, 저는 고범이이고 올해 열한 살이에요!"),
    (("interview-2.png",), (90, 57, 590, 26), "noto500", (17, 20), "답변: 그때 제가, 그, 무대 오른쪽 근처에 있었거든요. 공주랑 롄성이 나오는", "답변: 그때 제가, 그, 무대 오른쪽 근처에 있었거든요. 공주랑 연생이 나오는"),
    (("interview-2.png",), (90, 81, 590, 26), "noto500", (17, 20), "장면이었는데, 공주가 롄성한테 \"우리 도망치자\"고 할 때 제가 나가서 막아야", "장면이었는데, 공주가 연생한테 \"우리 도망치자\"고 할 때 제가 나가서 막아야"),
    (("w9-03.png",), (255, 25, 370, 45), "dokdo", (27, 30), "미즈위안, 너 왜 내 작품을 빼앗아 갔어", "미지원, 너 왜 내 작품을 빼앗아 갔어"),
    (("w9-08.png",), (422, 114, 100, 26), "noto500", (14, 17), "성명: 장루", "성명: 장로"),
    (("w9-10.png",), (0, 412, 416, 30), "noto400", (17, 20), "수용하던 곳이었으나, 훗날 '장청(乘)'이라는 상인이", "수용하던 곳이었으나, 훗날 '장승(乘)'이라는 상인이"),
    (("w9-11.png",), (0, 118, 416, 30), "noto400", (17, 20), "없다는 소문이 돌았고, 이에 장청(承)은 도인을", "없다는 소문이 돌았고, 이에 장승(承)은 도인을"),
    (("w9-12.png",), (0, 180, 416, 30), "noto400", (17, 20), "93년 말, 스스로 장청(承)의 후손이라 칭한 한", "93년 말, 스스로 장승(承)의 후손이라 칭한 한"),
    (("w9-07.png",), (330, 143, 455, 22), "song", (14, 15.5), "포목상 천밍더 씨는 8월 7일 쉰 살 생신", "포목상 진명덕 씨는 8월 7일 쉰 살 생신"),
    (("w9-07.png",), (25, 187, 765, 22), "song", (14, 15.5), "천 씨 부인은 본사에 \"나으리께서는", "진 씨 부인은 본사에 \"나으리께서는"),
    (("w9-07.png",), (90, 232, 700, 22), "song", (14, 15.5), "주인 미청저우 씨의 말에 따르면", "주인 복성주 씨의 말에 따르면"),
    (("w9-07.png",), (290, 232, 500, 22), "song", (14, 15.5), "천 씨는 처음 가게를", "진 씨는 처음 가게를"),
    (("w9-07.png",), (480, 296, 318, 24), "song", (14, 15.5), "덧붙여 미청저우 씨에 따르면", "덧붙여 복성주 씨에 따르면"),
    (("w9-07.png",), (610, 296, 180, 24), "song", (14, 15.5), "따르면 천 씨는 원래 열", "따르면 진 씨는 원래 열"),
    (("w9-07.png",), (560, 316, 230, 24), "song", (14, 15.5), "전했고, 직후 천 씨는", "전했고, 직후 진 씨는"),
)
# 세로로 적거나 기울여 쓴 자리. 상자 안의 글자를 지우고 정한 자리에 새로 써요
# (그림, 지울 상자, 글꼴, 크기, 기울기, ((새 글자, 가운데 x, 가운데 y), ...))
REPAINT = (
    ("w9-07.png", (925, 307, 18, 58), "song", 12.5, 0, (("방", 934, 316), ("소", 934, 330), ("금", 934, 344))),
)


class Fonts:
    def __init__(self, folder: Path):
        self.dir = folder

    @functools.lru_cache(maxsize=None)
    def pieces(self, name: str) -> list[tuple[str, frozenset]]:
        from fontTools.ttLib import TTFont

        found = [(str(p), frozenset(TTFont(p).getBestCmap())) for p in sorted(self.dir.glob(name + "*.ttf"))]
        if not found:
            raise SystemExit(f"글꼴이 없어요: {self.dir / name}*.ttf")
        return found

    @functools.lru_cache(maxsize=None)
    def at(self, name: str, ch: str, px: int) -> ImageFont.FreeTypeFont:
        for path, chars in self.pieces(name):
            if ord(ch) in chars:
                return ImageFont.truetype(path, px)
        raise SystemExit(f"{name} 에 없는 글자예요: {ch}")

    def ends(self, name: str, text: str, size: float) -> list[float]:
        """글자마다의 끝 자리(px). 첫 글자는 0 에서 시작해요."""
        out, x = [], 0.0
        for ch in text:
            x += self.at(name, ch, round(size * SS)).getlength(ch) / SS
            out.append(x)
        return out

    def draw(self, name: str, text: str, size: float, tilt: float = 0) -> np.ndarray:
        """왼쪽 여백 4px · 밑줄 자리 4px + 1.1em 인 0~1 마스크."""
        px = round(size * SS)
        im = Image.new("L", (round((self.ends(name, text, size)[-1] + 12) * SS), round((size * 1.5 + 8) * SS)))
        d, x = ImageDraw.Draw(im), 4.0 * SS
        for ch in text:
            f = self.at(name, ch, px)
            d.text((x, 4 * SS + 1.1 * px), ch, font=f, fill=255, anchor="ls")
            x += f.getlength(ch)
        if tilt:
            im = im.rotate(tilt, Image.BICUBIC, expand=True)
        return np.asarray(im.resize((im.width // SS, im.height // SS), Image.BOX)).astype(np.float32) / 255


def dark(a: np.ndarray, ker: int = 21) -> np.ndarray:
    """둘레보다 어두운 만큼(0~1). 종이의 밝기 차이는 빠져요."""
    import cv2

    m = cv2.morphologyEx(a, cv2.MORPH_CLOSE, np.ones((ker, ker), np.uint8)) - a
    return np.clip(m / max(1.0, np.percentile(m, 99.5)), 0, 1).astype(np.float32)


def seek(field: np.ndarray, mark: np.ndarray, near=None) -> tuple[float, int, int]:
    """mark 가 field 에서 가장 잘 맞는 자리. near=(x, y, 여유) 면 그 둘레만 봐요."""
    import cv2

    ys, xs = np.where(mark > 0.1)
    x0, y0 = xs.min(), ys.min()
    t = mark[y0 : ys.max() + 1, x0 : xs.max() + 1]
    if t.shape[0] > field.shape[0] or t.shape[1] > field.shape[1]:
        return -1.0, 0, 0
    r = cv2.matchTemplate(field, t, cv2.TM_CCOEFF_NORMED)
    if near:
        keep = np.full_like(r, -1)
        cx, cy, w = near[0] + x0, near[1] + y0, near[2]
        s = (slice(max(0, cy - 1), cy + 2), slice(max(0, cx - w), cx + w + 1))
        keep[s] = r[s]
        r = keep
    _, v, _, at = cv2.minMaxLoc(r)
    return v, int(at[0] - x0), int(at[1] - y0)


def lay(mark: np.ndarray, shape, x: int, y: int) -> np.ndarray:
    out = np.zeros(shape, np.float32)
    h, w = mark.shape
    a0, b0 = max(0, y), max(0, x)
    a1, b1 = min(shape[0], y + h), min(shape[1], x + w)
    out[a0:a1, b0:b1] = mark[a0 - y : a1 - y, b0 - x : b1 - x]
    return out


def rewrite(img: np.ndarray, box, old: np.ndarray, new: np.ndarray, at, span, move: int = 0, split: bool = False, even: bool = False) -> None:
    """옛 글자(old)의 span 칸만 지우고 새 글자(new)를 같은 먹으로 써요. 폭이 달라진 만큼(move) 뒤의 글은 통째로 옮겨요."""
    import cv2

    x, y, w, h = box
    lo, hi = max(0, round(span[0] + at[0])), min(w, round(span[1] + at[0]))
    for c in range(3):
        part = img[y : y + h, x : x + w, c]
        cx, cy = seek(dark(part), old, (at[0], at[1], 5))[1:] if split else at  # 색이 어긋나게 찍힌 그림은 색마다 자리를 재요
        side = cx - at[0]
        was, now = lay(old, part.shape, cx, cy), lay(new, part.shape, cx, cy)
        was[:, : max(0, lo + side)] = was[:, hi + side :] = 0
        now[:, : max(0, lo + side)] = now[:, max(0, hi + side + move) :] = 0
        hole = cv2.dilate((was > 0.04).astype(np.uint8), np.ones((3, 3), np.uint8))
        clean = cv2.inpaint(np.clip(part, 0, 255).astype(np.uint8), hole, 3, cv2.INPAINT_TELEA).astype(np.float32)
        clean = np.where(hole > 0, clean, part)
        core = was > (0.6 if (was > 0.6).sum() > 8 else 0.3)
        drop = (clean - part) / np.maximum(was, 0.3)
        ink = np.full(part.shape, np.percentile(drop[core], 70) if core.any() else 0, np.float32)
        if even:
            ink = np.full(part.shape, np.percentile((clean - part)[hole > 0], 95) if hole.any() else 0, np.float32)
        elif split:  # 군데군데 바랜 글자는 새 글자도 그 자리에서 똑같이 바래요
            weight = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 6)
            local = cv2.GaussianBlur(np.where(core, drop, 0).astype(np.float32), (0, 0), 6) / np.maximum(weight, 1e-3)
            ink = np.where(weight > 0.01, local, ink)
        end = hi + max(0, side)
        if move < 0:
            clean[:, end + move : w + move] = clean[:, end:].copy()
        elif move > 0:
            clean[:, end + move :] = clean[:, end : w - move].copy()
        img[y : y + h, x : x + w, c] = np.clip(clean - now * ink, 0, 255)


def repaint(img: np.ndarray, box, fonts: Fonts, font: str, size: float, tilt: float, words) -> None:
    import cv2

    x, y, w, h = box
    mark = np.zeros((h, w), np.float32)
    for text, cx, cy in words:
        g = fonts.draw(font, text, size, tilt)
        ys, xs = np.where(g > 0.1)
        g = g[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
        mark = np.maximum(mark, lay(g, mark.shape, round(cx - x - g.shape[1] / 2), round(cy - y - g.shape[0] / 2)))
    part = img[y : y + h, x : x + w]
    hole = cv2.dilate((dark(lum(part).astype(np.float32), 9) > 0.22).astype(np.uint8), np.ones((3, 3), np.uint8))
    for c in range(3):
        was = part[..., c].copy()
        clean = cv2.inpaint(np.clip(was, 0, 255).astype(np.uint8), hole, 3, cv2.INPAINT_TELEA).astype(np.float32)
        ink = np.percentile((clean - was)[hole > 0], 97)
        img[y : y + h, x : x + w, c] = np.clip(clean - mark * ink, 0, 255)


def fit_line(img, box, fonts: Fonts, font: str, sizes, text: str) -> tuple[float, float, int, int]:
    x, y, w, h = box
    a = img[y : y + h, x : x + w]
    field = dark(np.where(a[..., 3] < 8, 255, lum(a)).astype(np.float32))
    best = (-1.0, 0.0, 0, 0)
    for size in np.arange(sizes[0], sizes[1] + 0.01, 0.25):
        v, px, py = seek(field, fonts.draw(font, text, size))
        if v > best[0]:
            best = (v, float(size), px, py)
    return best


def span_of(fonts: Fonts, font: str, size: float, old: str, new: str) -> tuple[tuple[float, float], int]:
    """(다시 쓸 칸, 뒤의 글을 옮길 폭). 앞뒤로 같은 글자는 빼요."""
    n = next(i for i, (a, b) in enumerate(zip(old, new)) if a != b)
    m = next(i for i in range(len(old) - n) if i >= len(new) - n or old[-1 - i] != new[-1 - i])
    eo, en = fonts.ends(font, old, size), fonts.ends(font, new, size)
    return (4 + (eo[n - 1] if n else 0), 4 + eo[-1 - m]), round(en[-1 - m] - eo[-1 - m])


def pixel_name(src: np.ndarray, px: Pixel, old: str, new: str) -> np.ndarray:
    ink = src[src[..., 3] > 100]
    color = np.median(ink, 0)[:3]
    ys, xs = np.where(src[..., 3] > 100)
    g = (px.mask(new) > 0).astype(np.uint8) * 255
    gy, gx = np.where(g)
    g = g[gy.min() : gy.max() + 1, gx.min() : gx.max() + 1]
    was = np.where(px.mask(old) > 0)  # 글자 칸의 왼쪽 위를 옛 글자와 맞춰요
    x, y = xs.min() - was[1].min() + gx.min(), ys.min() - was[0].min() + gy.min()
    out = np.zeros_like(src)
    out[..., :3] = color
    out[y : y + g.shape[0], x : x + g.shape[1], 3] = g
    out[out[..., 3] == 0] = 0
    return out


def main() -> int:
    work = default_work_dir()
    ap = argparse.ArgumentParser(description="명세 없는 그림의 이름을 한자 독음으로 다시 써요")
    ap.add_argument("--images", type=Path, default=work / "images" / "all")
    ap.add_argument("--out", type=Path, default=work / "images" / "hanja")
    ap.add_argument("--fonts", type=Path, default=work / "fonts" / "source" / "names")
    ap.add_argument("--least", type=float, default=0.5, help="옛 글자를 이만큼 못 알아보면 멈춰요")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    done: dict[str, np.ndarray] = {}
    px = Pixel(work / PIXEL_FONT)
    for name, old, new in PIXEL_NAMES:
        done[name] = pixel_name(load_rgba(args.images / name), px, old, new)
    fonts = Fonts(args.fonts)

    def page(name: str) -> np.ndarray:
        return done.setdefault(name, load_rgba(args.images / name))

    for names, box, font, sizes, old, new in LINES:
        for name in names:
            img = page(name)
            hit = fit_line(img, box, fonts, font, sizes, old)
            print(f"{name} 「{old[:14]}」 일치 {hit[0]:.2f} · 크기 {hit[1]} · 자리 {hit[2:]}")
            if hit[0] < args.least:
                raise SystemExit("옛 글자의 자리를 못 믿겠어요. 상자와 글을 다시 봐 주세요")
            _, size, x, y = hit
            span, move = span_of(fonts, font, size, old, new)
            rewrite(img, box, fonts.draw(font, old, size), fonts.draw(font, new, size), (x, y), span, move, name in SPLIT, name in EVEN)
    for name, box, font, size, tilt, words in REPAINT:
        repaint(page(name), box, fonts, font, size, tilt, words)
    for name, img in done.items():
        save_like(img, args.out / name)
    print(f"이름을 한자 독음으로 다시 쓴 그림 {len(done)}장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
