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
    """다음 표시. 굵기가 고른 꺾은 선이에요."""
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


ART = {"band.png": band, "pick.png": pick, "next.png": next_mark}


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
    if bad:
        print("이 대본의 결과와 달라요: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
