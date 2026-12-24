"""눈 편한 판 · 밤 판 · 주사 · 지전 금빛 · 이끼 초록. 원작 그림의 모양은 두고 색만 바꿔요.

꽃무늬 판(`build_skins.py` 의 셋)은 창을 새로 그리지만, 여기는 원작 그림을 읽어
**넓은 붉은 면만** 어둡게 하고 선 · 아이콘 · 눈 그림의 붉음은 남겨요. 붉은 면 위 검정 글자는 밝은 글자로 뒤집어요.
색은 `ingame/settings.py` 의 `palettes()` 한 곳에서만 받아요(`ingame/palettes.json` · 주사 · 지전 · 이끼는 거기서 다시 `look/look.json`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

_MODS_ROOT = str(Path(__file__).resolve().parent.parent)
if _MODS_ROOT not in sys.path:
    sys.path.insert(0, _MODS_ROOT)

from ingame import settings  # noqa: E402

CALM_THEMES = settings.calm_themes()
CALM_SCHEMA_VERSION = 4
LOOK_SCHEMA_VERSION = 1  # `look.json` 색을 받는 판만의 만드는 법. 바꿔도 눈 편한 판 · 밤 판은 다시 안 만들어요

# 배경 그림의 잔 격자무늬를 누그러뜨리는 세기: (흐림 px, 흰 점 밝기 배율). 창의 「부드럽게 · 더 부드럽게」 와 같은 두 벌이에요
DOT_LEVELS: dict[str, tuple[float, float]] = {"eyeease": (0.7, 0.78), "night": (1.0, 0.62)}
DOT_PREFIXES = ("Graphics/Background/1/", "Graphics/Background/2/")
DOT_MIN_NOISE = 0.03  # 이웃 화소 밝기가 크게 다른 자리가 이보다 적으면 건드리지 않아요

# 원작 그림의 색을 누르는 정도: (꽃 · 머리 그림의 밝기, 포럼 바탕의 밝기 위 끝)
ART_LEVELS: dict[str, tuple[float, float]] = {"eyeease": (0.86, 48.0)}
ART_LEVEL_NIGHT = (0.55, 34.0)
ART_LEVEL_LOOK = (0.82, 40.0)  # 주사 · 지전 금빛 · 이끼 초록

# 안쪽에 가는 줄을 한 번 더 긋는 칸(팔레트의 `rule`). 족보의 쌍줄이에요
RULE_PATHS = {
    *(f"Graphics/Half/{n}{i}.png" for n, count in (("对话框", 4), ("直播对话框", 3)) for i in range(count)),
    "Graphics/UI/对话框.png", "Graphics/UI/姓名框.png",
    *(f"Graphics/Button/{n}{s}.png" for n in ("选项框", "选项框2", "短选项框", "直播选择框") for s in "AB"),
}

# 화면 위아래 검은 띠는 게임의 검은 바탕과 이어져야 해서 원작 그대로 둬요. 눈 초상과 흰 단추도 그대로예요
KEEP_ORIGINAL = {
    "Graphics/Half/背景框.png", "Graphics/Background/背景框.png", "Graphics/Half/下背景框.png",
    "Graphics/Half/背景框下.png", "Graphics/Half/边框.png", "Graphics/Background/1/边框.png",
    "Graphics/Half/鬼王立绘/对话框.png", "Graphics/Button/大.png", "Graphics/Button/小.png",
    "Graphics/Button/出千B.png", "Graphics/Button/番外按钮A.png", "Graphics/Button/番外按钮B.png",
    "Graphics/Button/商城_一键领取2.png", "Graphics/Button/商城_一键领取2-移入.png",
    "Graphics/Button/怪谈返回A.png", "Graphics/Button/怪谈返回B.png",
    "Graphics/UI/上一页-未点击.png", "Graphics/UI/上一页-点击.png", "Graphics/UI/下一页-未点击.png",
    "Graphics/UI/下一页-点击.png", "Graphics/UI/减号-未点击.png", "Graphics/UI/减号-点击.png",
    "Graphics/UI/加号-未点击.png", "Graphics/UI/加号-点击.png", "Graphics/UI/商城_花.png",
}

# 꽃무늬 판에는 없지만 붉은 면이 넓거나 붉은 글자가 어두운 화면들
EXTRA_PATHS = (
    "Graphics/Half/私聊/私聊.png",
    "Graphics/Half/我的头像遮挡.png",
    "Graphics/Button/上.png", "Graphics/Button/下.png", "Graphics/Button/档案按钮.png",
    "Graphics/Button/档案左翻页.png", "Graphics/Button/档案右翻页.png",
    "Graphics/Button/商城左翻页.png", "Graphics/Button/商城右翻页.png",
    "Graphics/Button/成就左翻页.png", "Graphics/Button/成就右翻页.png",
    "Graphics/Button/图鉴左翻页.png", "Graphics/Button/图鉴右翻页.png",
    "Graphics/Button/设置选中A.png", "Graphics/Button/设置选中B.png",
    *(f"Graphics/Other/{n}.png" for n in (
        "特典", "登录", "字色", "字色2", "密码错误", "拼符咒提示", "拼音输入提示",
        "提示51", "提示52", "暂不可用", "注册提示", "禁止存档", "请登录", "头像详情",
    )),
)

# 설정 판 위에 얹히는 검정 그림. 판이 어두워지니 밝은 글자색으로 뒤집어요
BLACK_ON_PANEL = {
    "Graphics/Button/设置返回.png", "Graphics/Button/返回标题.png", "Graphics/Half/我知道了.png",
    "Graphics/Button/设置选中A.png", "Graphics/Button/设置选中B.png",
    "Graphics/UI/滚动条A.png", "Graphics/UI/滚动条B.png",
}

# 남은 시간 표시: 채운 동그라미가 어두운 화면에서 보여야 하니 면으로 어둡게 하지 않아요
NO_FILL = {"Graphics/Other/限时条A.png", "Graphics/Other/限时条B.png"}

# 화면의 1/4 을 넘는 붉은 면(설정 판)은 어두운 붉음도 넓어서, 붉은 기를 뺀 바탕으로 바꾸고 테두리만 붉게 남겨요
WIDE_AREA = 960 * 540 // 4

# 바탕 전체가 밝은 네모인 단추(글자가 가장자리에 닿아 모양만으로는 못 가려요)
FULL_BOX = {"Graphics/Button/菜单返回.png"}

# 메뉴 · 포럼 홈의 꽃 캐릭터(A 는 평소, B 는 글자가 함께 나오는 마우스를 올린 그림)
LOOK_FLOWERS = {f"Graphics/Button/档案返回{s}.png" for s in "AB"}  # `look.json` 색을 받는 판만 이것도 꽃으로 칠해요
FLOWERS = {f"Graphics/Button/{n}小花{s}.png" for n in ("菜单", "首页") for s in "AB"}

# 눈 · 입 그림이 놓인 자리(x0, y0, x1, y1). 원작의 붉은 그림을 그대로 남겨요
ART_RECTS = {
    "Graphics/Half/我的界面.png": (260, 170, 690, 360),
    "Graphics/Half/我的界面2.png": (260, 170, 690, 360),
    "Graphics/Other/登录.png": (398, 330, 552, 400),
    "Graphics/UI/商品A.png": (0, 0, 171, 92),
    "Graphics/UI/商品B.png": (0, 0, 171, 92),
}

# `look.json` 색을 받는 판에서만 더 짚어 주는 자리. 붉은 자리까지 스킨 색으로 바꾸다 보니 잘못 나뉜 데가 눈에 띄어요
LOOK_RECTS: dict[str, dict[str, Any]] = {
    "Graphics/Other/登录.png": {"art_rect": (400, 295, 556, 360)},
    "Graphics/UI/回顾.png": {"art_rect": (165, 180, 239, 440), "no_art": (239, 0, 253, 540)},  # 틀에 가린 왼쪽 꽃의 얼굴 · 틀
    "Graphics/Half/直播边框.png": {"boxes": ((799, 4, 840, 34), (845, 4, 886, 34), (892, 4, 933, 34)), "no_art": (795, 0, 960, 37)},  # 창 단추 셋
}

# 붉은 글자가 붉은 테두리에 닿아 있는 제목 칸(x0, y0, x1, y1). 이 안은 전부 글자, 바깥은 전부 선이에요
TITLE_RECTS = {"Graphics/UI/档案.png": (749, 39, 917, 81)}


def _palette(theme: str) -> dict[str, Any]:
    for p in settings.palettes()["palettes"]:
        if p["id"] == theme:
            return p
    raise ValueError(f"palettes.json 에 없는 판이에요: {theme}")


def calm_colors(theme: str, group: str = "colors") -> dict[str, np.ndarray]:
    return {k: np.array([int(v[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float32) for k, v in _palette(theme)[group].items()}


def eye_colors(theme: str) -> dict[str, np.ndarray]:
    """눈알에 쓸 색(`eye_tint.py`). 넓은 면이라 강조 단추의 가라앉은 색을 써요. 단추가 밝은 판(지전 · 이끼)은 `eye` 를 따로 적어요."""
    c = calm_colors(theme)
    return {"accent": c["eye"] if "eye" in c else calm_colors(theme, "modal")["primaryBg"], "ink": c["inkBg"], "ground": c["inkBg"], "mark": c["accentText"]}


def _smooth(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / max(1e-6, hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _soft(mask: np.ndarray, sigma: float = 0.7) -> np.ndarray:
    return cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sigma)


def _mix(base: np.ndarray, color: np.ndarray, w: np.ndarray) -> np.ndarray:
    w = np.clip(w, 0.0, 1.0)[:, :, None]
    return base * (1.0 - w) + color * w


def _components(mask: np.ndarray):
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return n, lab, st


def _fill_small_holes(mask: np.ndarray, max_hole: int) -> np.ndarray:
    m = mask.astype(np.uint8)
    contours, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is not None:
        for c, h in zip(contours, hier[0]):
            if h[3] >= 0 and cv2.contourArea(c) <= max_hole:
                cv2.drawContours(m, [c], -1, 1, thickness=cv2.FILLED)
    return m > 0


def _open(mask: np.ndarray, k: int) -> np.ndarray:
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((k, k), np.uint8)) > 0


def _bridge(near: np.ndarray, p: "_Parts") -> np.ndarray:
    """글자가 빽빽해 「넓은 순흑」을 못 찾은 사이도 양옆이 바탕이면 바탕이에요. 안 이으면 검은 네모가 남아요. 꽃 · 눈 그림은 빼요."""
    k = 81
    pad = cv2.copyMakeBorder(near.astype(np.uint8), 0, 0, k, k, cv2.BORDER_CONSTANT, value=0)
    closed = cv2.morphologyEx(pad, cv2.MORPH_CLOSE, np.ones((1, k), np.uint8))[:, k:-k] > 0
    art = cv2.dilate((p.art | p.drawing).astype(np.uint8), np.ones((31, 31), np.uint8)) > 0
    return near | (closed & ~art)


class _Parts:
    """그림 한 장을 붉은 면 · 붉은 선/글자 · 밝은 네모 · 꽃 그림으로 나눈 결과."""

    def __init__(self, rgba: np.ndarray, max_hole: int = 1500, find_box: bool = True, find_fill: bool = True,
                 full_box: bool = False, art_rect: tuple[int, int, int, int] | None = None,
                 title_rect: tuple[int, int, int, int] | None = None, no_art: tuple[int, int, int, int] | None = None,
                 boxes: tuple[tuple[int, int, int, int], ...] = ()) -> None:
        r, g, b, a = (rgba[:, :, i] for i in range(4))
        self.luma = 0.299 * r + 0.587 * g + 0.114 * b
        vis = a > 60
        self.red_w = np.clip((r - np.maximum(g, b) * 1.3) / 45.0, 0.0, 1.0) * _smooth(r, 26.0, 60.0)
        chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        pale = (self.luma > 130.0) & (chroma < 70.0) & vis

        # 밝은 덩어리: 네모(단추 바탕)와 그림(꽃 · 화살표)을 나눠요. 작은 것은 글자예요
        shape = r.shape
        self.box = np.zeros(shape, bool)
        self.art = np.zeros(shape, bool)
        self.quiet = np.zeros(shape, bool)  # 꽃 아래 줄기 · 잎이 놓이는 자리. 검은 선을 글자로 보지 않아요
        thick = cv2.distanceTransform(pale.astype(np.uint8), cv2.DIST_L2, 3)
        closed = cv2.morphologyEx(pale.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for c in contours:
            area = cv2.contourArea(c)
            x, y, w, h = cv2.boundingRect(c)
            if area < 240 or min(w, h) < 12 or thick[y : y + h, x : x + w].max() < 5.5:
                continue
            blob = np.zeros(shape, np.uint8)
            cv2.drawContours(blob, [c], -1, 1, thickness=cv2.FILLED)
            if not find_box and w > 200:
                continue  # 포럼 아래의 밝은 띠는 바탕이에요
            cover = float(pale[y : y + h, x : x + w].mean())
            edges = pale[[y, y + h - 1], x : x + w].mean() + pale[y : y + h, [x, x + w - 1]].mean()
            if w > 24 and (area / float(w * h) > 0.88 or (cover > 0.45 and edges > 1.3)):
                if find_box:
                    self.box[y : y + h, x : x + w] = True
                continue
            self.art |= cv2.dilate(blob, np.ones((7, 7), np.uint8)) > 0
            if area > 1500:
                self.quiet[y + int(h * 0.75) : y + int(h * (1.5 if find_box else 1.4)), max(0, x - w // 6) : x + int(w * 1.25)] = True
        if full_box:
            self.box[:] = vis
        for x0, y0, x1, y1 in boxes:
            self.box[y0:y1, x0:x1] = True
        if no_art:
            x0, y0, x1, y1 = no_art
            self.art[y0:y1, x0:x1] = False
        self.art &= ~self.box

        self.drawing = drawing = np.zeros(shape, bool)
        if art_rect:
            x0, y0, x1, y1 = art_rect
            drawing[y0:y1, x0:x1] = True
        red = (self.red_w > 0.45) & vis & ~self.art & ~drawing
        if not find_box:
            red[:230, :120] = False  # 포럼 왼쪽 위 붓글씨 로고는 면이 아니라 글자예요
        # 포럼 탭은 글자 획이 검은 테두리에 닿아 면이 갈라져요. 획 너비만큼 이어 붙여요
        join = np.ones((3, 3) if find_box else (3, 7), np.uint8)
        filled = _fill_small_holes(cv2.morphologyEx(red.astype(np.uint8), cv2.MORPH_CLOSE, join), max_hole)
        solid = _open(filled & vis & ~self.box, 13 if find_box else 9)
        n, lab, st = _components(solid if find_fill else np.zeros(shape, bool))
        self.regions: list[np.ndarray] = []
        self.region = np.zeros(shape, bool)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < (600 if find_box else 220):
                continue
            comp = lab == i
            if red[comp].mean() < 0.45:
                continue
            # 열림 연산이 깎은 모서리를 되찾아요
            comp = (cv2.dilate(comp.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0) & (red | comp) & ~self.region
            if not find_box and comp.sum() < 3000:
                ys, xs = np.nonzero(comp)
                rect = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
                if comp[rect].mean() > 0.6:
                    comp[rect] = True
            self.regions.append(comp)
            self.region |= comp

        # 면이 아닌 붉음: 긴 것은 선, 짧은 것은 글자
        thin = (self.red_w > 0.3) & vis & ~self.region & ~self.art & ~self.box
        n, lab, st = _components(cv2.dilate(thin.astype(np.uint8), np.ones((2, 2), np.uint8)))
        long = np.maximum(st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT]) >= 130
        # 붉은 면에 붙은 자투리(모서리 · 테두리)도 글자가 아니라 선이에요
        touching = np.unique(lab[cv2.dilate(self.region.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0])
        long[touching] = True
        long[0] = False
        self.line = long[lab]
        if not find_box:
            self.line[:245, :130] |= thin[:245, :130]  # 로고는 획마다 길이가 달라도 한 색으로
        self.leaf = thin & (self.quiet | drawing)
        for i in range(1, n):
            if max(st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT]) >= 130:
                self.line |= lab == i
        if title_rect:
            x0, y0, x1, y1 = title_rect
            self.line = thin.copy()
            self.line[y0:y1, x0:x1] = False


def _tinted(art: np.ndarray, red_w: np.ndarray, col: dict[str, np.ndarray]) -> np.ndarray:
    return _mix(art, col["tint"], red_w) if "tint" in col else art


def recolor_panel(img: Image.Image, col: dict[str, np.ndarray], *, button: bool = False, invert_black: bool = False,
                  find_fill: bool = True, base_fn=None, **parts) -> Image.Image:
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, a = rgba[:, :, 0], rgba[:, :, 3]
    p = _Parts(rgba, find_box=base_fn is None, find_fill=find_fill, **parts)
    ink, text, accent, line = col["inkBg"], col["dialogText"], col["accentText"], col["line"]

    # 바탕: 넓은 순흑은 먹색, 흰 글자는 따뜻한 흰색
    if base_fn is not None:
        out = base_fn(rgba, p)
    else:
        out = rgba[:, :, :3].copy()
        if "tint" in col:  # 어두운 자리에 남는 원작의 붉은 기를 먼저 빼요. 안 빼면 초록 판 바탕이 갈색이 돼요
            out = np.where(((p.luma < 70.0) & ~p.art)[:, :, None], p.luma[:, :, None], out)
        black = _open((p.luma < 26.0) & (a > 200) & (p.red_w < 0.3), 15)
        # 글자 사이의 좁은 틈까지 같이 올려야 글자 둘레에 네모 얼룩이 안 생겨요
        near = _bridge(cv2.dilate(black.astype(np.uint8), np.ones((61, 61), np.uint8)) > 0, p)
        lifted = ink + out * (255.0 - ink) / 255.0
        out = np.where((near & (a > 200) & (p.luma < 70.0) & ~p.art & ~p.region)[:, :, None], lifted, out)
        white = _smooth(p.luma, 70.0, 135.0) * (1.0 - p.red_w) * ~(p.art | p.box)
        out = _mix(out, text, white)
    if invert_black:
        dark = (1.0 - _smooth(p.luma, 40.0, 110.0)) * (1.0 - p.red_w)
        out = _mix(out, text, dark)

    # 선과 글자. 원작에서 어둡던 만큼 바탕 쪽으로 섞여 있으니 붉은 정도로 되살려요
    thin_w = p.red_w * ~p.region * ~p.art * ~p.box * ~p.leaf
    line_m = _soft(p.line, 0.6)
    out = _mix(out, line, thin_w * _smooth(r, 30.0, 95.0) * line_m)
    out = _mix(out, accent, thin_w * _smooth(r, 28.0, 100.0) * (1.0 - line_m))

    # 붉은 면
    for comp in p.regions:
        core = comp & (p.red_w > 0.5)
        if not core.any():
            continue
        fill_r = float(np.median(r[core]))
        area = int(comp.sum())
        fill = col["pickBg"] if (button or area < 14000) else col["dialogBg"]
        if area > WIDE_AREA:
            fill = col["paperBg"]
        shade = 0.82 + 0.18 * np.clip(r / fill_r, 0.0, 1.25)
        body = fill * shade[:, :, None]
        inner = _soft(cv2.erode(comp.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, 0.6)
        dark_text = (1.0 - _smooth(r, fill_r * 0.18, fill_r * 0.72)) * inner
        bright = _smooth(r, fill_r + 34.0, fill_r + 80.0) * (p.red_w > 0.4)
        if fill_r < 150.0 and float((bright[comp] > 0.5).mean()) > 0.02:
            dark_text = dark_text * 0.0  # 밝은 붉은 글자가 든 탭: 어두운 점은 글자가 아니라 무늬예요
        body = _mix(body, ink * 0.4, dark_text * p.quiet)
        body = _mix(body, col["pickText"] if button else text, dark_text * ~p.quiet)
        body = _mix(body, accent, bright)
        body = _mix(body, text, _smooth(p.luma, 90.0, 170.0) * (1.0 - p.red_w))
        # 붉음은 가장자리 선으로 남겨요
        k = 5 if area > 20000 else 3
        rim = comp & ~(cv2.erode(comp.astype(np.uint8), np.ones((k, k), np.uint8), borderValue=1) > 0)
        rim &= p.red_w > 0.35
        body = _mix(body, line, _soft(rim, 0.5) * 0.9)
        m = _soft(comp, 0.45)
        out = _mix(out, body, np.where(comp, 1.0, m * p.red_w))

    # 밝은 네모 단추 → 어두운 단추 + 밝은 글자
    if p.box.any():
        box_l = float(np.median(p.luma[p.box]))
        t = np.clip((box_l - p.luma) / max(1.0, box_l * 0.55), 0.0, 1.0)
        body = _mix(np.broadcast_to(col["pickBg"], out.shape), col["pickText"], t)
        out = _mix(out, body, np.where(p.box, 1.0, 0.0))
    # 꽃은 원작 색 그대로 밝기만 낮춰요. `tint` 가 있는 판은 붉은 자리도 그 색으로 바꿔요
    keep = p.art | (p.leaf & ~p.region)
    if keep.any():
        out = _mix(out, _tinted(rgba[:, :, :3] * col["dim"], p.red_w, col), _soft(keep, 0.8) * keep)

    return Image.fromarray(np.dstack([np.clip(out, 0, 255), a]).round().astype(np.uint8), mode="RGBA")


def recolor_flower(img: Image.Image, col: dict[str, np.ndarray], accent: np.ndarray) -> Image.Image:
    """꽃 캐릭터: 얼굴과 잎의 붉은색만 스킨 색으로. 옆 · 위의 글자는 다른 단추와 같게 칠해요."""
    out = np.array(recolor_panel(img, col, button=True), dtype=np.float32)
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    p = _Parts(rgba)
    ys, xs = np.nonzero(p.art)
    if len(ys):
        here = (slice(ys.min(), None), slice(xs.min(), None))  # 꽃잎부터 오른쪽 아래 끝까지. 글자는 이 바깥이에요
        flower = _mix(rgba[:, :, :3] * col["dim"], accent, p.red_w)
        out[here][:, :, :3] = flower[here]
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), mode="RGBA")


def _forum_base(col: dict[str, np.ndarray]):
    cap = float(col["cap"])

    def fn(rgba: np.ndarray, p: _Parts) -> np.ndarray:
        rgb = cv2.GaussianBlur(rgba[:, :, :3], (0, 0), 0.8)
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        gray = luma[:, :, None]
        half = gray + (rgb - gray) * 0.5  # 청록 채도 절반
        squeezed = cap * (1.0 - np.exp(-luma / cap)) / np.maximum(luma, 1.0)
        out = half * squeezed[:, :, None]
        out = np.maximum(out, col["inkBg"] * 0.55)
        return out

    return fn


def recolor_post(img: Image.Image, col: dict[str, np.ndarray]) -> Image.Image:
    """게시글 제목 줄: 왼쪽 머리 그림은 붉게 남기고 글자만 밝혀요."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = (rgba[:, :, i] for i in range(4))
    red_w = np.clip((r - np.maximum(g, b) * 1.6) / 45.0, 0.0, 1.0)
    out = np.broadcast_to(col["dialogText"], rgba[:, :, :3].shape).copy()
    out = _mix(out, col["accentText"], red_w)
    badge = np.zeros(r.shape, np.float32)
    badge[:, :100] = 1.0
    out = _mix(out, _tinted(rgba[:, :, :3] * col["dim"], red_w, col), badge)
    # 「생방송」 표처럼 글자가 든 붉은 상자는 단추처럼 다뤄요
    p = _Parts(rgba)
    tag = p.region & (badge < 0.5)
    if tag.any():
        panel = np.array(recolor_panel(img, col, button=True), dtype=np.float32)[:, :, :3]
        out = np.where(cv2.dilate(tag.astype(np.uint8), np.ones((3, 3), np.uint8))[:, :, None] > 0, panel, out)
    return Image.fromarray(np.dstack([np.clip(out, 0, 255), a]).round().astype(np.uint8), mode="RGBA")


