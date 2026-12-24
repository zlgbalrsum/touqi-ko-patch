"""「가 · 또렷하게」 스킨의 그림을 만들어요. 손으로 그린 파일은 없어요.

  python -B mods/skins/realga/bake.py           # art/ 의 가림판과 skin.json 의 art · images 를 다시 만들기
  python -B mods/skins/realga/bake.py --check   # 만들지 않고 지금 것과 같은지만 보기

그림의 치수는 이 파일이 원본이고, 글자 · 자리 값은 skin.json 이 원본이에요. 색은 어디에도 안 적어요(색 스킨에서 받아요).
자리는 모두 960×540 좌표예요. 원작 그림에서 가져온 것은 크기와 자리뿐이에요.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SMOOTH = 8

WINDOW = (124, 36, 712)  # 대화 창 x · y · 너비. 아래는 원작처럼 화면 밖으로 이어져요
TAGS = {"left": (244, 3, 156, 56), "right": (567, 3, 156, 56)}  # 이름표. 원작보다 12 안쪽이에요(얼굴 틀이 덮어도 이름이 가운데로 보이게요)
EDGE = 3  # 바깥 어두운 테. 원작의 먹선 자리예요
LINE = 2  # 또렷한 테
HAIR = 1.5  # 안쪽 가는 선
GAP = 6  # 테와 가는 선 사이
NEXT = (800, 160, 14, 9)  # 다음 표시


def grow(rect, by):
    x, y, w, h = rect
    return [x - by, y - by, w + by * 2, h + by * 2]


def plate(rect, round_, *, fill="paper", alpha=0.97, line="line", hair=0.6, width=LINE):
    """어두운 바깥 테 → 바탕 → 테(강조색을 살짝 얹어 밝혀요) → 안쪽 가는 선. 모든 창과 단추가 이 한 벌이에요."""
    corner = {"round": round_}
    return [
        {"draw": "box", "role": "desk", "alpha": 0.92, "rect": grow(rect, EDGE), "round": round_ + EDGE},
        {"draw": "box", "role": fill, "alpha": alpha, "rect": list(rect), **corner},
        {"draw": "frame", "role": line, "rect": list(rect), **corner, "width": width},
        {"draw": "frame", "role": "accentText", "alpha": 0.26, "rect": list(rect), **corner, "width": width},
        {"draw": "frame", "role": line, "alpha": hair, "rect": grow(rect, -GAP), "round": max(1, round_ - GAP + 1), "width": HAIR},
    ]


def window(top, tag=None):
    x, y, w = WINDOW
    y += top
    base = plate((x, y, w, 180), 10)
    # 아래로 갈수록 붉어지는 바탕. 옆 테 안쪽에만 깔아요
    base.insert(2, {"draw": "gradient", "role": "soft", "rect": [x + 1, y + 12, w - 2, 132], "to": [0, 0.9], "dir": "down"})
    base.append({"draw": "mask", "role": "accentText", "file": "next.png", "rect": [NEXT[0], NEXT[1] + top, NEXT[2], NEXT[3]]})
    if tag:
        tx, ty, tw, th = TAGS[tag]
        base += plate((tx, ty + top, tw, th), 3, fill="soft", alpha=1)
    return base


def face(x, y):
    return plate((x + 5, y + 4.5, 157, 157), 78.5, fill="soft", alpha=1, hair=0.5)


def choice(rect, on):
    if not on:
        return plate(rect, 3, alpha=0.96)
    out = plate(grow(rect, 2), 3, fill="soft", alpha=1, line="accentText", hair=0.55, width=2.5)
    x, y, w, h = rect
    for side, file in ((x + 14, "mark-right.png"), (x + w - 14 - 7, "mark-left.png")):
        out.append({"draw": "mask", "role": "accentText", "file": file, "rect": [side, y + h / 2 - 6, 7, 12]})
    return out


def dots(on):
    out = []
    for k in range(6):
        at = [round(1 + k * 49.6), 1, 34, 34]
        out.append({"draw": "box", "role": "desk", "alpha": 0.9, "rect": at, "round": 17})
        inner = grow(at, -4)
        if on:
            out.append({"draw": "box", "role": "accentText", "rect": inner, "round": 13})
        else:
            out.append({"draw": "frame", "role": "line", "rect": inner, "round": 13, "width": 2})
    return out


def art():
    choices = {"choice": ((450, 60), (24, 8, 402, 44)), "choice-flat": ((400, 50), (5, 5, 390, 40)), "choice-short": ((228, 60), (15, 8, 198, 44))}
    out = {
        "window": {"size": [960, 180], "layers": window(0)},
        "window-left": {"size": [960, 180], "layers": window(0, "left")},
        "window-right": {"size": [960, 180], "layers": window(0, "right")},
        "window-face": {"size": [960, 540], "layers": window(360, "left") + face(100, 300)},
        "face": {"size": [167, 166], "layers": face(0, 0)},
    }
    for name, (size, rect) in choices.items():
        out[name] = {"size": list(size), "layers": choice(rect, False)}
        out[name + "-on"] = {"size": list(size), "layers": choice(rect, True)}
    out["time"] = {"size": [284, 36], "layers": dots(False)}
    out["time-on"] = {"size": [284, 36], "layers": dots(True)}
    return out


def images():
    out = {
        "Graphics/Half/对话框0.png": {"art": "window", "part": "dialog", "window": True},
        "Graphics/Half/对话框1.png": {"art": "window-left", "part": "dialog", "window": True},
        "Graphics/Half/对话框2.png": {"art": "window-right", "part": "dialog", "window": True},
        "Graphics/Half/对话框3.png": {"art": "window-face", "part": "dialog", "window": True},
        "Graphics/Half/对话头像框.png": {"art": "face", "part": "dialog"},
    }
    for file, name in (("选项框", "choice"), ("选项框2", "choice-flat"), ("短选项框", "choice-short")):
        out[f"Graphics/Button/{file}A.png"] = {"art": name, "part": "choice"}
        out[f"Graphics/Button/{file}B.png"] = {"art": name + "-on", "part": "choice"}
    out["Graphics/Other/限时条A.png"] = {"art": "time", "part": "choice"}
    out["Graphics/Other/限时条B.png"] = {"art": "time-on", "part": "choice"}
    return out


def triangle(w, h, turn, density):
    big = (round(w * density * SMOOTH), round(h * density * SMOOTH))
    im = Image.new("L", big, 0)
    x, y = big[0] - 1, big[1] - 1
    points = {"down": [(0, 0), (x, 0), (x / 2, y)], "right": [(0, 0), (x, y / 2), (0, y)], "left": [(x, 0), (0, y / 2), (x, y)]}[turn]
    ImageDraw.Draw(im).polygon(points, fill=255)
    out = io.BytesIO()
    im.resize((round(w * density), round(h * density)), Image.Resampling.BOX).save(out, "PNG", optimize=True)
    return out.getvalue()


def lines(value, depth=0):
    """그림 겹 하나가 한 줄이 되게 적어요. 바뀐 곳을 눈으로 견주기 쉬워요."""
    flat = json.dumps(value, ensure_ascii=False)
    if not isinstance(value, (dict, list)) or not value or (len(flat) < 230 and depth):
        return flat
    pad, end = "  " * (depth + 1), "\n" + "  " * depth
    if isinstance(value, list):
        return "[\n" + ",\n".join(pad + lines(v, depth + 1) for v in value) + end + "]"
    return "{\n" + ",\n".join(f"{pad}{json.dumps(k, ensure_ascii=False)}: {lines(v, depth + 1)}" for k, v in value.items()) + end + "}"


def made():
    data = json.loads((HERE / "skin.json").read_text(encoding="utf-8")) | {"art": art(), "images": images()}
    d = data["density"]
    return {
        HERE / "art" / "next.png": triangle(NEXT[2], NEXT[3], "down", d),
        HERE / "art" / "mark-right.png": triangle(7, 12, "right", d),
        HERE / "art" / "mark-left.png": triangle(7, 12, "left", d),
        HERE / "skin.json": (lines(data) + "\n").encode("utf-8"),
    }


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    files = made()
    if "--check" in sys.argv[1:]:
        old = [p.name for p, body in files.items() if not p.is_file() or p.read_bytes().replace(b"\r\n", b"\n") != body.replace(b"\r\n", b"\n")]
        print("다시 구워야 해요: " + ", ".join(old) if old else "[OK] 구운 것과 같아요")
        return 1 if old else 0
    (HERE / "art").mkdir(exist_ok=True)
    for path, body in files.items():
        path.write_bytes(body)
    print(f"  {len(files)}개를 구웠어요")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
