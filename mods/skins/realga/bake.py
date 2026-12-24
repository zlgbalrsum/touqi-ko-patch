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
sys.path.insert(0, str(HERE.parent.parent))
from skins import screens  # noqa: E402

SMOOTH = 8

WINDOW = (124, 36, 712, 141)  # 대화 창 x · y · 너비 · 높이. 원작은 아래가 화면 밖으로 잘리는데, 여기서는 네 변을 다 닫아요
TAGS = {"left": (244, 4, 184, 50), "right": (539, 4, 184, 50)}  # 이름표. 원작보다 넓어서 여덟 자 이름도 안 줄어요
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
    x, y, w, h = WINDOW
    y += top
    base = plate((x, y, w, h), 10)
    # 아래로 갈수록 붉어지는 바탕. 옆 테 안쪽에만 깔아요
    base.insert(2, {"draw": "gradient", "role": "soft", "rect": [x + 2, y + 12, w - 4, h - 22], "to": [0, 0.9], "dir": "down"})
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


FONT = "notosans"
SOFT_BELOW = {"draw": "gradient", "role": "soft", "to": [0, 0.8], "dir": "down"}


def page(x, y, w, h, title, head):
    """화면 한 장짜리 창. 대화 창과 같은 겹테에, 위에 제목 줄이 있어요."""
    out = plate((x, y, w, h), 10)
    out.insert(2, SOFT_BELOW | {"rect": [x + 2, y + h // 2, w - 4, h // 2 - 10]})
    out.append({"draw": "box", "role": "line", "alpha": 0.6, "rect": [x + 14, y + head, w - 28, 1.5]})
    out.append({"draw": "box", "role": "accentText", "rect": [x + 14, y + head - 1, 92, 3]})
    return out + [screens.text(title, "text", (x + 20, y + head / 2 + 2), 23, FONT, anchor="left")]


class Kit(screens.Kit):
    """「또렷하게」 — 자리는 원작 그대로, 모든 창과 단추가 대화 창과 같은 겹테 한 벌이에요."""

    def button(self, w, h, words, on, size, moved=None):
        rect = (5, 5, w - 10, h - 10)
        got = (w, h, choice(rect, on) + [screens.text(words, "accentText" if on else "text", (w / 2, h / 2), size, FONT)])
        return (*got, moved) if moved else got

    def menu_page(self): return page(32, 62, 881, 416, "메뉴", 41)
    def menu_button(self, n, words, on): return self.button(218, 66, words, on, 23, [screens.MENU[n][3], screens.MENU[n][4]])
    def menu_back(self): return (99, 32, plate((3, 3, 93, 26), 3, fill="soft", alpha=1, hair=0) + [screens.text("돌아가기", "text", (49.5, 16), 16, FONT)])
    def save_page(self): return page(29, 33, 904, 473, "저장 기록", 52)

    def save_slot(self):
        return (204, 165, [
            {"draw": "box", "role": "desk", "alpha": 0.95, "rect": [0, 0, 204, 165], "round": 3},
            {"draw": "gradient", "role": "soft", "rect": [2, 116, 200, 47], "to": [0.9, 0.5], "dir": "down"},
            {"draw": "box", "role": "line", "rect": [2, 115, 200, 1.5]},
            {"draw": "box", "role": "line", "alpha": 0.5, "rect": [10, 141, 184, 1]},
            {"draw": "frame", "role": "line", "rect": [0, 0, 204, 165], "round": 3, "width": 2},
            {"draw": "frame", "role": "accentText", "alpha": 0.26, "rect": [0, 0, 204, 165], "round": 3, "width": 2},
        ])

    def save_arrow(self, left):
        x = 19 if left else 19
        return (45, 48, plate((4, 5, 37, 38), 3, hair=0) + [{"draw": "mask", "role": "accentText", "file": f"mark-{'left' if left else 'right'}.png", "rect": [x, 18, 7, 12]}])

    def save_back(self, on): return self.button(164, 46, "돌아가기", on, 19, [752, 240])

    def setting_page(self):
        out = plate((34, 30, 895, 358), 10)
        out.insert(2, SOFT_BELOW | {"rect": [36, 200, 891, 176]})
        out += [screens.text(t, "text", (196, y), 20, FONT, anchor="right") for t, y in screens.SETTING_ROWS]
        out += [screens.text(t, "text", (602, y), 18, FONT, anchor="right") for t, y in screens.SETTING_TOGGLES]
        out += [{"draw": "box", "role": "line", "alpha": 0.5, "rect": [60, y, 440, 1]} for y in (156.5, 254.5)]
        out += [{"draw": "box", "role": "line", "alpha": 0.5, "rect": r} for r in ([514, 56, 1, 306], [700, 56, 1, 306], [530, 207, 154, 1])]
        return out

    def setting_slider(self, full): return dots(full)

    def setting_toggle(self, on):
        ring = [{"draw": "box", "role": "desk", "alpha": 0.95, "rect": [11, 11, 32, 32], "round": 16},
                {"draw": "frame", "role": "accentText" if on else "line", "rect": [11, 11, 32, 32], "round": 16, "width": 2}]
        return (55, 54, ring + ([{"draw": "box", "role": "accentText", "rect": [19, 19, 16, 16], "round": 8}] if on else []))

    def setting_button(self, words, n): return self.button(176, 52, words, False, 20, [728, 66 + n * 62])

    def log_page(self):
        out = plate((243, 34, 469, 473), 10)
        return out + plate((724, 34, 148, 44), 3, fill="soft", alpha=1) + [screens.text("대사 기록", "text", (798, 56), 20, FONT)]

    def log_close(self): return (63, 134, plate((3, 3, 57, 40), 3, fill="soft", alpha=1, hair=0) + [screens.text("닫기", "text", (31.5, 23), 17, FONT)])

    def ghost(self):
        return [
            {"draw": "box", "role": "desk", "alpha": 0.86, "rect": [0, 392, 960, 148]},
            {"draw": "gradient", "role": "soft", "rect": [0, 402, 960, 138], "to": [0, 0.5], "dir": "down"},
            {"draw": "box", "role": "line", "rect": [0, 392, 960, 2]},
            {"draw": "box", "role": "accentText", "alpha": 0.26, "rect": [0, 392, 960, 2]},
            {"draw": "box", "role": "line", "alpha": 0.6, "rect": [0, 398, 960, 1.5]},
        ]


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
    out |= screens.dress(Kit())[0]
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
    for n, name in enumerate(("window", "window-left", "window-right")):
        out[f"Graphics/Half/直播对话框{n}.png"] = {"art": name, "part": "dialog", "at": screens.LIVE_AT["window"], "window": True}
    for side, name in (("A", "choice-flat"), ("B", "choice-flat-on")):
        out[f"Graphics/Button/直播选择框{side}.png"] = {"art": name, "part": "choice"}
    out |= screens.dress(Kit())[1]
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


def made():
    data = json.loads((HERE / "skin.json").read_text(encoding="utf-8")) | {"art": art(), "images": images()}
    d = data["density"]
    return {
        HERE / "art" / "next.png": triangle(NEXT[2], NEXT[3], "down", d),
        HERE / "art" / "mark-right.png": triangle(7, 12, "right", d),
        HERE / "art" / "mark-left.png": triangle(7, 12, "left", d),
        HERE / "skin.json": (screens.lines(data) + "\n").encode("utf-8"),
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