def neighbor_noise(gray: np.ndarray, step: float = 40.0) -> float:
    """잔무늬: 바로 옆 · 아래 화소와 밝기가 step 넘게 다른 자리의 비율."""
    g = gray.astype(np.float32)
    dx = np.abs(np.diff(g, axis=1))[:-1, :]
    dy = np.abs(np.diff(g, axis=0))[:, :-1]
    return float((np.maximum(dx, dy) > step).mean())


def soften_dots(img: Image.Image, theme: str) -> Image.Image | None:
    """망점 배경을 살짝 흐리고 흰 점을 낮춰요. 망점이 거의 없는 그림은 None 이에요."""
    rgb = np.array(img.convert("RGB"), dtype=np.float32)
    if neighbor_noise(cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2GRAY)) < DOT_MIN_NOISE:
        return None
    sigma, white = DOT_LEVELS[theme]
    out = cv2.GaussianBlur(rgb, (0, 0), sigma)
    luma = (out @ np.array([0.299, 0.587, 0.114], dtype=np.float32)) / 255.0
    out *= (1.0 - (1.0 - white) * _smooth(luma, 0.15, 1.0))[:, :, None]
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), mode="RGB")


def dot_paths(map_paths: set[str], theme: str) -> list[str]:
    """배경 사본을 만드는 판은 창의 「부드럽게 · 더 부드럽게」 가 쓰는 둘뿐이에요. 나머지 판의 배경은 원작 그대로예요."""
    if theme not in DOT_LEVELS:
        return []
    return sorted(p for p in map_paths if p.startswith(DOT_PREFIXES) and p.lower().endswith(".jpg"))


