"""눈 편한 판이 화면을 얼마나 바꾸는지 재요. 원작 그림을 읽어 화면을 흉내 내 맞춰 보고 숫자와 견본을 만들어요.

    python -B mods/skins/measure_comfort.py --out <폴더>

나온 견본에는 원작 그림이 들어 있어요. 저장소 밖 폴더에만 두고 올리지 않아요.
화면은 게임이 아니라 그림을 겹쳐 만든 것이라 자리가 실제와 조금 달라요.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ko_patch  # noqa: E402
from skins import build_skins as bs  # noqa: E402
from skins import calm_skins  # noqa: E402

DEFAULT_STEAM = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")
LUMA = np.array([0.2126, 0.7152, 0.0722])


def linear(a: np.ndarray) -> np.ndarray:
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def measure(img: Image.Image) -> dict[str, float]:
    """밝기 = 평균 상대 휘도, 붉음 = 붉은 색상이고 채도 45% 이상인 화소, 쨍함 = 그중 밝고 채도 90% 이상, 잔무늬 = 이웃과 밝기가 크게 다른 자리(모두 %)."""
    a = np.asarray(img.convert("RGB"), dtype=np.float64) / 255.0
    mx, mn = a.max(2), a.min(2)
    d = np.maximum(mx - mn, 1e-6)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    hue = np.where(mx == a[..., 0], (60 * ((a[..., 1] - a[..., 2]) / d)) % 360, 180.0)
    red = ((hue < 20) | (hue > 340)) & (mx > 0.15)
    return {
        "밝기": 100 * float((linear(a) @ LUMA).mean()),
        "붉음": 100 * float((red & (sat >= 0.45)).mean()),
        "쨍한 붉음": 100 * float((red & (sat >= 0.9) & (mx > 0.45)).mean()),
        "잔무늬": 100 * calm_skins.neighbor_noise(np.asarray(img.convert("L"))),
    }


def contrast(c1, c2) -> float:
    y = sorted((float(linear(np.asarray(c, dtype=np.float64) / 255.0) @ LUMA) for c in (c1, c2)), reverse=True)
    return (y[0] + 0.05) / (y[1] + 0.05)


class Assets:
    def __init__(self, touqi: Path, steam: Path, cache: Path) -> None:
        self.pack = bs._import_pack_module(touqi)
        self.dirs = bs._resolve_pack_search_dirs(touqi, steam, Path(__file__).resolve().parent.parent)
        fm, _, me = bs._load_index_and_map_multi(self.pack, self.dirs)
        self.by_url = {e.url: e for e in fm}
        self.by_path = {m.path: m for m in me}
        self.ko_dir = bs._resolve_ko_img_dir(touqi)
        self.ko = json.loads((self.ko_dir / "manifest.json").read_text(encoding="utf-8"))
        self.skin = {t: bs.build_skin_overrides(t, touqi, steam, cache) for t in calm_skins.CALM_THEMES}

    def get(self, name: str, theme: str) -> Image.Image:
        path = f"Graphics/{name}"
        done = self.skin.get(theme, {}).get(path)
        if done:
            return Image.open(done).convert("RGBA")
        if path in self.ko and (self.ko_dir / self.ko[path]).is_file():
            return Image.open(self.ko_dir / self.ko[path]).convert("RGBA")
        entry = self.by_url[self.pack.shareres_url(self.by_path[path].hash_str)]
        return Image.open(io.BytesIO(bs._read_entry_bytes_multi(self.pack, entry, self.dirs))).convert("RGBA")


# 화면 = 그림 (이름, x, y) 를 아래부터 겹친 것. 글은 ("글", x, y, 크기, 원작 색). 자리는 실게임 사진에서 옮겼어요
TITLE = [("Other/封面/1.jpg", 0, 0)]
NOTE = TITLE + [("Half/贴心提示.png", 0, 0)]
MENU_BUTTONS = [("存档", 67, 20), ("读档", 310, 50), ("回顾", 573, 33), ("资料", 40, 138), ("设置", 295, 153), ("特典", 53, 233), ("商城", 306, 250)]
SCREENS: dict[str, list[tuple]] = {
    "설정": NOTE + [("UI/设置.png", 0, 0)]
    + [(f"UI/滚动条{k}.png", 222, y) for y in (80, 178, 275) for k in "A"]
    + [("Button/设置选中A.png", 600, 60), ("Button/设置选中B.png", 600, 125), ("Button/设置选中B.png", 600, 225), ("Button/设置选中A.png", 600, 290),
       ("Button/设置返回.png", 730, 64), ("Button/返回标题.png", 682, 170)],
    "메뉴": NOTE + [("Other/菜单.png", 0, 0)] + [(f"Button/菜单{n}A.png", x + 22, y + 100) for n, x, y in MENU_BUTTONS]
    + [("Button/操作说明A.png", 575, 235), ("Button/退出1.png", 590, 345), ("Button/菜单返回.png", 800, 60)],
    "상점": TITLE + [("UI/商城.png", 0, 0), ("UI/商品A.png", 350, 140), ("Button/商城返回.png", 864, 30)],
    "포럼": [("Background/论坛主页.jpg", 0, 0), ("Other/帖子/0/1/1-1.png", 0, 262), ("Other/帖子/0/1/1-2.png", 0, 336), ("Other/帖子/0/1/1-3.png", 0, 410)],
    "글 읽기": [("Half/帖子界面.png", 0, 0), ("UI/气泡.png", 60, 60, 840, 330),
             ("긴 글을 읽는 화면을 흉내 낸 줄이에요.", 80, 90, 26, (192, 192, 192)), ("눈이 편한지 대비를 재요.", 80, 132, 26, (192, 192, 192))],
    "쪽지": [("Half/私聊/私聊.png", 0, 0), ("UI/气泡.png", 340, 90, 540, 96), ("UI/气泡.png", 340, 230, 540, 80),
           ("쪽지 본문을 흉내 낸 줄이에요.", 356, 104, 24, (192, 192, 192)), ("답장도 같은 색이에요.", 356, 246, 24, (192, 192, 192))],
    "대화": [("Background/2/私塾.jpg", 0, 0), ("Half/对话框1.png", 0, 360),
           ("대화 창 본문을 흉내 낸 줄이에요.", 160, 415, 26, (192, 192, 192)), ("두 번째 줄이에요.", 160, 457, 26, (192, 192, 192))],
}


def font(size: int):
    for name in ("NanumGothic.ttf", "malgun.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def compose(assets: Assets, screen: str, theme: str, desat: float = 0, red: float = 0) -> Image.Image:
    text = calm_skins.calm_colors(theme)["dialogText"] if theme in calm_skins.CALM_THEMES else None
    out = Image.new("RGBA", (960, 540), (0, 0, 0, 255))
    for item in SCREENS[screen]:
        if len(item) == 5 and isinstance(item[4], tuple):
            color = tuple(int(v) for v in text) if text is not None else item[4]
            ImageDraw.Draw(out).text(item[1:3], item[0], font=font(item[3]), fill=color)
            continue
        im = assets.get(item[0], theme)
        if theme == "original" and item[0].startswith("Background/"):
            im = toned(im, desat, 0)
        elif theme == "original" and "对话框" in item[0]:
            im = toned(im, 0, red)
        if len(item) == 5:
            im = im.resize(item[3:5])
        layer = Image.new("RGBA", out.size)
        layer.paste(im, item[1:3])
        out = Image.alpha_composite(out, layer)
    return out.convert("RGB")


def toned(img: Image.Image, desat: float, red: float) -> Image.Image:
    """그림에 거는 색조(runtime/57-skin-tone.js 와 엔진 hue.cmgl 의 셈). 배경은 채도, 붉은 창은 밝기를 낮춰요."""
    a = np.asarray(img.convert("RGBA"), dtype=np.float64).copy()
    gray = (a[..., :3] @ np.array([0.3086, 0.6094, 0.0820]))[..., None]
    a[..., :3] = (a[..., :3] + (gray - a[..., :3]) * desat) * (1.0 - red)
    return Image.fromarray(a.round().astype(np.uint8), "RGBA")


def flash_jump(img: Image.Image, strength: float) -> float:
    """흰 번쩍임 첫 순간에 화면 평균 휘도가 뛰는 폭(%p)."""
    a = np.asarray(img, dtype=np.float64) / 255.0
    return 100 * float((linear(a + (1.0 - a) * strength) @ LUMA).mean() - (linear(a) @ LUMA).mean())


def filtered(img: Image.Image, *, dim: float = 0, warm: float = 0) -> Image.Image:
    """화면 전체에 덮는 색 판(runtime/55-overlay.js 와 같은 셈)."""
    a = np.asarray(img, dtype=np.float64) / 255.0
    a = a * (1.0 - warm) + np.array([150, 100, 20]) / 255.0 * warm
    return Image.fromarray((np.clip(a * (1.0 - dim), 0, 1) * 255).round().astype(np.uint8))


# 글자와 바탕의 대비를 재는 자리: (화면, 이름, 상자). 상자 안에서 가장 흔한 색을 바탕, 가장 멀리 있는 색 무리를 글자로 봐요
TEXT_SPOTS = [
    ("메뉴", "메뉴 단추 글자", "Button/菜单存档A.png", (60, 10, 150, 60)),
    ("설정", "설정 항목 글자", "UI/设置.png", (50, 60, 145, 110)),
    ("포럼", "포럼 글 제목(붉은 글자)", "Other/帖子/1/1/1/1-1.png", (110, 10, 560, 60)),
    ("포럼", "포럼 탭 글자", "Background/论坛主页.jpg", (290, 210, 380, 238)),
    ("포럼", "포럼 글쓰기 단추", "Background/论坛主页.jpg", (790, 480, 920, 515)),
    ("쪽지", "답장 단추", "Half/私聊/私聊.png", (820, 480, 930, 520)),
    ("안내", "조작 안내 본문", "Half/贴心提示.png", (100, 60, 700, 300)),
]


def spot_contrast(img: Image.Image, box, under=(14, 32, 39)) -> float:
    base = Image.new("RGBA", img.size, (*under, 255))
    a = np.asarray(Image.alpha_composite(base, img.convert("RGBA")).convert("RGB").crop(box), dtype=np.float64)
    px = a.reshape(-1, 3)
    keys, counts = np.unique((px // 12).astype(int), axis=0, return_counts=True)
    top = keys[counts.argmax()]
    bg = px[((px // 12).astype(int) == top).all(1)].mean(0)
    far = np.abs(px - bg).sum(1)
    fg = np.median(px[far >= np.quantile(far, 0.97)], axis=0)
    return contrast(fg, bg)


def main() -> int:
    ap = argparse.ArgumentParser(description="눈 편한 판 전후 재기")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--touqi-dir", type=Path, default=None)
    ap.add_argument("--steam-dir", type=Path, default=DEFAULT_STEAM)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    assets = Assets(args.touqi_dir or ko_patch.discover_touqi_dir(), args.steam_dir, Path(__file__).resolve().parent / "cache")
    looks = ("original", *calm_skins.CALM_THEMES)
    rows: dict[str, dict] = {}
    sheet = Image.new("RGB", (480 * 4, 270 * len(SCREENS)))
    for r, screen in enumerate(SCREENS):
        shots = {t: compose(assets, screen, t) for t in looks}
        shots["filter"] = filtered(compose(assets, screen, "original", desat=0.3, red=0.6), dim=0.15, warm=0.04)
        rows[screen] = {t: measure(im) for t, im in shots.items()}
        for c, im in enumerate(shots.values()):
            sheet.paste(im.resize((480, 270), Image.LANCZOS), (480 * c, 270 * r))
    sheet.save(args.out / "눈-편한-판-전후.png")
    spots = {name: {t: spot_contrast(assets.get(p, t), box) for t in looks} for _, name, p, box in TEXT_SPOTS}
    (args.out / "눈-편한-판-전후.json").write_text(json.dumps({"화면": rows, "대비": spots}, ensure_ascii=False, indent=1), encoding="utf-8")
    scene = compose(assets, "대화", "original")
    print("\n흰 번쩍임 때 평균 휘도가 뛰는 폭(%p): " + " · ".join(f"옅게 {k}% → {flash_jump(scene, 1 - k / 100):.1f}" for k in range(0, 81, 20)))
    for t in (*looks, "filter"):
        v = [r[t]["밝기"] for r in rows.values()]
        print(f"화면 사이 밝기 차(가장 밝은 것 - 어두운 것) {t}: {max(v) - min(v):.1f}%p")
    body = {t: contrast(calm_skins.calm_colors(t)["dialogText"], calm_skins.calm_colors(t)["dialogBg"]) for t in calm_skins.CALM_THEMES}
    print("대화 본문 대비: 원작 " + f"{contrast((192, 192, 192), (117, 0, 0)):.1f} · " + " · ".join(f"{t} {v:.1f}" for t, v in body.items()))
    for key in ("밝기", "붉음", "쨍한 붉음", "잔무늬"):
        print(f"\n| {key} % | 원작 | 눈 편한 판 | 밤 판 | 원작 + 필터 |\n|---|---:|---:|---:|---:|")
        for screen, v in rows.items():
            print(f"| {screen} | " + " | ".join(f"{v[t][key]:.1f}" for t in (*looks, "filter")) + " |")
    print("\n| 대비 | 원작 | 눈 편한 판 | 밤 판 |\n|---|---:|---:|---:|")
    for name, v in spots.items():
        print(f"| {name} | " + " | ".join(f"{v[t]:.1f}" for t in looks) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
