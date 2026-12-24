"""선명도 재기용 시험 그림을 구워요. 1 · 2 · 3 · 4배로 굽고 엔진 좌표로는 모두 같은 크기로 놓아요.

    python bake.py <게임 사본 폴더>

무늬는 전부 여기서 그려요(원작 그림 없음). 놓은 자리는 items.json 에 남고 measure.py 가 그대로 읽어요."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

GAME = Path(sys.argv[1])
OUT = GAME / "Asset/mod/probe"
OUT.mkdir(parents=True, exist_ok=True)
FONT = GAME / "Asset/font/malgun.ttf"
TEXT = "가나다 모드 설정 뷁 Illl"
CELL_CHARS = "가나다모드설정뷁Il"
items, fonts = [], []


def save(img, name):
    img.save(OUT / name)
    return f"Asset/mod/probe/{name}"


def lines(w, h, thick, period, horizontal=False):
    a = np.zeros((h, w, 4), np.uint8)
    a[..., 3] = 255
    axis = np.arange(h if horizontal else w) % period < thick
    if horizontal:
        a[axis, :, :3] = 255
    else:
        a[:, axis, :3] = 255
    return Image.fromarray(a)


def add(id_, x, y, w, h, **kw):
    items.append({"id": id_, "x": x, "y": y, "w": w, "h": h, **kw})


for n, d in enumerate((1, 2, 3, 4)):
    x = 20 + n * 230
    s = 1 / d
    # 가장 가는 줄: 구운 그림의 1칸 줄 · 1칸 틈
    add(f"가는세로-{d}배", x, 10, 60, 30, kind="image", scale=s, density=d, period=2 / d,
        path=save(lines(60 * d, 30 * d, 1, 2), f"fine-v-{d}.png"))
    add(f"가는가로-{d}배", x + 70, 10, 60, 30, kind="image", scale=s, density=d, period=2 / d,
        path=save(lines(60 * d, 30 * d, 1, 2, True), f"fine-h-{d}.png"))
    # 엔진 1칸 굵기 줄 · 1칸 틈
    add(f"한칸세로-{d}배", x, 50, 60, 30, kind="image", scale=s, density=d, period=2,
        path=save(lines(60 * d, 30 * d, d, 2 * d), f"unit-v-{d}.png"))
    # 반 칸 어긋난 자리(움직이는 창 · 가운데 맞춤에서 생겨요)
    add(f"한칸세로-반칸밀림-{d}배", x + 70.5, 50, 60, 30, kind="image", scale=s, density=d, period=2,
        path=f"Asset/mod/probe/unit-v-{d}.png")
    # 흑백 한 번 바뀌는 모서리(번지는 폭)
    e = np.zeros((30 * d, 60 * d, 4), np.uint8)
    e[..., 3] = 255
    e[:, 30 * d:, :3] = 255
    add(f"모서리-{d}배", x + 140, 10, 60, 30, kind="image", scale=s, density=d, path=save(Image.fromarray(e), f"edge-{d}.png"))
    # 그림에 구워 넣은 글자
    im = Image.new("RGBA", (200 * d, 26 * d), (255, 255, 255, 0))
    ImageDraw.Draw(im).text((2 * d, 1 * d), TEXT, font=ImageFont.truetype(str(FONT), 16 * d), fill=(255, 255, 255, 255))
    add(f"글자그림16-{d}배", x, 100, 200, 26, kind="image", scale=s, density=d, path=save(im, f"text-{d}.png"))
    # 엔진 글꼴 그리기: 크기를 d 배로 부르고 1/d 로 줄여 놓아요
    for size, y in ((16, 140), (22, 180)):
        add(f"엔진글꼴{size}-{d}배", x, y, 220, size + 12, kind="ttf", text=TEXT, size=size * d, scale=s, density=d)
    # 글자 판: 한 칸이 26 · 52 · 78 · 104
    cell = 26 * d
    f = ImageFont.truetype(str(FONT), 22 * d)
    sheet = Image.new("RGBA", (cell * len(CELL_CHARS), cell), (255, 255, 255, 0))
    dr = ImageDraw.Draw(sheet)
    glyphs = []
    for i, ch in enumerate(CELL_CHARS):
        dr.text((i * cell + d, -3 * d), ch, font=f, fill=(255, 255, 255, 255))
        glyphs.append({"key": ch, "page": 0, "x": i * cell, "y": 0, "width": round(f.getlength(ch)) + d, "height": cell})
    fonts.append({"id": f"b{d}", "glyphs": glyphs, "pages": [save(sheet, f"sheet-{d}.png")]})
    for i, ch in enumerate(CELL_CHARS):
        add(f"글자판-{d}배-{i}", x + sum(g["width"] for g in glyphs[:i]) / d, 225, 26, 26, kind="bitmap", font=f"b{d}", text=ch, size=cell, scale=s, density=d)

# 확대 필터 가리기: 12x12 그림(4칸 바둑판)을 8배로
c = np.zeros((12, 12, 4), np.uint8)
c[..., 3] = 255
yy, xx = np.mgrid[:12, :12]
c[((yy // 4 + xx // 4) % 2) == 1, :3] = 255
add("확대8배", 20, 280, 96, 96, kind="image", scale=8, density=1 / 8, path=save(Image.fromarray(c), "checker.png"))
# 많이 줄이기(8배로 구워 1/8) — 밉맵이 없으면 무늬가 튀어요
add("축소8분의1", 130, 280, 60, 30, kind="image", scale=1 / 8, density=8, period=0.25, path=save(lines(480, 240, 1, 2), "fine-v-8.png"))
# 반투명 묶음 · 잘라 내기 · 투명 그림 안의 2배 · 4배 그림
for n, d in enumerate((2, 4)):
    for m, (name, wrap) in enumerate((("반투명", {"opacity": 0.8}), ("자르기", {"clip": True}), ("효과판", {"show": True}))):
        add(f"{name}묶음-{d}배", 230 + n * 240 + m * 80, 280, 60, 30, kind="image", scale=1 / d, density=d, period=2 / d,
            path=f"Asset/mod/probe/fine-v-{d}.png", wrap={"w": 60, "h": 30, **wrap})
# 엔진이 직접 그리는 네모(그림 아님) — 1칸 줄 30개
for i in range(15):
    add(f"네모줄-{i}", 230 + i * 2, 330, 1, 30, kind="box", rgb=[255, 255, 255])
# 엔진 글꼴 그리기에서 글꼴 이름을 바꿀 수 있는지(모양이 달라지면 바뀐 것) · 글자 꾸밈 값 1 · 2
for i, name in enumerate(("微软雅黑", "font/cambria.ttc", "cambria", "Cambria", "Fusion Pixel monospaced", "없는 글꼴")):
    add(f"글꼴이름-{name}", 20 + i % 3 * 230, 380 + i // 3 * 34, 220, 30, kind="ttf", text="가나 Rag 123", size=88, scale=0.25, density=4, font=name)
for st in (1, 2, 3):
    add(f"글자꾸밈-{st}", 20 + (st - 1) * 230, 460, 220, 34, kind="ttf", text="가나다 모드", size=88, scale=0.25, density=4, style=st)
    add(f"글자꾸밈1배-{st}", 20 + (st - 1) * 230, 495, 220, 34, kind="ttf", text="가나다 모드", size=22, scale=1, density=1, style=st)

skip = sys.argv[2:]  # 이름이 이 말로 시작하는 것은 빼요
items = [i for i in items if not i["id"].startswith(tuple(skip))] if skip else items
(OUT / "items.json").write_text(json.dumps({"items": items, "fonts": fonts}, ensure_ascii=False), encoding="utf-8")
print(len(items), "개를 놓아요")