def cache_stamp(theme: str) -> str:
    """색이나 만드는 법이 바뀌면 달라지는 값. 캐시를 다시 만들지 정해요."""
    colors = {k: v.tolist() for k, v in sorted(calm_colors(theme).items())}
    stamp = f"{CALM_SCHEMA_VERSION}|{DOT_LEVELS.get(theme)}|{json.dumps(colors)}"
    p = _palette(theme)
    if "look" not in p and not p.get("rule"):
        return stamp
    # 자리 표와 세기를 고쳐도 그림을 다시 만들어요
    made = (ART_LEVEL_LOOK, LOOK_RECTS, sorted(LOOK_FLOWERS), sorted(RULE_PATHS), eye_colors(theme)["accent"].tolist())
    return f"{stamp}|{LOOK_SCHEMA_VERSION}|{bool(p.get('rule'))}|{made}"


def target_paths(base_targets: list[str], map_paths: set[str]) -> list[str]:
    names = {p for p in base_targets if p not in KEEP_ORIGINAL} | {p for p in EXTRA_PATHS if p in map_paths}
    return sorted(names)


def draw_rule(img: Image.Image, original: Image.Image, color: np.ndarray) -> Image.Image:
    """대화 창 · 이름표 · 선택지의 붉던 면마다 테두리 안쪽에 가는 줄을 한 번 더 그어요(족보의 쌍줄). 면을 따라가서 붓으로 그은 모양에도 맞아요."""
    out = np.array(img.convert("RGBA"), dtype=np.float32)
    for comp in _Parts(np.array(original.convert("RGBA"), dtype=np.float32)).regions:
        ys, xs = np.nonzero(comp)
        if not len(ys):  # 옆 덩어리에 다 먹힌 조각
            continue
        w, h = int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1
        if w < h * 2 or h < 24:  # 머리 그림 뒤 원판과 자투리에는 안 그어요
            continue
        face = cv2.medianBlur(_fill_small_holes(comp, 400).astype(np.uint8), 5)
        # 화면 아래로 이어지는 대화 창은 아래에 테두리가 없어요. 줄도 아래로 그냥 흘려보내요
        runs_off = ys.max() == comp.shape[0] - 1 and ys.min() > 0
        if runs_off:
            # 창에 붙은 이름표 · 머리 그림 자리는 메워요. 그 밑으로 휘어 내려온 줄은 세 줄 대사의 첫 줄에 닿아요
            tops = np.where(comp.any(axis=0), comp.argmax(axis=0), comp.shape[0])
            edge = int(np.median(tops[tops < comp.shape[0]]))
            covered = (tops > edge + 12) & (tops < comp.shape[0])
            covered = np.convolve(covered, np.ones(37), "same") > 0  # 이름표의 검은 테까지
            face[edge:, covered & (np.arange(len(covered)) >= xs.min()) & (np.arange(len(covered)) <= xs.max())] = 1
        pad = cv2.copyMakeBorder(face, 1, 0, 1, 1, cv2.BORDER_CONSTANT, value=0)
        pad = cv2.copyMakeBorder(pad, 0, 12, 0, 0, cv2.BORDER_REPLICATE if runs_off else cv2.BORDER_CONSTANT, value=0)
        inside = cv2.distanceTransform(pad, cv2.DIST_L2, 5)[1 : 1 + comp.shape[0], 1:-1]
        depth = 7.0 if h > 70 else 5.5
        out[:, :, :3] = _mix(out[:, :, :3], color, np.clip(1.3 - np.abs(inside - depth), 0.0, 1.0) * comp * 0.6)
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), mode="RGBA")


