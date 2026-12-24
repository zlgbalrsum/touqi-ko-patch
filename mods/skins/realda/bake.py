#!/usr/bin/env python3
"""「자막 띠」 꼴의 가림판을 구워요. 그림은 모두 여기 식으로 그려요(손으로 그린 파일이 없어요). 색은 안 넣어요 — 색 스킨이 입혀요.

  python -B mods/skins/realda/bake.py           # art/ 에 굽기
  python -B mods/skins/realda/bake.py --check   # 저장된 그림이 이 대본의 결과와 같은지만 보기

그림 속 글자(「대사 기록」 · 「닫기」)는 tools/bake_shapes.py 가 구워요.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from skins import screens  # noqa: E402

SKIN = json.loads((HERE / "skin.json").read_text(encoding="utf-8"))
D = SKIN["density"]


def ease(t: np.ndarray) -> np.ndarray:
    """처음과 끝이 부드러운 0~1. 띠가 시작하는 금이 안 보이게요."""
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (t * 6 - 15) + 10)


def grid(w: float, h: float) -> tuple[np.ndarray, np.ndarray]:
    """점마다의 가운데 자리(960×540 좌표)."""
    y, x = np.mgrid[0:round(h * D), 0:round(w * D)]
    return (x + 0.5) / D, (y + 0.5) / D


def band() -> np.ndarray:
    """대사 띠. 위 끝은 안 보이고, 이름 줄(y=72)부터 글을 받칠 만큼 짙어요."""
    _, y = grid(*SKIN["art"]["band"]["size"])
    return 0.95 * ease(y / 80) + 0.02 * ease((y - 80) / 100)


def pick() -> np.ndarray:
    """선택지 바탕. 왼쪽에서 스며 나와 화면 오른쪽 끝까지 이어져요."""
    x, _ = grid(*SKIN["art"]["pick"]["size"])
    return 0.9 * ease(x / 56)


def next_mark() -> np.ndarray:
    """다음 표시. 굵기가 고른 꺾은 선이에요. 쪽을 넘기는 단추는 이것을 돌려 써요."""
    big = 8
    x, y = grid(12 * big, 8 * big)
    x, y = x / big, y / big
    ax, ay, bx, by = 1.5, 1.5, 6.0, 6.0
    px = np.minimum(x, 12 - x)  # 좌우가 같아서 왼쪽 팔만 재요
    t = np.clip(((px - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
    far = np.hypot(px - ax - t * (bx - ax), y - ay - t * (by - ay))
    ink = (far <= 0.95).astype(float)
    h, w = ink.shape
    return ink.reshape(h // big, big, w // big, big).mean(axis=(1, 3))


ART = {"band.png": band, "pick.png": pick, "next.png": next_mark, "prev-page.png": lambda: np.rot90(next_mark(), -1), "next-page.png": lambda: np.rot90(next_mark(), 1)}

FONT = "notosans"
ROW = (268, 42)  # 메뉴 한 줄


def under(x, y, w):
    """제목 아래 가는 줄과 짧은 강조 줄. 이름 줄과 같은 꼴이에요."""
    return [{"draw": "gradient", "role": "line", "rect": [x, y + 0.5, w, 1], "to": [0.9, 0.2], "dir": "right"}, {"draw": "box", "role": "accentText", "rect": [x, y, 88, 2]}]


class Kit(screens.Kit):
    """「자막 띠」 — 상자가 없어요. 메뉴는 왼쪽 한 줄 목록, 나머지는 온 화면을 쓰고 가는 줄로만 나눠요."""

    def words(self, words, role, center, size, anchor="center", weight=500): return screens.text(words, role, center, size, FONT, weight, anchor)
    def page(self, title): return [{"draw": "box", "role": "desk", "alpha": 0.97, "rect": [0, 0, 960, 540]}, self.words(title, "accentText", (36, 50), 24, "left", 600)] + under(36, 76, 888)

    def plain(self, w, h, words, on, size, *moved):
        """상자 없는 단추. 바탕을 옅게라도 깔아야 게임이 글자 사이도 누른 것으로 봐요."""
        back = {"draw": "gradient", "role": "accent", "rect": [0, 0, w, h], "to": [0.42, 0.1], "dir": "right"} if on else {"draw": "box", "role": "soft", "alpha": 0.7, "rect": [0, 0, w, h]}
        return w, h, [back, {"draw": "box", "role": "accentText" if on else "line", "rect": [0, 0, 3 if on else 1.5, h]}, self.words(words, "text", (18, h / 2), size, "left")], *moved

    def menu_page(self):
        return [{"draw": "box", "role": "desk", "alpha": 0.62, "rect": [0, 0, 960, 540]}, {"draw": "box", "role": "desk", "alpha": 0.93, "rect": [0, 0, 300, 540]},
                {"draw": "box", "role": "line", "alpha": 0.7, "rect": [300, 0, 1.5, 540]}, self.words("메뉴", "accentText", (36, 58), 26, "left", 600)] + under(36, 84, 228)

    def menu_button(self, n, words, on):
        w, h = ROW
        back = [{"draw": "gradient", "role": "accent", "rect": [0, 0, w, h], "to": [0.5, 0.06], "dir": "right"}, {"draw": "box", "role": "accentText", "rect": [0, 0, 4, h]}] if on else [{"draw": "box", "role": "desk", "alpha": 0.5, "rect": [0, 0, w, h]}]
        return w, h, back + [self.words(words, "text", (36, h / 2), 22, "left", 600 if on else 500)], [0, 100 + n * 46]

    def menu_back(self): return 99, 32, [{"draw": "box", "role": "desk", "alpha": 0.9, "rect": [0, 0, 99, 32], "round": 4}, {"draw": "frame", "role": "line", "rect": [0, 0, 99, 32], "round": 4, "width": 1}, self.words("돌아가기", "text", (49.5, 16), 17)]
    def save_page(self): return self.page("저장 기록")

    def save_slot(self):
        return 204, 165, [{"draw": "box", "role": "soft", "alpha": 0.8, "rect": [0, 0, 204, 165]}, {"draw": "box", "role": "desk", "rect": [2, 1, 201, 113]}, {"draw": "box", "role": "line", "alpha": 0.8, "rect": [0, 114, 204, 1]}, {"draw": "box", "role": "accentText", "rect": [0, 114, 40, 2]}]

    def save_arrow(self, left): return 45, 48, [{"draw": "box", "role": "soft", "alpha": 0.7, "rect": [2, 4, 41, 40], "round": 4}, {"draw": "mask", "role": "accentText", "file": "prev-page.png" if left else "next-page.png", "rect": [18, 18, 8, 12]}]
    def save_back(self, on): return self.plain(164, 44, "돌아가기", on, 20, [752, 240])

    def setting_page(self):
        out = [{"draw": "box", "role": "desk", "alpha": 0.94, "rect": [0, 0, 960, 400]}, {"draw": "gradient", "role": "desk", "rect": [0, 400, 960, 140], "to": [0.94, 0.75], "dir": "down"}]
        out += [self.words(t, "text", (196, y), 21, "right") for t, y in screens.SETTING_ROWS]
        out += [self.words(t, "text", (602, y), 19, "right") for t, y in screens.SETTING_TOGGLES]
        out += [{"draw": "gradient", "role": "line", "rect": [60, y, 440, 1], "to": [0.8, 0.1], "dir": "right"} for y in (156, 254)]
        return out + under(60, 48, 840) + [{"draw": "gradient", "role": "line", "rect": [530, 207, 154, 1], "to": [0.8, 0.1], "dir": "right"}]

    def setting_slider(self, full): return [{"draw": "box", "role": "accentText" if full else "soft", "rect": [0, 14, 284, 8], "round": 4}]
    def setting_toggle(self, on): return 55, 54, [{"draw": "box", "role": "desk", "alpha": 0.6, "rect": [12, 12, 30, 30], "round": 15}, {"draw": "frame", "role": "accentText" if on else "line", "rect": [15, 15, 24, 24], "round": 12, "width": 1.5}] + ([{"draw": "box", "role": "accentText", "rect": [21, 21, 12, 12], "round": 6}] if on else [])
    def setting_button(self, words, n): return self.plain(170, 46, words, False, 20, [730, 68 + n * 56])
    def log_page(self): return None  # 대사 기록은 넓이까지 바꿔서 skin.json 에 손으로 적어 둬요

    def ghost(self): return [{"draw": "mask", "role": "desk", "file": "band.png", "rect": [0, 320, 960, 220]}, {"draw": "mask", "role": "accentText", "file": "next.png", "rect": [474, 525, 12, 8]}]


def main(argv: list[str]) -> int:
    bad = []
    for name, draw in ART.items():
        px = np.rint(draw() * 255).astype(np.uint8)
        fp = HERE / "art" / name
        if "--check" in argv:
            if not fp.is_file() or not np.array_equal(np.asarray(Image.open(fp).convert("L")), px):
                bad.append(name)
            continue
        fp.parent.mkdir(exist_ok=True)
        out = io.BytesIO()
        Image.fromarray(px).save(out, "PNG", optimize=True)
        fp.write_bytes(out.getvalue())
        print(f"  {name} {px.shape[1]}×{px.shape[0]} {out.tell():,}바이트")
    data = screens.skin_json(HERE / "skin.json", Kit())
    if "--check" not in argv:
        (HERE / "skin.json").write_bytes(data)
    elif (HERE / "skin.json").read_bytes().replace(b"\r\n", b"\n") != data:
        bad.append("skin.json")
    if bad:
        print("이 대본의 결과와 달라요: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