def render_calm_asset(lpath: str, img: Image.Image, theme: str) -> Image.Image:
    out = _render(lpath, img, theme)
    return draw_rule(out, img, calm_colors(theme)["pair"]) if lpath in RULE_PATHS and _palette(theme).get("rule") else out


def _render(lpath: str, img: Image.Image, theme: str) -> Image.Image:
    col = calm_colors(theme)
    from_look = "look" in _palette(theme)
    levels = ART_LEVEL_LOOK if from_look else ART_LEVELS.get(theme, ART_LEVEL_NIGHT)
    col["dim"], col["cap"] = (np.float32(v) for v in levels)
    if from_look:
        col["tint"] = eye_colors(theme)["accent"]
    if lpath.startswith("Graphics/Background/论坛主页") or lpath == "Graphics/Half/帖子界面.png":
        return recolor_panel(img, col, button=True, base_fn=_forum_base(col))
    if lpath == "Graphics/UI/气泡.png":
        # 쪽지 말풍선은 게임이 세로로 잡아 늘려요. 테두리를 그으면 두꺼워져서 한 색으로만 칠해요
        rgba = np.array(img.convert("RGBA"))
        rgba[:, :, :3] = col["paperBg"].astype(np.uint8)
        return Image.fromarray(rgba, mode="RGBA")
    if lpath.startswith("Graphics/Other/帖子/"):
        return recolor_post(img, col)
    if lpath in FLOWERS or (from_look and lpath in LOOK_FLOWERS):
        return recolor_flower(img, col, eye_colors(theme)["accent"])
    is_button = lpath.startswith("Graphics/Button/") or lpath in ("Graphics/UI/已购.png", "Graphics/UI/未上.png")
    rects = {"art_rect": ART_RECTS.get(lpath), "title_rect": TITLE_RECTS.get(lpath), **(LOOK_RECTS.get(lpath, {}) if from_look else {})}
    return recolor_panel(img, col, button=is_button, invert_black=lpath in BLACK_ON_PANEL,
                         find_fill=lpath not in NO_FILL, full_box=lpath in FULL_BOX, **rects)
