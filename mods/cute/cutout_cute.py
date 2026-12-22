"""귀염 모드팩 스프라이트 누끼 + 카톡 낙서풍 표정 스티커 + 화자 미니 심볼 25종 생성기.

기능:
1. `assets/cute_raw/*.jpg` 전체를 동적으로 탐색해 외부 연결 `#00FF00` 크로마키 누끼 처리
   (흰 스티커 외곽선 100% 보존, 경계 초록 할로 0px) → `assets/cute_cutout/<name>.png` 저장.
2. 게임용 리사이즈 에셋(`cute/cache/sprites/<name>.png`) 자동 생성:
   - `mascot_*.png`: 높이 92px 다운샘플 (비율 유지)
   - `cursor_heart.png`: 30×30 RGBA
   - `petal_sakura.png`: 22×22 RGBA
   - `sparkle_stars.png`: 24×24 RGBA
   - `pop_heart.png`: 22×22 RGBA
   - `sticker_sweatdrop.png`: 24×24 RGBA
3. 카톡/만화 낙서풍 표정 스티커 4종 (`cute/cache/sprites/`, 32×32 RGBA, 4× 슈퍼샘플링 + 흰 스티커 테두리):
   - `sticker_anger.png`, `sticker_question.png`, `sticker_music.png`, `sticker_tear.png`
4. 대화창 화자 이름표용 캐해 미니 심볼 25종 (`cute/cache/symbols/<key>.png`, 24×24 RGBA, 4× 슈퍼샘플링 + 흰 테두리)
   + `cute/cache/symbols/symbol_map.json` (한자 독음 / 중국어 병음 / 원문 / 별칭 화자명 → 심볼 키 매핑).
5. 검수 시트 `cute/qa_cute_assets.png` 생성.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

MODS_ROOT = Path(__file__).resolve().parent.parent
CUTE_DIR = Path(__file__).resolve().parent


sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()

DEFAULT_RAW_DIR = MODS_ROOT / "assets" / "cute_raw"
DEFAULT_CUTOUT_DIR = MODS_ROOT / "assets" / "cute_cutout"
DEFAULT_CACHE_DIR = CUTE_DIR / "cache"
DEFAULT_SPRITES_DIR = DEFAULT_CACHE_DIR / "sprites"
DEFAULT_SYMBOLS_DIR = DEFAULT_CACHE_DIR / "symbols"
DEFAULT_SYMBOL_MAP_PATH = DEFAULT_SYMBOLS_DIR / "symbol_map.json"
DEFAULT_QA_ASSETS_PATH = CUTE_DIR / "qa_cute_assets.png"
DEFAULT_QA_MASCOTS_PATH = CUTE_DIR / "qa_mascots_kaomoji.png"

# 그림 만드는 코드를 고치면 올려요 — 이미 캐시가 있는 사람도 새 그림을 받게 돼요.
SPRITES_VERSION = 2  # 2: 가장자리 여백과 투명 화소 색 정리(2026-12-22)

MASCOT_KINDS: tuple[str, ...] = ("fox", "bunny", "cat")
MASCOT_EXPRESSIONS: tuple[str, ...] = (
    "normal",
    "happy",
    "wink",
    "surprised",
    "shy",
    "love",
)
MASCOT_EXPRESSION_LABELS: dict[str, str] = {
    "normal": "normal (• ω •)",
    "happy": "happy (^ ▽ ^)",
    "wink": "wink (> ω •)",
    "surprised": "surprised (° o °)",
    "shy": "shy (u _ u)",
    "love": "love (♥ ω ♥)",
}

# 고정 정사각 타겟 크기 맵 (mascot_*은 높이 92px 비율 유지)
FIXED_SPRITE_SIZES: dict[str, tuple[int, int]] = {
    "cursor_heart": (30, 30),
    "petal_sakura": (22, 22),
    "sparkle_stars": (24, 24),
    "pop_heart": (22, 22),
    "sticker_sweatdrop": (24, 24),
}
MASCOT_TARGET_HEIGHT = 92

DRAWN_STICKER_NAMES: tuple[str, ...] = (
    "sticker_anger",
    "sticker_question",
    "sticker_music",
    "sticker_tear",
)

SYMBOL_KEYS: tuple[str, ...] = (
    "soju",
    "jache",
    "cheongseong",
    "an_sister",
    "ahn_brother",
    "somo",
    "naeha",
    "nohwe",
    "yujeong",
    "baekryeong",
    "aengaeng",
    "gugu",
    "protagonist",
    "shunzi",
    "fang_suying",
    "jubyeon",
    "di_senior",
    "sasa",
    "beibei",
    "wusong",
    "xiaozhi",
    "daimi",
    "bai_wuchang",
    "hei_wuchang",
    "default",
)

SYMBOL_LABELS_KO: dict[str, str] = {
    "soju": "소주(주요성) · 진홍 리본",
    "jache": "자거(자거보소) · 노란 부적/엽전",
    "cheongseong": "유청성/유정등 · 선글라스",
    "an_sister": "속우안(여동생) · 체리/리본",
    "ahn_brother": "속우안(오빠) · 반창고",
    "somo": "소모/모 의사 · 보라 버섯",
    "naeha": "내하 · 까만 고양이",
    "nohwe": "회운청/노회/당두 · 오색 채편",
    "yujeong": "유정평(유정) · 초록 새싹",
    "baekryeong": "백령/백 감독 · 노란 필름",
    "aengaeng": "앵앵(시조영) · 생일초/별",
    "gugu": "구구(구생유행) · 보라 번개/별",
    "protagonist": "주인공(이우정/나) · 붉은 리본 하트",
    "shunzi": "순자(부순) · 분홍 꽃",
    "fang_suying": "방숙영 · 회중시계",
    "jubyeon": "편집장(소남풍) · 청록 옥구슬",
    "di_senior": "적 선배/디 선배(적홍하) · 빨간 홍화꽃",
    "sasa": "사사 · 하얀 여우귀",
    "beibei": "베베(패봉릉) · 민트 헤드폰",
    "wusong": "무송 · 빨간 공",
    "xiaozhi": "소지 · 분홍 사탕",
    "daimi": "대미/데이미 · 초승달+별",
    "bai_wuchang": "백무상 · 흰 도장",
    "hei_wuchang": "흑무상 · 까만 도장",
    "default": "기본 · 핑크 리본 하트",
}

INK = (44, 28, 36, 255)
WHITE = (255, 255, 255, 255)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        Path("C:/Windows/Fonts/malgunbd.ttf"),
        Path("C:/Windows/Fonts/malgun.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ):
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# 1. 외부 연결 #00FF00 크로마키 누끼 (흰 스티커 외곽선 100% 보존 + 초록 할로 0px)
# ---------------------------------------------------------------------------


def chroma_cutout_sticker_rgba(rgb: np.ndarray) -> np.ndarray:
    """외부 연결 `#00FF00` 크로마키 누끼 + 흰 스티커 테두리 100% 보존 + 초록 할로 0px."""
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError(f"RGB 이미지 형식이 아닙니다: {rgb.shape}")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    r = rgb[:, :, 0].astype(np.float32)
    g = rgb[:, :, 1].astype(np.float32)
    b = rgb[:, :, 2].astype(np.float32)
    hue = hsv[:, :, 0]
    sat = hsv[:, :, 1]

    max_rb = np.maximum(r, b)
    avg_rb = 0.5 * (r + b)
    g_excess = g - max_rb
    g_over_avg = g - avg_rb

    # 1) 순수 형광 네온 그린 후보 (4변 테두리 4-연결 flood-fill: 외부 연결 배경만 제거)
    neon_cand = (g > 135.0) & (g_excess > 45.0) & (hue >= 40) & (hue <= 80) & (sat > 85)
    _, labels = cv2.connectedComponents(neon_cand.astype(np.uint8), connectivity=4)
    border_labels = (
        set(np.unique(labels[0, :]).tolist())
        | set(np.unique(labels[-1, :]).tolist())
        | set(np.unique(labels[:, 0]).tolist())
        | set(np.unique(labels[:, -1]).tolist())
    )
    border_labels.discard(0)
    bg_mask = np.isin(labels, list(border_labels))

    # 대각선 1px JPEG 아티팩트 정리
    bg_dil1 = cv2.dilate(bg_mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    bg_mask |= (
        bg_dil1
        & (~bg_mask)
        & (g > 140.0)
        & (g_excess > 38.0)
        & (hue >= 38)
        & (hue <= 82)
        & (sat > 75)
    )

    fg_u8 = (~bg_mask).astype(np.uint8)
    dist_to_bg = cv2.distanceTransform(fg_u8, cv2.DIST_L2, 5)

    # 2) 경계 1~2.6px 알파 매팅 (순백/미색 스티커 테두리는 g_over_avg≈0이므로 α=255 완전 보존)
    alpha = np.where(bg_mask, 0.0, 255.0).astype(np.float32)
    edge_zone = (~bg_mask) & (dist_to_bg <= 2.6)
    green_edge = edge_zone & (g_over_avg > 6.0) & (hue >= 34) & (hue <= 86)

    est_alpha_f = np.clip(1.0 - (g_over_avg - 5.0) / 70.0, 0.0, 1.0)
    alpha = np.where(green_edge, 255.0 * est_alpha_f, alpha)

    alpha_aa = cv2.GaussianBlur(alpha, (3, 3), sigmaX=0.48)
    aa_zone = (dist_to_bg > 0.0) & (dist_to_bg <= 1.45)
    alpha = np.where(aa_zone, np.minimum(alpha, alpha_aa), alpha)
    alpha = np.where(bg_mask | (alpha < 8.0), 0.0, alpha)

    # 3) 경계 3.6px 그린 스필 제거 + 반투명 흰 테두리 색상 복원 (defringe)
    r_out = r.copy()
    g_out = g.copy()
    b_out = b.copy()

    spill_zone = (dist_to_bg <= 3.6) & (alpha > 0.0)
    semi_sticker = spill_zone & (alpha < 250.0) & (g_over_avg > 4.0)
    if np.any(semi_sticker):
        a_norm = np.clip(alpha / 255.0, 0.18, 1.0)
        r_rec = np.clip(r / a_norm, r, 252.0)
        b_rec = np.clip(b / a_norm, b, 248.0)
        g_rec = np.clip(0.5 * (r_rec + b_rec), 0.0, 252.0)
        r_out = np.where(semi_sticker, r_rec, r_out)
        b_out = np.where(semi_sticker, b_rec, b_out)
        g_out = np.where(semi_sticker, g_rec, g_out)

    avg_rb_out = 0.5 * (r_out + b_out)
    g_out = np.where(spill_zone & (g_out > avg_rb_out), avg_rb_out, g_out)

    zero_a = alpha <= 0.0
    r_out[zero_a] = 0.0
    g_out[zero_a] = 0.0
    b_out[zero_a] = 0.0

    return np.stack(
        [
            np.clip(np.rint(r_out), 0, 255).astype(np.uint8),
            np.clip(np.rint(g_out), 0, 255).astype(np.uint8),
            np.clip(np.rint(b_out), 0, 255).astype(np.uint8),
            np.clip(np.rint(alpha), 0, 255).astype(np.uint8),
        ],
        axis=-1,
    )


def tight_crop_rgba(rgba: np.ndarray, pad: int = 2) -> np.ndarray:
    ys, xs = np.where(rgba[:, :, 3] > 8)
    if len(ys) == 0:
        raise ValueError("누끼 결과에 불투명 픽셀이 없습니다.")
    h, w = rgba.shape[:2]
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    return rgba[y0:y1, x0:x1].copy()


SPRITE_SAFE_MARGIN = 1  # 스프라이트 캔버스 4변에 남기는 완전 투명 여백(px)


def _clean_transparent_rgb(img: Image.Image) -> Image.Image:
    """완전 투명 화소의 RGB 를 가장 가까운 불투명 화소 색으로 채웁니다(가장자리 색 번짐 채우기).

    예전에는 투명 화소의 RGB 를 (0,0,0) 으로 비웠는데, 그러면 게임이 스프라이트를 확대·회전하며
    이웃 화소와 섞을 때(직선 알파 쌍선형 보간) 밝은 스티커 테두리에 검은 실선이 비칩니다.
    알파는 1 도 건드리지 않으므로 실루엣은 그대로입니다.
    """
    arr = np.array(img.convert("RGBA"))
    alpha = arr[:, :, 3]
    known = alpha > 0
    if not np.any(known) or np.all(known):
        return Image.fromarray(arr, mode="RGBA")
    # 가장 가까운 불투명 화소의 좌표 맵(거리 변환 라벨)으로 색을 끌어옵니다.
    _, labels = cv2.distanceTransformWithLabels(
        (~known).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
    )
    ys, xs = np.nonzero(known)
    # DIST_LABEL_PIXEL 라벨은 0 화소(=known)를 행 우선 순서로 1부터 매깁니다.
    src_y = ys[labels - 1]
    src_x = xs[labels - 1]
    fill = ~known
    arr[fill, 0] = arr[src_y[fill], src_x[fill], 0]
    arr[fill, 1] = arr[src_y[fill], src_x[fill], 1]
    arr[fill, 2] = arr[src_y[fill], src_x[fill], 2]
    return Image.fromarray(arr, mode="RGBA")


def _fit_into_box(img: Image.Image, target_w: int, target_h: int, margin: int = SPRITE_SAFE_MARGIN) -> Image.Image:
    """비율을 유지하며 (target_w, target_h) RGBA 캔버스 중앙에 깔끔하게 배치합니다.

    캔버스 4변에 `margin` px 투명 여백을 남깁니다. 그림이 캔버스 끝에 닿아 있으면 스티커 테두리의
    안티에일리어싱이 잘려 직선으로 끊기고, 회전·확대될 때 가장자리 화소가 줄무늬로 늘어집니다.
    """
    src = img.convert("RGBA")
    sw, sh = src.size
    inner_w = max(1, target_w - 2 * margin)
    inner_h = max(1, target_h - 2 * margin)
    scale = min(inner_w / max(1, sw), inner_h / max(1, sh))
    nw = max(1, int(round(sw * scale)))
    nh = max(1, int(round(sh * scale)))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    canvas.alpha_composite(resized, ((target_w - nw) // 2, (target_h - nh) // 2))
    return _clean_transparent_rgb(canvas)


def _resize_to_height(img: Image.Image, target_h: int, margin: int = SPRITE_SAFE_MARGIN) -> Image.Image:
    """비율을 유지하며 목표 높이로 LANCZOS 다운샘플합니다(4변 `margin` px 투명 여백 포함)."""
    src = img.convert("RGBA")
    sw, sh = src.size
    inner_h = max(1, int(round(target_h)) - 2 * margin)
    scale = inner_h / max(1, sh)
    nw = max(1, int(round(sw * scale)))
    resized = src.resize((nw, inner_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (nw + 2 * margin, inner_h + 2 * margin), (0, 0, 0, 0))
    canvas.alpha_composite(resized, (margin, margin))
    return _clean_transparent_rgb(canvas)


def process_raw_cutouts(
    raw_dir: Path = DEFAULT_RAW_DIR,
    cutout_dir: Path = DEFAULT_CUTOUT_DIR,
    sprites_dir: Path = DEFAULT_SPRITES_DIR,
    force: bool = False,
) -> dict[str, dict[str, Path]]:
    """`assets/cute_raw/*.jpg` 전체를 동적 누끼 처리 + 게임용 리사이즈 스프라이트 생성."""
    cutout_dir.mkdir(parents=True, exist_ok=True)
    sprites_dir.mkdir(parents=True, exist_ok=True)

    raw_files = sorted(
        [p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")]
    )
    if not raw_files:
        raise FileNotFoundError(f"원본 귀염 이미지(*.jpg)가 없습니다: {raw_dir}")

    cutout_map: dict[str, Path] = {}
    sprite_map: dict[str, Path] = {}

    for raw_path in raw_files:
        stem = raw_path.stem
        out_cutout = cutout_dir / f"{stem}.png"
        need_cut = (
            force
            or (not out_cutout.is_file())
            or (out_cutout.stat().st_mtime < raw_path.stat().st_mtime)
        )
        if need_cut:
            with Image.open(raw_path) as raw_im:
                rgb = np.array(raw_im.convert("RGB"))
            rgba = chroma_cutout_sticker_rgba(rgb)
            cropped = tight_crop_rgba(rgba, pad=2)
            cut_img = Image.fromarray(cropped, mode="RGBA")
            cut_img.save(out_cutout, format="PNG", optimize=True)
        else:
            with Image.open(out_cutout) as cim:
                cut_img = cim.convert("RGBA")
        cutout_map[stem] = out_cutout

        # 게임용 리사이즈 스프라이트 생성
        out_sprite = sprites_dir / f"{stem}.png"
        need_sp = (
            force
            or (not out_sprite.is_file())
            or (out_sprite.stat().st_mtime < out_cutout.stat().st_mtime)
        )
        if need_sp:
            if stem in FIXED_SPRITE_SIZES:
                tw, th = FIXED_SPRITE_SIZES[stem]
                sp_img = _fit_into_box(cut_img, tw, th)
            elif stem.startswith("mascot_"):
                sp_img = _resize_to_height(cut_img, MASCOT_TARGET_HEIGHT)
            else:
                sp_img = _fit_into_box(cut_img, 32, 32)
            sp_img.save(out_sprite, format="PNG", optimize=True)
        sprite_map[stem] = out_sprite

    return {"cutouts": cutout_map, "sprites": sprite_map}


# ---------------------------------------------------------------------------
# 2. 4× 슈퍼샘플링 + 흰 스티커 테두리 낙서풍 렌더링 헬퍼
# ---------------------------------------------------------------------------


def _add_white_sticker_border(img_hi: Image.Image, border_px: int) -> Image.Image:
    """4× 고해상도 RGBA 도형 바깥에 매끄러운 순백 스티커 외곽선을 합성합니다."""
    arr = np.array(img_hi.convert("RGBA"))
    alpha = arr[:, :, 3]
    fg = (alpha > 40).astype(np.uint8)
    if not np.any(fg):
        return img_hi
    inv = (1 - fg).astype(np.uint8)
    dist_out = cv2.distanceTransform(inv, cv2.DIST_L2, 5)
    # 부드러운 1.5px 안티앨리어싱 경계로 원형 스티커 테두리 생성
    border_alpha = np.clip((border_px + 0.8 - dist_out) / 1.6, 0.0, 1.0)
    border_u8 = np.clip(np.rint(border_alpha * 255.0), 0, 255).astype(np.uint8)

    sticker_bg = np.zeros_like(arr)
    sticker_bg[:, :, 0] = 255
    sticker_bg[:, :, 1] = 255
    sticker_bg[:, :, 2] = 255
    sticker_bg[:, :, 3] = border_u8

    bg_im = Image.fromarray(sticker_bg, mode="RGBA")
    bg_im.alpha_composite(img_hi)
    return bg_im


def _render_doodle_icon(
    target_size: int,
    draw_fn: Callable[[ImageDraw.ImageDraw, int], None],
    supersample: int = 4,
    border_px: int = 7,
) -> Image.Image:
    """4× 슈퍼샘플링으로 굵은 검은 낙서선 + 순백 스티커 외곽선 아이콘을 렌더링합니다."""
    hi = target_size * supersample
    canvas = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw_fn(draw, hi)
    with_border = _add_white_sticker_border(canvas, border_px=border_px)
    # 흰 테두리까지 더한 그림이 캔버스 끝에 닿으면(예: 물음표 스티커 위·아래) 테두리가 잘려 나가므로,
    # 넘칠 때만 비율을 지켜 살짝 줄여 4변 여백 SPRITE_SAFE_MARGIN px 안에 가운데 맞춤합니다.
    b_alpha = np.array(with_border)[:, :, 3]
    ys, xs = np.where(b_alpha > 8)
    safe = SPRITE_SAFE_MARGIN * supersample
    if len(xs) and (xs.min() < safe or ys.min() < safe or xs.max() >= hi - safe or ys.max() >= hi - safe):
        # 흐린 테두리 끝자락까지 포함하도록 2px 넉넉히 잘라 옵니다.
        x0, y0 = max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2)
        x1, y1 = min(hi, int(xs.max()) + 3), min(hi, int(ys.max()) + 3)
        part = with_border.crop((x0, y0, x1, y1))
        inner = hi - 2 * safe
        scale = min(1.0, inner / float(part.width), inner / float(part.height))
        nw, nh = max(1, int(round(part.width * scale))), max(1, int(round(part.height * scale)))
        part = part.resize((nw, nh), Image.Resampling.LANCZOS)
        with_border = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        with_border.alpha_composite(part, ((hi - nw) // 2, (hi - nh) // 2))
    down = with_border.resize((target_size, target_size), Image.Resampling.LANCZOS)
    return _clean_transparent_rgb(down)


def _star4_poly(cx: float, cy: float, r_outer: float, r_inner: float) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(8):
        ang = -math.pi / 2 + i * (math.pi / 4)
        rad = r_outer if (i % 2 == 0) else r_inner
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    return pts


def _star5_poly(cx: float, cy: float, r_outer: float, r_inner: float) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(10):
        ang = -math.pi / 2 + i * (math.pi / 5)
        rad = r_outer if (i % 2 == 0) else r_inner
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    return pts


def _heart_poly(cx: float, cy: float, scale: float, n: int = 40) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(n):
        t = 2.0 * math.pi * i / n
        x = 16.0 * (math.sin(t) ** 3)
        y = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * scale / 16.0, cy + y * scale / 16.0))
    return pts


def _draw_thick_polyline(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    fill: tuple[int, int, int, int],
    width: int,
) -> None:
    draw.line(pts, fill=fill, width=width, joint="curve")
    r = width / 2.0
    for x, y in pts:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


# ---------------------------------------------------------------------------
# 3. 표정 스티커 추가 4종 (32×32 RGBA, 4× 슈퍼샘플링 128×128 → 32×32)
# ---------------------------------------------------------------------------


def _draw_sticker_anger(draw: ImageDraw.ImageDraw, s: int) -> None:
    """귀여운 핑크/빨강 빠직 💢 낙서 마크 (4개 L자 곡선 뿔)."""
    cx, cy = s * 0.50, s * 0.50
    fill_col = (255, 92, 126, 255)
    hi_col = (255, 178, 198, 255)
    # 4사분면 안쪽을 향해 휘어진 L자 코너 4개
    arms = [
        [(cx - 34, cy - 12), (cx - 14, cy - 14), (cx - 12, cy - 34)],  # 좌상
        [(cx + 12, cy - 34), (cx + 14, cy - 14), (cx + 34, cy - 12)],  # 우상
        [(cx + 34, cy + 12), (cx + 14, cy + 14), (cx + 12, cy + 34)],  # 우하
        [(cx - 12, cy + 34), (cx - 14, cy + 14), (cx - 34, cy + 12)],  # 좌하
    ]
    # 바깥 검은 굵은 윤곽선
    for pts in arms:
        _draw_thick_polyline(draw, pts, INK, width=22)
    # 안쪽 선명한 로즈레드 채움
    for pts in arms:
        _draw_thick_polyline(draw, pts, fill_col, width=12)
    # 하이라이트 작은 점
    for dx, dy in ((-16, -16), (16, -16), (16, 16), (-16, 16)):
        draw.ellipse([cx + dx - 3, cy + dy - 3, cx + dx + 3, cy + dy + 3], fill=hi_col)


def _draw_sticker_question(draw: ImageDraw.ImageDraw, s: int) -> None:
    """귀여운 파스텔 보라/노랑 '?' 낙서 물음표."""
    # 물음표 곡선 포인트 (살짝 갸우뚱한 카톡 이모티콘 느낌)
    hook_pts: list[tuple[float, float]] = [
        (41, 43),
        (43, 30),
        (54, 21),
        (69, 20),
        (84, 27),
        (89, 41),
        (83, 55),
        (69, 64),
        (64, 72),
        (64, 80),
    ]
    dot_c = (64, 102)
    # 검은 외곽선
    _draw_thick_polyline(draw, hook_pts, INK, width=25)
    draw.ellipse([dot_c[0] - 13, dot_c[1] - 13, dot_c[0] + 13, dot_c[1] + 13], fill=INK)
    # 파스텔 보라 본체
    _draw_thick_polyline(draw, hook_pts, (186, 134, 252, 255), width=15)
    # 파스텔 노랑 점
    draw.ellipse([dot_c[0] - 8, dot_c[1] - 8, dot_c[0] + 8, dot_c[1] + 8], fill=(255, 224, 112, 255))
    # 반짝 하이라이트
    draw.ellipse([54, 23, 66, 31], fill=(242, 228, 255, 255))
    draw.ellipse([59, 96, 65, 102], fill=(255, 248, 210, 255))


def _draw_sticker_music(draw: ImageDraw.ImageDraw, s: int) -> None:
    """귀여운 핑크 '♪' 낙서 음표 + 작은 반짝이."""
    head = (50, 92)
    stem_top = (67, 26)
    flag_pts = [(67, 26), (86, 33), (96, 48), (88, 60)]
    pink = (255, 116, 174, 255)
    pink_hi = (255, 202, 228, 255)

    # 검은 외곽선
    draw.ellipse([head[0] - 25, head[1] - 19, head[0] + 25, head[1] + 19], fill=INK)
    _draw_thick_polyline(draw, [(67, 88), stem_top], INK, width=19)
    _draw_thick_polyline(draw, flag_pts, INK, width=20)
    # 핑크 채움
    draw.ellipse([head[0] - 18, head[1] - 12, head[0] + 18, head[1] + 12], fill=pink)
    _draw_thick_polyline(draw, [(67, 88), stem_top], pink, width=10)
    _draw_thick_polyline(draw, flag_pts, pink, width=11)
    # 광택
    draw.ellipse([head[0] - 11, head[1] - 8, head[0] - 1, head[1] - 1], fill=pink_hi)
    # 작은 노란 반짝별
    star = _star4_poly(29, 36, 12, 4.5)
    draw.polygon(star, fill=(255, 226, 118, 255), outline=INK, width=4)


def _draw_drop(draw: ImageDraw.ImageDraw, cx: float, cy: float, rx: float, ry: float, tilt_deg: float) -> None:
    """기울어진 반짝 하늘색 눈물방울 1개."""
    pts_local: list[tuple[float, float]] = []
    # 위가 뾰족하고 아래가 동그란 물방울 매개변수 곡선
    for i in range(36):
        t = 2.0 * math.pi * i / 36
        # t=0 -> top tip, t=pi -> bottom
        x = math.sin(t) * (0.52 + 0.48 * (1.0 - math.cos(t)) * 0.5) * rx
        y = -math.cos(t) * ry
        # 살짝 뾰족하게
        if y < 0:
            x *= (1.0 + 0.45 * (y / ry))
        pts_local.append((x, y))
    rad = math.radians(tilt_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    pts = [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in pts_local]
    # 굵은 잉크 테두리
    draw.polygon(pts, fill=INK)
    # 안쪽 채움 (축소)
    pts_in = [(cx + (x - cx) * 0.78, cy + (y - cy) * 0.80) for x, y in pts]
    draw.polygon(pts_in, fill=(134, 214, 255, 255))
    # 밝은 하늘색 그라데이션 느낌 + 하이라이트 점
    hx = cx - rx * 0.25 * ca - ry * 0.05 * sa
    hy = cy - rx * 0.25 * sa + ry * 0.05 * ca
    draw.ellipse([hx - rx * 0.24, hy - ry * 0.16, hx + rx * 0.24, hy + ry * 0.16], fill=(235, 250, 255, 255))


def _draw_sticker_tear(draw: ImageDraw.ImageDraw, s: int) -> None:
    """반짝이는 하늘색 작은 눈물방울 2개 (`💦` 느낌)."""
    _draw_drop(draw, 46, 56, rx=22, ry=32, tilt_deg=-18)
    _draw_drop(draw, 85, 76, rx=17, ry=25, tilt_deg=14)


STICKER_DRAWERS: dict[str, Callable[[ImageDraw.ImageDraw, int], None]] = {
    "sticker_anger": _draw_sticker_anger,
    "sticker_question": _draw_sticker_question,
    "sticker_music": _draw_sticker_music,
    "sticker_tear": _draw_sticker_tear,
}


def build_drawn_stickers(
    sprites_dir: Path = DEFAULT_SPRITES_DIR,
    force: bool = False,
) -> dict[str, Path]:
    """표정 스티커 추가 4종 (32×32 RGBA)을 4× 슈퍼샘플링으로 생성합니다."""
    sprites_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for name, fn in STICKER_DRAWERS.items():
        p = sprites_dir / f"{name}.png"
        if force or not p.is_file():
            img = _render_doodle_icon(32, fn, supersample=4, border_px=9)
            img.save(p, format="PNG", optimize=True)
        out[name] = p
    return out


# ---------------------------------------------------------------------------
# 4. 대화창 화자 이름표용 캐해 미니 심볼 25종 (24×24 RGBA, 4×=96×96 → 24×24)
# ---------------------------------------------------------------------------


def _sym_soju(d: ImageDraw.ImageDraw, s: int) -> None:
    """소주: 진홍 리본."""
    red = (214, 48, 72, 255)
    hi = (252, 134, 152, 255)
    # 리본 꼬리
    d.polygon([(44, 52), (24, 78), (38, 78), (48, 58)], fill=red, outline=INK, width=5)
    d.polygon([(52, 52), (72, 78), (58, 78), (48, 58)], fill=red, outline=INK, width=5)
    # 좌우 리본 날개
    d.polygon([(46, 46), (16, 26), (14, 58), (46, 50)], fill=red, outline=INK, width=6)
    d.polygon([(50, 46), (80, 26), (82, 58), (50, 50)], fill=red, outline=INK, width=6)
    d.ellipse([22, 34, 34, 44], fill=hi)
    d.ellipse([62, 34, 74, 44], fill=hi)
    # 중앙 매듭(금색 장식)
    d.ellipse([38, 38, 58, 58], fill=(248, 198, 86, 255), outline=INK, width=6)


def _sym_jache(d: ImageDraw.ImageDraw, s: int) -> None:
    """자거: 노란 부적 + 빨간 주사 문양."""
    d.rounded_rectangle([24, 12, 72, 84], radius=7, fill=(252, 214, 92, 255), outline=INK, width=6)
    # 안쪽 빨간 테두리선 & 부적 획
    d.rectangle([32, 20, 64, 76], outline=(210, 48, 54, 255), width=3)
    _draw_thick_polyline(d, [(48, 25), (48, 70)], (210, 48, 54, 255), width=5)
    _draw_thick_polyline(d, [(37, 36), (59, 36)], (210, 48, 54, 255), width=5)
    _draw_thick_polyline(d, [(38, 50), (58, 46), (40, 60), (58, 60)], (210, 48, 54, 255), width=4)


def _sym_cheongseong(d: ImageDraw.ImageDraw, s: int) -> None:
    """유청성: 선글라스."""
    frame = (46, 48, 62, 255)
    lens = (30, 34, 48, 255)
    # 다리/브릿지
    d.line([(12, 42), (84, 42)], fill=INK, width=9)
    # 좌우 둥근/사각 렌즈
    d.rounded_rectangle([12, 32, 44, 64], radius=10, fill=lens, outline=INK, width=6)
    d.rounded_rectangle([52, 32, 84, 64], radius=10, fill=lens, outline=INK, width=6)
    d.line([(42, 44), (54, 44)], fill=(210, 218, 232, 255), width=5)
    # 반사 사선
    d.line([(19, 54), (31, 40)], fill=(176, 218, 252, 255), width=5)
    d.line([(59, 54), (71, 40)], fill=(176, 218, 252, 255), width=5)
    _ = frame


def _sym_an_sister(d: ImageDraw.ImageDraw, s: int) -> None:
    """속우안(여동생): 체리 + 잎사귀."""
    # 줄기
    _draw_thick_polyline(d, [(32, 62), (48, 22), (66, 62)], INK, width=9)
    _draw_thick_polyline(d, [(32, 62), (48, 22), (66, 62)], (104, 178, 88, 255), width=4)
    # 잎사귀
    d.polygon([(48, 22), (68, 14), (74, 28), (54, 30)], fill=(112, 206, 108, 255), outline=INK, width=5)
    # 체리 2알
    for cx, cy in ((32, 66), (64, 66)):
        d.ellipse([cx - 18, cy - 18, cx + 18, cy + 18], fill=(236, 56, 94, 255), outline=INK, width=6)
        d.ellipse([cx - 9, cy - 10, cx - 1, cy - 2], fill=(255, 198, 212, 255))


def _sym_ahn_brother(d: ImageDraw.ImageDraw, s: int) -> None:
    """속우안(오빠): 귀여운 사선 반창고 (직사각 둥근 캡)."""
    # 별도 캔버스에 수평 둥근 반창고를 그린 뒤 35도 회전해 깔끔하게 합성
    tmp = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    td.rounded_rectangle([12, 31, 84, 65], radius=16, fill=(248, 214, 174, 255), outline=INK, width=6)
    td.rectangle([37, 35, 59, 61], fill=(255, 242, 224, 255), outline=INK, width=4)
    for px in (23, 30, 66, 73):
        for py in (42, 54):
            td.ellipse([px - 2.2, py - 2.2, px + 2.2, py + 2.2], fill=(168, 118, 84, 255))
    rot = tmp.rotate(34, resample=Image.Resampling.BICUBIC)
    d._image.alpha_composite(rot)


def _sym_somo(d: ImageDraw.ImageDraw, s: int) -> None:
    """소모/모 의사: 보라 버섯."""
    # 기둥
    d.rounded_rectangle([35, 50, 61, 84], radius=9, fill=(250, 242, 232, 255), outline=INK, width=6)
    # 갓 (반원 + 바닥 타원)
    d.pieslice([14, 14, 82, 82], start=180, end=360, fill=(166, 108, 226, 255), outline=INK, width=6)
    d.line([(14, 49), (82, 49)], fill=INK, width=6)
    # 흰 물방울 무늬
    d.ellipse([26, 28, 40, 42], fill=(255, 248, 255, 255))
    d.ellipse([52, 22, 68, 36], fill=(255, 248, 255, 255))
    d.ellipse([62, 38, 72, 46], fill=(255, 248, 255, 255))


def _sym_naeha(d: ImageDraw.ImageDraw, s: int) -> None:
    """내하: 까만 고양이 얼굴 + 노란 눈."""
    cat = (46, 42, 56, 255)
    # 귀
    d.polygon([(20, 44), (20, 14), (42, 32)], fill=cat, outline=INK, width=6)
    d.polygon([(76, 44), (76, 14), (54, 32)], fill=cat, outline=INK, width=6)
    # 얼굴
    d.ellipse([16, 28, 80, 84], fill=cat, outline=INK, width=6)
    # 안쪽 분홍 귀
    d.polygon([(25, 36), (25, 22), (35, 32)], fill=(236, 148, 170, 255))
    d.polygon([(71, 36), (71, 22), (61, 32)], fill=(236, 148, 170, 255))
    # 노란 눈
    d.ellipse([28, 46, 44, 60], fill=(255, 218, 88, 255))
    d.ellipse([52, 46, 68, 60], fill=(255, 218, 88, 255))
    d.ellipse([34, 49, 39, 58], fill=INK)
    d.ellipse([58, 49, 63, 58], fill=INK)
    # 작은 분홍 코
    d.polygon([(45, 62), (51, 62), (48, 67)], fill=(255, 150, 176, 255))


def _sym_nohwe(d: ImageDraw.ImageDraw, s: int) -> None:
    """노회/회운청/당두: 오색 마름모 채편."""
    diamonds = [
        (48, 24, 18, (242, 74, 96, 255)),   # 상: 빨강
        (24, 48, 18, (255, 206, 74, 255)),  # 좌: 노랑
        (72, 48, 18, (74, 204, 172, 255)),  # 우: 청록
        (48, 72, 18, (158, 118, 242, 255)), # 하: 보라
        (48, 48, 16, (255, 140, 186, 255)), # 중앙: 분홍
    ]
    for cx, cy, r, col in diamonds:
        pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
        d.polygon(pts, fill=col, outline=INK, width=5)


def _sym_yujeong(d: ImageDraw.ImageDraw, s: int) -> None:
    """유정평: 초록 새싹."""
    green = (106, 204, 102, 255)
    green_l = (158, 232, 128, 255)
    # 줄기
    _draw_thick_polyline(d, [(48, 82), (48, 46)], INK, width=14)
    _draw_thick_polyline(d, [(48, 82), (48, 46)], (86, 176, 84, 255), width=6)
    # 좌우 잎사귀
    d.polygon([(48, 52), (16, 40), (18, 18), (46, 32)], fill=green, outline=INK, width=6)
    d.polygon([(48, 52), (80, 40), (78, 18), (50, 32)], fill=green_l, outline=INK, width=6)


def _sym_baekryeong(d: ImageDraw.ImageDraw, s: int) -> None:
    """백령/백 감독: 노란 필름 프레임."""
    amber = (248, 194, 72, 255)
    d.rounded_rectangle([14, 22, 82, 74], radius=7, fill=amber, outline=INK, width=6)
    # 내부 필름 창
    d.rectangle([28, 30, 68, 66], fill=(255, 246, 212, 255), outline=INK, width=4)
    # 재생 삼각형
    d.polygon([(42, 38), (60, 48), (42, 58)], fill=(216, 118, 58, 255), outline=INK, width=3)
    # 좌우 필름 구멍
    for py in (29, 44, 59):
        d.rectangle([19, py, 24, py + 7], fill=INK)
        d.rectangle([72, py, 77, py + 7], fill=INK)


def _sym_aengaeng(d: ImageDraw.ImageDraw, s: int) -> None:
    """앵앵(시조영): 작은 생일초 + 불꽃."""
    # 초 본체 (분홍 줄무늬)
    d.rounded_rectangle([35, 42, 61, 84], radius=6, fill=(255, 232, 240, 255), outline=INK, width=6)
    d.line([(39, 54), (57, 48)], fill=(255, 118, 164, 255), width=6)
    d.line([(39, 70), (57, 64)], fill=(255, 118, 164, 255), width=6)
    # 따뜻한 황금 불꽃
    flame = [(48, 12), (62, 30), (58, 42), (38, 42), (34, 30)]
    d.polygon(flame, fill=(255, 188, 66, 255), outline=INK, width=5)
    d.ellipse([43, 26, 53, 38], fill=(255, 248, 192, 255))
    # 옆 작은 별
    d.polygon(_star4_poly(74, 28, 10, 4), fill=(255, 230, 120, 255), outline=INK, width=3)


def _sym_gugu(d: ImageDraw.ImageDraw, s: int) -> None:
    """구구: 보라 별 + 선명한 노란 번개."""
    d.polygon(_star5_poly(48, 48, 37, 17), fill=(172, 118, 248, 255), outline=INK, width=6)
    bolt = [(54, 18), (34, 51), (47, 51), (40, 78), (64, 43), (50, 43)]
    d.polygon(bolt, fill=(255, 230, 84, 255), outline=INK, width=5)


def _sym_protagonist(d: ImageDraw.ImageDraw, s: int) -> None:
    """주인공: 붉은 하트 + 상단 흰/분홍 리본."""
    pts = _heart_poly(48, 56, 30.0)
    d.polygon(pts, fill=(238, 72, 102, 255), outline=INK, width=6)
    d.ellipse([30, 44, 40, 54], fill=(255, 188, 204, 255))
    # 상단 선명한 리본 날개
    d.polygon([(48, 28), (22, 14), (20, 34), (48, 30)], fill=(255, 236, 244, 255), outline=INK, width=5)
    d.polygon([(48, 28), (74, 14), (76, 34), (48, 30)], fill=(255, 236, 244, 255), outline=INK, width=5)
    d.ellipse([41, 21, 55, 35], fill=(255, 198, 92, 255), outline=INK, width=4)


def _sym_shunzi(d: ImageDraw.ImageDraw, s: int) -> None:
    """순자: 분홍 5잎 꽃."""
    cx, cy = 48.0, 48.0
    for i in range(5):
        ang = -math.pi / 2 + i * 2 * math.pi / 5
        px = cx + 21 * math.cos(ang)
        py = cy + 21 * math.sin(ang)
        d.ellipse([px - 16, py - 16, px + 16, py + 16], fill=INK)
    for i in range(5):
        ang = -math.pi / 2 + i * 2 * math.pi / 5
        px = cx + 21 * math.cos(ang)
        py = cy + 21 * math.sin(ang)
        d.ellipse([px - 11, py - 11, px + 11, py + 11], fill=(255, 146, 186, 255))
    d.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(255, 222, 98, 255), outline=INK, width=5)


def _sym_fang_suying(d: ImageDraw.ImageDraw, s: int) -> None:
    """방숙영: 앤티크 회중시계."""
    gold = (238, 192, 92, 255)
    # 위쪽 고리
    d.ellipse([39, 10, 57, 28], outline=INK, width=6)
    d.ellipse([42, 13, 54, 25], outline=gold, width=3)
    # 본체
    d.ellipse([18, 24, 78, 84], fill=gold, outline=INK, width=6)
    d.ellipse([26, 32, 70, 76], fill=(255, 249, 236, 255), outline=INK, width=4)
    # 시침/분침
    d.line([(48, 54), (48, 39)], fill=INK, width=5)
    d.line([(48, 54), (60, 58)], fill=(198, 66, 78, 255), width=5)
    d.ellipse([44, 50, 52, 58], fill=INK)


def _sym_jubyeon(d: ImageDraw.ImageDraw, s: int) -> None:
    """편집장(소남풍): 청록 옥구슬."""
    # 금 장식 캡
    d.rounded_rectangle([38, 12, 58, 26], radius=4, fill=(244, 198, 92, 255), outline=INK, width=5)
    # 청록 옥구슬 본체
    d.ellipse([18, 22, 78, 82], fill=(64, 196, 180, 255), outline=INK, width=6)
    # 내부 은은한 빛 & 하이라이트
    d.ellipse([28, 32, 56, 60], fill=(116, 226, 212, 255))
    d.ellipse([30, 32, 44, 44], fill=(228, 255, 250, 255))


def _sym_di_senior(d: ImageDraw.ImageDraw, s: int) -> None:
    """적 선배/디 선배: 빨간 홍화꽃."""
    cx, cy = 48.0, 48.0
    # 잎사귀 2장
    d.polygon([(20, 68), (12, 54), (32, 54)], fill=(96, 184, 96, 255), outline=INK, width=4)
    d.polygon([(76, 68), (84, 54), (64, 54)], fill=(96, 184, 96, 255), outline=INK, width=4)
    # 6잎 진빨강 꽃
    for i in range(6):
        ang = i * math.pi / 3
        px = cx + 19 * math.cos(ang)
        py = cy + 19 * math.sin(ang)
        d.ellipse([px - 15, py - 15, px + 15, py + 15], fill=INK)
    for i in range(6):
        ang = i * math.pi / 3
        px = cx + 19 * math.cos(ang)
        py = cy + 19 * math.sin(ang)
        d.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(228, 44, 68, 255))
    d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=(255, 212, 86, 255), outline=INK, width=5)


def _sym_sasa(d: ImageDraw.ImageDraw, s: int) -> None:
    """사사: 하얀 여우귀 + 작은 붉은 리본."""
    fur = (248, 246, 252, 255)
    ear_in = (255, 178, 198, 255)
    # 좌우 뾰족한 여우귀
    d.polygon([(16, 68), (22, 16), (48, 50)], fill=fur, outline=INK, width=6)
    d.polygon([(80, 68), (74, 16), (48, 50)], fill=fur, outline=INK, width=6)
    d.polygon([(24, 56), (26, 29), (40, 48)], fill=ear_in)
    d.polygon([(72, 56), (70, 29), (56, 48)], fill=ear_in)
    # 볼록 정수리 + 작은 빨강 리본
    d.arc([20, 44, 76, 86], start=190, end=350, fill=INK, width=6)
    d.ellipse([24, 48, 72, 80], fill=fur, outline=INK, width=6)
    d.polygon([(48, 56), (34, 48), (34, 64)], fill=(236, 72, 98, 255), outline=INK, width=4)
    d.polygon([(48, 56), (62, 48), (62, 64)], fill=(236, 72, 98, 255), outline=INK, width=4)
    d.ellipse([43, 51, 53, 61], fill=(255, 212, 96, 255), outline=INK, width=3)


def _sym_beibei(d: ImageDraw.ImageDraw, s: int) -> None:
    """베베(패봉릉): 민트 헤드폰."""
    mint = (114, 224, 206, 255)
    # 헤드밴드 아치
    d.arc([16, 16, 80, 82], start=180, end=360, fill=INK, width=16)
    d.arc([19, 19, 77, 79], start=180, end=360, fill=mint, width=7)
    # 좌우 이어컵
    d.rounded_rectangle([12, 46, 32, 78], radius=9, fill=mint, outline=INK, width=6)
    d.rounded_rectangle([64, 46, 84, 78], radius=9, fill=mint, outline=INK, width=6)
    # 작은 분홍 음표 점 포인트
    d.ellipse([43, 50, 55, 62], fill=(255, 134, 182, 255), outline=INK, width=4)
    d.line([(53, 55), (53, 36), (62, 39)], fill=INK, width=4)


def _sym_wusong(d: ImageDraw.ImageDraw, s: int) -> None:
    """무송: 빨간 공."""
    d.ellipse([16, 16, 80, 80], fill=(232, 54, 68, 255), outline=INK, width=6)
    # 노란/흰 서커스 별 문양
    d.polygon(_star5_poly(48, 50, 17, 7), fill=(255, 232, 132, 255), outline=INK, width=3)
    d.ellipse([27, 26, 39, 36], fill=(255, 194, 202, 255))


def _sym_xiaozhi(d: ImageDraw.ImageDraw, s: int) -> None:
    """소지: 분홍 사탕."""
    pink = (255, 136, 186, 255)
    # 양쪽 포장지 꼬리
    d.polygon([(30, 48), (12, 30), (14, 66)], fill=(255, 190, 218, 255), outline=INK, width=6)
    d.polygon([(66, 48), (84, 30), (82, 66)], fill=(255, 190, 218, 255), outline=INK, width=6)
    # 사탕 알맹이
    d.ellipse([24, 24, 72, 72], fill=pink, outline=INK, width=6)
    # 줄무늬 + 광택
    d.arc([32, 32, 64, 64], start=210, end=330, fill=(255, 240, 248, 255), width=6)
    d.arc([32, 36, 64, 68], start=30, end=150, fill=(234, 86, 144, 255), width=5)


def _sym_daimi(d: ImageDraw.ImageDraw, s: int) -> None:
    """대미/데이미: 초승달 + 별."""
    # 초승달 폴리곤 (외부 원호 + 내부 원호)
    pts: list[tuple[float, float]] = []
    for i in range(24):
        ang = math.radians(-65 + i * (250 / 23))  # 왼쪽 아래 감싸는 달
        pts.append((44 + 31 * math.cos(ang), 48 + 31 * math.sin(ang)))
    for i in range(18):
        ang = math.radians(175 - i * (230 / 17))
        pts.append((54 + 21 * math.cos(ang), 45 + 21 * math.sin(ang)))
    d.polygon(pts, fill=(255, 224, 114, 255), outline=INK, width=6)
    # 반짝 보라/노랑 별
    d.polygon(_star4_poly(68, 32, 16, 6), fill=(192, 146, 255, 255), outline=INK, width=4)


def _sym_bai_wuchang(d: ImageDraw.ImageDraw, s: int) -> None:
    """백무상: 흰 도장 + 붉은 인영."""
    d.rounded_rectangle([18, 18, 78, 78], radius=10, fill=(248, 246, 242, 255), outline=INK, width=6)
    d.rounded_rectangle([28, 28, 68, 68], radius=5, outline=(214, 48, 58, 255), width=5)
    # 간단한 붉은 인장 획 (白 형상)
    d.line([(48, 32), (48, 62)], fill=(214, 48, 58, 255), width=5)
    d.line([(36, 48), (60, 48)], fill=(214, 48, 58, 255), width=5)


def _sym_hei_wuchang(d: ImageDraw.ImageDraw, s: int) -> None:
    """흑무상: 까만 도장 + 진홍 인영."""
    d.rounded_rectangle([18, 18, 78, 78], radius=10, fill=(46, 42, 54, 255), outline=INK, width=6)
    d.rounded_rectangle([28, 28, 68, 68], radius=5, outline=(232, 68, 86, 255), width=5)
    d.line([(37, 42), (59, 42)], fill=(232, 68, 86, 255), width=5)
    d.line([(37, 56), (59, 56)], fill=(232, 68, 86, 255), width=5)
    d.line([(48, 34), (48, 63)], fill=(232, 68, 86, 255), width=5)


def _sym_default(d: ImageDraw.ImageDraw, s: int) -> None:
    """기본: 작은 핑크 리본/하트."""
    pts = _heart_poly(48, 50, 32.0)
    d.polygon(pts, fill=(255, 148, 192, 255), outline=INK, width=6)
    d.ellipse([29, 36, 41, 46], fill=(255, 224, 238, 255))
    d.polygon(_star4_poly(70, 26, 11, 4), fill=(255, 232, 128, 255), outline=INK, width=3)


SYMBOL_DRAWERS: dict[str, Callable[[ImageDraw.ImageDraw, int], None]] = {
    "soju": _sym_soju,
    "jache": _sym_jache,
    "cheongseong": _sym_cheongseong,
    "an_sister": _sym_an_sister,
    "ahn_brother": _sym_ahn_brother,
    "somo": _sym_somo,
    "naeha": _sym_naeha,
    "nohwe": _sym_nohwe,
    "yujeong": _sym_yujeong,
    "baekryeong": _sym_baekryeong,
    "aengaeng": _sym_aengaeng,
    "gugu": _sym_gugu,
    "protagonist": _sym_protagonist,
    "shunzi": _sym_shunzi,
    "fang_suying": _sym_fang_suying,
    "jubyeon": _sym_jubyeon,
    "di_senior": _sym_di_senior,
    "sasa": _sym_sasa,
    "beibei": _sym_beibei,
    "wusong": _sym_wusong,
    "xiaozhi": _sym_xiaozhi,
    "daimi": _sym_daimi,
    "bai_wuchang": _sym_bai_wuchang,
    "hei_wuchang": _sym_hei_wuchang,
    "default": _sym_default,
}


def build_symbol_icons(
    symbols_dir: Path = DEFAULT_SYMBOLS_DIR,
    force: bool = False,
) -> dict[str, Path]:
    """캐해 미니 심볼 25종 (24×24 RGBA)을 4× 슈퍼샘플링으로 생성합니다."""
    symbols_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for key in SYMBOL_KEYS:
        p = symbols_dir / f"{key}.png"
        if force or not p.is_file():
            img = _render_doodle_icon(24, SYMBOL_DRAWERS[key], supersample=4, border_px=7)
            img.save(p, format="PNG", optimize=True)
        out[key] = p
    return out


# ---------------------------------------------------------------------------
# 5. 화자명 → symbol_key 매핑표 (`symbol_map.json`, glossary + glossary-hanja 연동)
# ---------------------------------------------------------------------------

# 원문 화자(중국어) 기준 → symbol_key 매핑
_ZH_SPEAKER_TO_SYMBOL: dict[str, str] = {
    # 소주(주요성)
    "朱耀星": "soju",
    "小朱": "soju",
    "朱五明": "soju",
    "朱五明？": "soju",
    # 자거(자거보소) 및 민속(A2) 연관 인물
    "子车": "jache",
    "子车甫昭": "jache",
    "魍魉": "jache",
    "阿帛": "jache",
    "沈袖袖": "jache",
    "孟医生": "jache",
    "孟元彦": "jache",
    "梅先生": "jache",
    "亓海楼": "jache",
    # 유청성 / 유정등
    "刘箐橙": "cheongseong",
    "刘箐橙？": "cheongseong",
    "刘青城": "cheongseong",
    "刘衾之": "cheongseong",
    "青城": "cheongseong",
    "青城山下": "cheongseong",
    # 속우안 남매
    "束雨安": "an_sister",
    "钟梦": "an_sister",
    "小王": "an_sister",
    "阿鱼": "an_sister",
    "束宇桉": "ahn_brother",
    # 소모 / 모 의사
    "莫医生": "somo",
    "莫承威": "somo",
    "小莫": "somo",
    "蘑菇先生": "somo",
    # 내하
    "佴和": "naeha",
    # 노회 / 회운청 / 당두
    "怀蕴清": "nohwe",
    "怀蕴清（右）": "nohwe",
    "怀蕴清？": "nohwe",
    "老怀": "nohwe",
    "糖豆": "nohwe",
    # 유정평 / 유정
    "刘靖平": "yujeong",
    "刘井": "yujeong",
    "刘井？": "yujeong",
    # 백령 / 백 감독
    "白岭": "baekryeong",
    "白岭？": "baekryeong",
    "白导": "baekryeong",
    "白导演": "baekryeong",
    # 앵앵 / 시조영
    "时兆缨": "aengaeng",
    "时兆缨？": "aengaeng",
    "嘤嘤": "aengaeng",
    "缨珠": "aengaeng",
    # 구구 / 구생유행
    "九生有幸": "gugu",
    "九九": "gugu",
    "九九？": "gugu",
    # 주인공
    "你": "protagonist",
    "\\t[1]": "protagonist",
    "离宇亭": "protagonist",
    "离雨婷": "protagonist",
    "男主": "protagonist",
    "女主": "protagonist",
    # 순자 / 부순
    "符顺": "shunzi",
    "顺子": "shunzi",
    # 방숙영 및 민국(A3) 연관 인물
    "方宿影": "fang_suying",
    "影儿": "fang_suying",
    "木镜理": "fang_suying",
    "木镜绾": "fang_suying",
    "陈香茹": "fang_suying",
    "昊成木": "fang_suying",
    "宓成舟": "fang_suying",
    "芳蘋儿": "fang_suying",
    "蒋乘": "fang_suying",
    "严礼": "fang_suying",
    "张晓": "fang_suying",
    # 편집장 / 소남풍
    "疏南风": "jubyeon",
    "疏南风？": "jubyeon",
    "主编": "jubyeon",
    "西封主编-風": "jubyeon",
    # 적 선배 / 디 선배 / 적홍하
    "狄姐": "di_senior",
    "狄姐？": "di_senior",
    "狄红霞": "di_senior",
    "红花女(狄)": "di_senior",
    # 사사
    "砂砂": "sasa",
    "版主-砂砂": "sasa",
    # 베베 / 패봉릉
    "贝俸陵": "beibei",
    "贝贝": "beibei",
    # 무송
    "毋颂": "wusong",
    "毋颂？": "wusong",
    # 소지
    "小芝": "xiaozhi",
    # 대미 / 데이미
    "戴米": "daimi",
    "预言的戴米": "daimi",
    # 백무상 / 흑무상
    "白无常": "bai_wuchang",
    "黑无常": "hei_wuchang",
}

# 한자 독음 + 중국어 발음 + 흔한 별칭/표기 직접 보강
_EXTRA_ALIASES: dict[str, str] = {
    # nohwe
    "회운청": "nohwe",
    "회온청": "nohwe",
    "화이윈칭": "nohwe",
    "노회": "nohwe",
    "라오화이": "nohwe",
    "당두": "nohwe",
    "탕더우": "nohwe",
    "회운청(오른쪽)": "nohwe",
    "화이윈칭(오른쪽)": "nohwe",
    "회운청?": "nohwe",
    "화이윈칭?": "nohwe",
    # soju
    "주요성": "soju",
    "주야오싱": "soju",
    "소주": "soju",
    "샤오주": "soju",
    # jache
    "자거보소": "jache",
    "자거 보소": "jache",
    "자거": "jache",
    "즈처": "jache",
    "즈처 푸자오": "jache",
    # somo
    "막승위": "somo",
    "모청웨이": "somo",
    "모 의사": "somo",
    "막 의사": "somo",
    "소모": "somo",
    "소막": "somo",
    "샤오모": "somo",
    "버섯 선생": "somo",
    "마고 선생": "somo",
    # sasa
    "사사": "sasa",
    "샤샤": "sasa",
    "관리자-사사": "sasa",
    "판주-사사": "sasa",
    # cheongseong
    "유정등": "cheongseong",
    "류징청": "cheongseong",
    "유청성": "cheongseong",
    "류칭청": "cheongseong",
    "유금지": "cheongseong",
    "류친즈": "cheongseong",
    "청성": "cheongseong",
    "칭청": "cheongseong",
    # an_sister / ahn_brother
    "속우안": "an_sister",
    "수위안": "an_sister",
    "여동생 속우안": "an_sister",
    "여동생 수위안": "an_sister",
    "오빠 속우안": "ahn_brother",
    "오빠 수위안": "ahn_brother",
    # naeha
    "내하": "naeha",
    "나이허": "naeha",
    "이화": "naeha",
    # yujeong
    "유정평": "yujeong",
    "류징핑": "yujeong",
    "유정": "yujeong",
    "류징": "yujeong",
    # baekryeong
    "백령": "baekryeong",
    "바이링": "baekryeong",
    "백 감독": "baekryeong",
    "바이 감독": "baekryeong",
    # aengaeng
    "시조영": "aengaeng",
    "스자오잉": "aengaeng",
    "앵앵": "aengaeng",
    "잉잉": "aengaeng",
    # gugu
    "구생유행": "gugu",
    "구구": "gugu",
    "주주": "gugu",
    # protagonist
    "이우정": "protagonist",
    "리위팅": "protagonist",
    "나": "protagonist",
    "주인공": "protagonist",
    "남주": "protagonist",
    "여주": "protagonist",
    # shunzi
    "부순": "shunzi",
    "푸순": "shunzi",
    "순자": "shunzi",
    "순즈": "shunzi",
    # fang_suying
    "방숙영": "fang_suying",
    "팡수잉": "fang_suying",
    # jubyeon
    "소남풍": "jubyeon",
    "수난펑": "jubyeon",
    "편집장": "jubyeon",
    "서봉 편집장-풍": "jubyeon",
    # di_senior
    "적홍하": "di_senior",
    "디훙샤": "di_senior",
    "적 선배": "di_senior",
    "디 선배": "di_senior",
    "홍화녀(적)": "di_senior",
    "홍화녀(디)": "di_senior",
    # beibei
    "패봉릉": "beibei",
    "베이펑링": "beibei",
    "베베": "beibei",
    "베이베이": "beibei",
    # wusong
    "무송": "wusong",
    "우쑹": "wusong",
    # xiaozhi
    "소지": "xiaozhi",
    "샤오즈": "xiaozhi",
    # daimi
    "대미": "daimi",
    "데이미": "daimi",
    "예언가 데이미": "daimi",
    "예언가 대미": "daimi",
    # bai_wuchang / hei_wuchang
    "백무상": "bai_wuchang",
    "바이우창": "bai_wuchang",
    "흑무상": "hei_wuchang",
    "헤이우창": "hei_wuchang",
}


def build_symbol_map(
    touqi_dir: Path = TOUQI_DIR,
    out_path: Path = DEFAULT_SYMBOL_MAP_PATH,
) -> dict[str, Any]:
    """`glossary.json`과 `glossary-hanja.json`을 결합해 화자명 → 심볼 키 매핑표를 생성합니다."""
    exact: dict[str, str] = {}

    def _add(name: str, sym: str) -> None:
        key = name.strip()
        if not key or sym not in SYMBOL_DRAWERS:
            return
        # 동음이의(束宇桉/束雨安 -> 속우안/수위안)는 an_sister 우선 유지
        if key in exact and sym == "ahn_brother" and exact[key] == "an_sister":
            return
        exact[key] = sym

    # 1) 중국어 원문 매핑 등록
    for zh, sym in _ZH_SPEAKER_TO_SYMBOL.items():
        _add(zh, sym)

    # 2) glossary.json (pinyin ko + ko_hanja) 연동
    if (ko_patch.translations_dir(touqi_dir) / "glossary.json").is_file():
        speakers = ko_patch.load_glossary(touqi_dir)["speakers"]
        for zh, sym in _ZH_SPEAKER_TO_SYMBOL.items():
            entry = speakers.get(zh) or {}
            ko = str(entry.get("ko") or "").strip()
            kh = str(entry.get("ko_hanja") or "").strip()
            if ko:
                _add(ko, sym)
            if kh and kh != "니":  # '你'의 ko_hanja '니'는 오매칭 방지
                _add(kh, sym)

    # 3) glossary-hanja.json (한자 독음판 공식 화자명) 연동
    ghp = ko_patch.translations_dir(touqi_dir) / "glossary-hanja.json"
    if ghp.is_file():
        speakers = json.loads(ghp.read_text(encoding="utf-8")).get("speakers") or {}
        for zh, sym in _ZH_SPEAKER_TO_SYMBOL.items():
            hanja_name = speakers.get(zh)
            if isinstance(hanja_name, str) and hanja_name.strip():
                _add(hanja_name, sym)

    # 4) 명시적 별칭/독음 보강
    for alias, sym in _EXTRA_ALIASES.items():
        _add(alias, sym)

    # 5) 부분 일치(contains) 폴백 목록 (2글자 이상 고유명사만, 긴 키워드 우선 정렬)
    safe_single_skip = {"나", "你", "방", "안", "아"}
    contains_pairs: list[list[str]] = []
    seen_kw: set[str] = set()
    for k, sym in sorted(exact.items(), key=lambda x: (-len(x[0]), x[0])):
        clean_k = k.rstrip("?？").strip()
        if len(clean_k) < 2 or clean_k in safe_single_skip or clean_k.startswith("\\"):
            continue
        if clean_k in seen_kw:
            continue
        seen_kw.add(clean_k)
        contains_pairs.append([clean_k, sym])

    payload: dict[str, Any] = {
        "version": 1,
        "default_symbol": "default",
        "symbol_count": len(SYMBOL_KEYS),
        "symbols": {
            key: {
                "file": f"{key}.png",
                "label_ko": SYMBOL_LABELS_KO[key],
            }
            for key in SYMBOL_KEYS
        },
        "exact": dict(sorted(exact.items())),
        "contains": contains_pairs,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


# ---------------------------------------------------------------------------
# 5.5 마스코트 3종 × 6 카오모지 표정 변형 (18장, 외곽선/몸통 0px 흔들림 고정)
# ---------------------------------------------------------------------------

# 실측된 고해상도 누끼(assets/cute_cutout/mascot_*.png) 얼굴 기준 기하학 (비율 좌표로 향후 리사이즈 대응)
_MASCOT_FACE_SPECS: dict[str, dict[str, Any]] = {
    "fox": {
        "ref_size": (708, 735),
        "eye_l": (163.2, 306.6),
        "eye_r": (342.6, 311.5),
        "eye_r_px": 18.0,
        "mouth": (245.2, 336.5),
        "mouth_w": 78.0,
        "mouth_h": 44.0,
        "cheek_l": (124.1, 336.7),
        "cheek_r": (380.8, 344.2),
        "cheek_rx": 22.0,
        "cheek_ry": 15.0,
        "sweat": (418.0, 254.0),
        "forehead_box": (185, 195, 315, 272),
        "erase_boxes": [
            (141, 282, 186, 332),  # 왼눈
            (321, 287, 366, 337),  # 오른눈
            (203, 308, 291, 362),  # 코+입
        ],
        "is_dark": False,
        "stroke_w": 11.5,
    },
    "bunny": {
        "ref_size": (432, 652),
        "eye_l": (139.3, 304.4),
        "eye_r": (291.5, 304.4),
        "eye_r_px": 14.0,
        "mouth": (215.7, 322.5),
        "mouth_w": 64.0,
        "mouth_h": 24.0,
        "cheek_l": (105.6, 333.3),
        "cheek_r": (325.0, 333.3),
        "cheek_rx": 21.0,
        "cheek_ry": 15.0,
        "sweat": (342.0, 250.0),
        "forehead_box": (150, 215, 280, 278),
        "erase_boxes": [
            (121, 284, 159, 326),  # 왼눈
            (273, 284, 311, 326),  # 오른눈
            (180, 306, 252, 338),  # 입
        ],
        "is_dark": False,
        "stroke_w": 10.0,
    },
    "cat": {
        "ref_size": (589, 616),
        "eye_l": (201.1, 188.6),
        "eye_r": (346.7, 196.0),
        "eye_r_px": 14.0,
        "mouth": (271.5, 210.5),
        "mouth_w": 72.0,
        "mouth_h": 38.0,
        "cheek_l": (160.0, 215.9),
        "cheek_r": (384.4, 227.6),
        "cheek_rx": 22.0,
        "cheek_ry": 15.0,
        "sweat": (406.0, 148.0),
        "forehead_box": (215, 112, 345, 168),
        "erase_boxes": [
            (183, 169, 220, 209),  # 왼눈
            (329, 177, 366, 216),  # 오른눈
            (232, 186, 312, 234),  # 코+입
        ],
        "is_dark": True,
        "stroke_w": 10.5,
    },
}

TOUQI_INK_DARK = (28, 25, 26)       # #1C191A 여우·토끼 먹선
TOUQI_INK_CREAM = (245, 238, 216)   # #F5EED8 깜냥이 밝은 크림선
TOUQI_LOVE_PINK_LIGHT = (238, 88, 126)
TOUQI_LOVE_PINK_CAT = (255, 154, 184)  # #FF9AB8 깜냥이 하트


def _erase_face_features_textured(
    rgba: np.ndarray,
    spec: dict[str, Any],
    seed: int = 707,
) -> np.ndarray:
    """몸통·외곽선·흰 스티커 테두리를 1px도 건드리지 않고 눈·입만 주변 종이/털 텍스처로 자연스럽게 지웁니다."""
    h, w = rgba.shape[:2]
    ref_w, ref_h = spec["ref_size"]
    sx, sy = w / float(ref_w), h / float(ref_h)

    rgb = rgba[:, :, :3].copy()
    alpha = rgba[:, :, 3].copy()

    erase_mask = np.zeros((h, w), dtype=np.uint8)
    for bx0, by0, bx1, by1 in spec["erase_boxes"]:
        x0 = max(0, int(round(bx0 * sx)))
        y0 = max(0, int(round(by0 * sy)))
        x1 = min(w, int(round(bx1 * sx)))
        y1 = min(h, int(round(by1 * sy)))
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        rx, ry = max(2.0, 0.52 * (x1 - x0)), max(2.0, 0.52 * (y1 - y0))
        yy, xx = np.ogrid[y0:y1, x0:x1]
        ell = (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2) <= 1.0
        erase_mask[y0:y1, x0:x1][ell] = 255

    # 알파 내부(완전 불투명 영역)로만 제한
    erase_mask[alpha < 245] = 0

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    inpainted_bgr = cv2.inpaint(bgr, erase_mask, inpaintRadius=10, flags=cv2.INPAINT_TELEA)
    inpainted_rgb = cv2.cvtColor(inpainted_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)

    # 이마 영역에서 실제 종이/털 미세 입자(고주파 텍스처)를 추출해 지운 부위에 자연스럽게 복원
    fx0, fy0, fx1, fy1 = spec["forehead_box"]
    px0, py0 = max(0, int(round(fx0 * sx))), max(0, int(round(fy0 * sy)))
    px1, py1 = min(w, int(round(fx1 * sx))), min(h, int(round(fy1 * sy)))
    patch = rgb[py0:py1, px0:px1].astype(np.float32)
    if patch.size > 0 and patch.shape[0] >= 12 and patch.shape[1] >= 12:
        blur = cv2.GaussianBlur(patch, (9, 9), 2.2)
        grain = patch - blur
        ph, pw = grain.shape[:2]
        # 타일링해 자연스러운 텍스처 맵 구성
        reps_y = (h // ph) + 2
        reps_x = (w // pw) + 2
        tiled = np.tile(grain, (reps_y, reps_x, 1))[:h, :w, :]
        # 가장자리 부드럽게 페더링
        soft_m = cv2.GaussianBlur(erase_mask.astype(np.float32) / 255.0, (7, 7), 1.6)[:, :, None]
        blended = rgb.astype(np.float32) * (1.0 - soft_m) + np.clip(inpainted_rgb + tiled * 0.9, 0, 255) * soft_m
    else:
        soft_m = cv2.GaussianBlur(erase_mask.astype(np.float32) / 255.0, (7, 7), 1.6)[:, :, None]
        blended = rgb.astype(np.float32) * (1.0 - soft_m) + inpainted_rgb * soft_m

    out = np.empty_like(rgba)
    out[:, :, :3] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha  # 알파 채널 100% 원형 보존!
    _ = seed
    return out


def _sample_quad_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    steps: int = 28,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / float(steps)
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _draw_touqi_brush_stroke(
    layer: Image.Image,
    pts: list[tuple[float, float]],
    color: tuple[int, int, int],
    base_width: float,
    rng: np.random.Generator,
    taper: bool = True,
) -> None:
    """두칠 특유의 거친 붓펜/먹선 질감(불규칙한 굵기 + 끝 가늘어짐 + 미세 입자)으로 획을 그립니다."""
    if len(pts) < 2:
        return
    # 점 간격 1.5px 수준으로 촘촘히 보간
    dense: list[tuple[float, float]] = [pts[0]]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dist = math.hypot(x1 - x0, y1 - y0)
        n_sub = max(1, int(math.ceil(dist / 1.4)))
        for k in range(1, n_sub + 1):
            u = k / float(n_sub)
            dense.append((x0 + (x1 - x0) * u, y0 + (y1 - y0) * u))

    draw = ImageDraw.Draw(layer)
    total = max(1, len(dense) - 1)
    phase = float(rng.uniform(0.0, 2.0 * math.pi))
    for i, (x, y) in enumerate(dense):
        u = i / float(total)
        # 양끝 자연스러운 붓끝 테이퍼링 + 유기적 필압 변화
        end_fac = (0.68 + 0.32 * math.sin(math.pi * u)) if taper else 1.0
        wobble = 1.0 + 0.12 * math.sin(u * 13.0 + phase) + float(rng.normal(0.0, 0.04))
        rad = max(1.6, 0.5 * base_width * end_fac * wobble)
        jx = float(rng.normal(0.0, base_width * 0.045))
        jy = float(rng.normal(0.0, base_width * 0.045))
        draw.ellipse(
            [x + jx - rad, y + jy - rad, x + jx + rad, y + jy + rad],
            fill=(*color, 255),
        )
        # 아주 미세한 마른 붓 결 점
        if (i % 3 == 0) and rng.random() < 0.55:
            ox = float(rng.normal(0.0, rad * 0.55))
            oy = float(rng.normal(0.0, rad * 0.55))
            dr = max(1.0, rad * 0.32)
            draw.ellipse(
                [x + ox - dr, y + oy - dr, x + ox + dr, y + oy + dr],
                fill=(*color, int(rng.integers(145, 225))),
            )


def _apply_ink_grain_and_composite(
    base_rgba: np.ndarray,
    ink_layer: Image.Image,
    rng: np.random.Generator,
) -> np.ndarray:
    """그린 붓펜 레이어에 미세 종이 입자감을 얹어 원본 알파 내부로만 합성합니다."""
    ink_arr = np.array(ink_layer, dtype=np.float32)
    h, w = ink_arr.shape[:2]
    # 미세한 먹선 입자감(가장자리 위주)
    noise = rng.uniform(0.86, 1.03, size=(h, w)).astype(np.float32)
    a_ink = np.clip((ink_arr[:, :, 3] / 255.0) * noise, 0.0, 1.0)
    # 원본 캐릭터 불투명 내부로 강제 클리핑 (알파 0px 변화 보장!)
    orig_a = base_rgba[:, :, 3]
    a_ink *= (orig_a >= 245).astype(np.float32)

    out_rgb = base_rgba[:, :, :3].astype(np.float32)
    out_rgb = out_rgb * (1.0 - a_ink[:, :, None]) + ink_arr[:, :, :3] * a_ink[:, :, None]

    out = base_rgba.copy()
    out[:, :, :3] = np.clip(np.rint(out_rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = orig_a
    return out


def _apply_cheek_boost(
    rgba: np.ndarray,
    cheek_l: tuple[float, float],
    cheek_r: tuple[float, float],
    rx: float,
    ry: float,
    color: tuple[int, int, int],
    peak_alpha: float,
) -> np.ndarray:
    """볼터치 영역을 부드럽게 한 단계 더 발그레하게 보강합니다 (원본 알파 100% 보존)."""
    out = rgba.astype(np.float32)
    h, w = out.shape[:2]
    orig_a = rgba[:, :, 3]
    col = np.array(color, dtype=np.float32)
    for cx, cy in (cheek_l, cheek_r):
        pad = int(math.ceil(max(rx, ry) * 2.2)) + 4
        x0, x1 = max(0, int(round(cx)) - pad), min(w, int(round(cx)) + pad + 1)
        y0, y1 = max(0, int(round(cy)) - pad), min(h, int(round(cy)) + pad + 1)
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        r2 = ((xx - cx) / max(1.0, rx * 1.15)) ** 2 + ((yy - cy) / max(1.0, ry * 1.15)) ** 2
        oval = np.exp(-1.55 * r2) * np.clip(1.0 - r2 / 3.2, 0.0, 1.0)
        mask_in = (orig_a[y0:y1, x0:x1] >= 245).astype(np.float32)
        a = (peak_alpha * oval * mask_in)[:, :, None]
        out[y0:y1, x0:x1, :3] = out[y0:y1, x0:x1, :3] * (1.0 - a) + col[None, None, :] * a
    res = rgba.copy()
    res[:, :, :3] = np.clip(np.rint(out[:, :, :3]), 0, 255).astype(np.uint8)
    res[:, :, 3] = orig_a
    return res


def _draw_kaomoji_w_mouth(
    layer: Image.Image,
    mx: float,
    my: float,
    mw: float,
    mh: float,
    angle_rad: float,
    color: tuple[int, int, int],
    stroke_w: float,
    rng: np.random.Generator,
) -> None:
    """귀여운 `ω` 고양이/여우 입을 붓펜으로 그립니다."""
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)

    def _rot(lx: float, ly: float) -> tuple[float, float]:
        return (mx + lx * ca - ly * sa, my + lx * sa + ly * ca)

    hw = mw * 0.44
    dip = mh * 0.42
    left_arc = _sample_quad_bezier(_rot(-hw, -dip * 0.15), _rot(-hw * 0.50, dip * 1.25), _rot(0.0, -dip * 0.18), 24)
    right_arc = _sample_quad_bezier(_rot(0.0, -dip * 0.18), _rot(hw * 0.50, dip * 1.25), _rot(hw, -dip * 0.15), 24)
    _draw_touqi_brush_stroke(layer, left_arc, color, stroke_w, rng)
    _draw_touqi_brush_stroke(layer, right_arc, color, stroke_w, rng)


def render_mascot_expression(
    cutout_rgba: np.ndarray,
    kind: str,
    expr: str,
) -> Image.Image:
    """고해상도 마스코트 누끼에 지정한 카오모지 표정을 합성한 RGBA 이미지를 반환합니다."""
    if expr == "normal":
        return Image.fromarray(cutout_rgba.copy(), mode="RGBA")

    spec = _MASCOT_FACE_SPECS[kind]
    h, w = cutout_rgba.shape[:2]
    ref_w, ref_h = spec["ref_size"]
    sx, sy = w / float(ref_w), h / float(ref_h)
    sc = 0.5 * (sx + sy)

    eye_l = (spec["eye_l"][0] * sx, spec["eye_l"][1] * sy)
    eye_r = (spec["eye_r"][0] * sx, spec["eye_r"][1] * sy)
    mouth = (spec["mouth"][0] * sx, spec["mouth"][1] * sy)
    cheek_l = (spec["cheek_l"][0] * sx, spec["cheek_l"][1] * sy)
    cheek_r = (spec["cheek_r"][0] * sx, spec["cheek_r"][1] * sy)
    sweat_c = (spec["sweat"][0] * sx, spec["sweat"][1] * sy)

    er = spec["eye_r_px"] * sc
    mw = spec["mouth_w"] * sx
    mh = spec["mouth_h"] * sy
    ck_rx = spec["cheek_rx"] * sx
    ck_ry = spec["cheek_ry"] * sy
    sw = spec["stroke_w"] * sc
    is_dark = bool(spec["is_dark"])
    line_col = TOUQI_INK_CREAM if is_dark else TOUQI_INK_DARK

    # 머리 자연 기울기 반영
    ang = math.atan2(eye_r[1] - eye_l[1], eye_r[0] - eye_l[0])
    ca, sa = math.cos(ang), math.sin(ang)

    def _rot_around(cx: float, cy: float, lx: float, ly: float) -> tuple[float, float]:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

    seed = int(hashlib.md5(f"{kind}:{expr}".encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    # 1) 눈·입 영역만 텍스처 보존 지우기 (알파 0px 변화)
    clean_arr = _erase_face_features_textured(cutout_rgba, spec, seed=seed)

    # 2) 표정별 볼터치 보강
    if expr == "happy":
        clean_arr = _apply_cheek_boost(
            clean_arr, cheek_l, cheek_r, ck_rx, ck_ry,
            color=(252, 134, 162) if is_dark else (246, 128, 152),
            peak_alpha=0.38 if is_dark else 0.42,
        )
    elif expr == "shy":
        clean_arr = _apply_cheek_boost(
            clean_arr, cheek_l, cheek_r, ck_rx * 1.12, ck_ry * 1.12,
            color=(255, 142, 174) if is_dark else (246, 118, 148),
            peak_alpha=0.45 if is_dark else 0.48,
        )
    elif expr == "love":
        clean_arr = _apply_cheek_boost(
            clean_arr, cheek_l, cheek_r, ck_rx * 1.18, ck_ry * 1.18,
            color=(255, 132, 168) if is_dark else (246, 108, 142),
            peak_alpha=0.50 if is_dark else 0.54,
        )

    # 3) 붓펜 카오모지 표정 드로잉 레이어
    ink_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    idraw = ImageDraw.Draw(ink_layer)

    if expr == "happy":
        # ^ ▽ ^ : 기분 좋게 휜 웃는 눈 + 귀여운 열린 미소 ▽
        for ex, ey in (eye_l, eye_r):
            p0 = _rot_around(ex, ey, -er * 1.38, er * 0.46)
            p1 = _rot_around(ex, ey, 0.0, -er * 1.18)
            p2 = _rot_around(ex, ey, er * 1.38, er * 0.46)
            _draw_touqi_brush_stroke(ink_layer, _sample_quad_bezier(p0, p1, p2, 26), line_col, sw * 1.08, rng)
        # 열린 귀여운 미소 ▽ (안쪽 코랄 핑크 채움 + 먹선/크림선 테두리)
        m_w = mw * 0.34
        m_h = mh * 0.62
        top_l = _rot_around(mouth[0], mouth[1], -m_w, -m_h * 0.32)
        top_r = _rot_around(mouth[0], mouth[1], m_w, -m_h * 0.32)
        bot_c = _rot_around(mouth[0], mouth[1], 0.0, m_h * 0.92)
        # 둥근 하단 곡선 폴리곤 채움
        curve_bot = _sample_quad_bezier(top_l, bot_c, top_r, 24)
        poly_mouth = [top_l] + curve_bot + [top_r]
        fill_mouth = (255, 146, 174, 255) if is_dark else (244, 134, 158, 255)
        idraw.polygon(poly_mouth, fill=fill_mouth)
        _draw_touqi_brush_stroke(ink_layer, [top_l, top_r], line_col, sw * 0.92, rng)
        _draw_touqi_brush_stroke(ink_layer, curve_bot, line_col, sw * 0.96, rng)

    elif expr == "wink":
        # > ω • : 왼눈 장난스런 '>' 윙크 + 오른눈 동그란 점눈 + ω 입
        ex, ey = eye_l
        p_top = _rot_around(ex, ey, -er * 1.15, -er * 0.92)
        p_mid = _rot_around(ex, ey, er * 1.05, 0.0)
        p_bot = _rot_around(ex, ey, -er * 1.15, er * 0.92)
        _draw_touqi_brush_stroke(ink_layer, [p_top, p_mid], line_col, sw * 1.06, rng)
        _draw_touqi_brush_stroke(ink_layer, [p_mid, p_bot], line_col, sw * 1.06, rng)

        # 오른눈 동그란 먹점눈 (살짝 유기적인 원)
        rx_e, ry_e = eye_r
        r_dot = er * 0.96
        idraw.ellipse([rx_e - r_dot, ry_e - r_dot * 1.04, rx_e + r_dot, ry_e + r_dot * 1.04], fill=(*line_col, 255))
        # 살짝 거친 테두리 질감
        ring_pts = [
            (rx_e + r_dot * 0.85 * math.cos(t), ry_e + r_dot * 0.88 * math.sin(t))
            for t in np.linspace(0, 2 * math.pi, 24)
        ]
        _draw_touqi_brush_stroke(ink_layer, ring_pts, line_col, sw * 0.45, rng, taper=False)

        _draw_kaomoji_w_mouth(ink_layer, mouth[0], mouth[1], mw, mh, ang, line_col, sw * 0.96, rng)

    elif expr == "surprised":
        # ° o ° : 동그란 텅 빈 눈 두 개 + 작은 'o' 입 + 오른쪽 위 작은 하늘색 땀방울 1개
        for ex, ey in (eye_l, eye_r):
            r_o = er * 1.18
            ring = [
                (ex + r_o * math.cos(t), ey + r_o * 1.04 * math.sin(t))
                for t in np.linspace(0, 2 * math.pi, 32)
            ]
            _draw_touqi_brush_stroke(ink_layer, ring, line_col, sw * 0.96, rng, taper=False)

        # 작은 'o' 입
        rm_x = er * 0.80
        rm_y = er * 0.96
        m_ring = [
            (mouth[0] + rm_x * math.cos(t), mouth[1] + 2.0 * sc + rm_y * math.sin(t))
            for t in np.linspace(0, 2 * math.pi, 28)
        ]
        _draw_touqi_brush_stroke(ink_layer, m_ring, line_col, sw * 0.88, rng, taper=False)

        # 오른쪽 이마/볼 옆 작은 하늘색 땀방울 1개 (캐릭터 내부 안전 영역!)
        drop_rx = er * 0.82
        drop_ry = er * 1.25
        drop_pts: list[tuple[float, float]] = []
        for i in range(32):
            t = 2.0 * math.pi * i / 32.0
            dx = math.sin(t) * (0.50 + 0.50 * (1.0 - math.cos(t)) * 0.5) * drop_rx
            dy = -math.cos(t) * drop_ry
            if dy < 0:
                dx *= (1.0 + 0.45 * (dy / drop_ry))
            # 살짝 오른쪽으로 기운 귀여운 땀방울
            r_a = math.radians(14.0)
            drop_pts.append((
                sweat_c[0] + dx * math.cos(r_a) - dy * math.sin(r_a),
                sweat_c[1] + dx * math.sin(r_a) + dy * math.cos(r_a),
            ))
        idraw.polygon(drop_pts, fill=(138, 214, 255, 255))
        # 하이라이트
        idraw.ellipse(
            [sweat_c[0] - drop_rx * 0.42, sweat_c[1] - drop_ry * 0.08,
             sweat_c[0] - drop_rx * 0.04, sweat_c[1] + drop_ry * 0.34],
            fill=(238, 252, 255, 255),
        )
        # 붓펜 외곽선
        drop_outline = drop_pts + [drop_pts[0]]
        drop_line_col = TOUQI_INK_CREAM if is_dark else TOUQI_INK_DARK
        _draw_touqi_brush_stroke(ink_layer, drop_outline, drop_line_col, sw * 0.65, rng, taper=False)

    elif expr == "shy":
        # u ᴗ u : 아래로 부드럽게 감긴 눈 + 잔잔한 ᴗ 미소 + 양볼 사선 '///' 발그레 빗금
        for ex, ey in (eye_l, eye_r):
            p0 = _rot_around(ex, ey, -er * 1.32, -er * 0.32)
            p1 = _rot_around(ex, ey, 0.0, er * 1.15)
            p2 = _rot_around(ex, ey, er * 1.32, -er * 0.32)
            _draw_touqi_brush_stroke(ink_layer, _sample_quad_bezier(p0, p1, p2, 26), line_col, sw * 1.05, rng)

        # 부드러운 작은 ᴗ 입
        sm_w = mw * 0.28
        sm_h = mh * 0.44
        mp0 = _rot_around(mouth[0], mouth[1], -sm_w, -sm_h * 0.15)
        mp1 = _rot_around(mouth[0], mouth[1], 0.0, sm_h * 0.95)
        mp2 = _rot_around(mouth[0], mouth[1], sm_w, -sm_h * 0.15)
        _draw_touqi_brush_stroke(ink_layer, _sample_quad_bezier(mp0, mp1, mp2, 22), line_col, sw * 0.94, rng)

        # 양볼 사선 /// 빗금 3줄
        hash_col = (255, 168, 196) if is_dark else (228, 86, 122)
        for cx, cy in (cheek_l, cheek_r):
            sp = ck_rx * 0.56
            hl = ck_ry * 0.78
            for idx_h in (-1, 0, 1):
                hx = cx + idx_h * sp
                p_a = (hx + hl * 0.42, cy - hl)
                p_b = (hx - hl * 0.42, cy + hl)
                _draw_touqi_brush_stroke(ink_layer, [p_a, p_b], hash_col, sw * 0.52, rng)

    elif expr == "love":
        # ♥ ω ♥ : 두근두근 귀여운 하트 눈 두 개 + ω 입
        heart_col = TOUQI_LOVE_PINK_CAT if is_dark else TOUQI_LOVE_PINK_LIGHT
        for ex, ey in (eye_l, eye_r):
            h_pts = _heart_poly(ex, ey + er * 0.08, er * 1.52, n=44)
            idraw.polygon(h_pts, fill=(*heart_col, 255))
            if not is_dark:
                # 여우·토끼는 거친 먹선 테두리를 살짝 둘러 원작 화풍 조화 극대화
                _draw_touqi_brush_stroke(ink_layer, h_pts + [h_pts[0]], TOUQI_INK_DARK, sw * 0.52, rng, taper=False)
            else:
                # 깜냥이는 밝은 핑크 하트 안쪽에 은은한 크림 광택 점
                _draw_touqi_brush_stroke(ink_layer, h_pts + [h_pts[0]], TOUQI_LOVE_PINK_CAT, sw * 0.36, rng, taper=False)
            # 작은 반짝 하이라이트 점
            idraw.ellipse(
                [ex - er * 0.68, ey - er * 0.52, ex - er * 0.22, ey - er * 0.12],
                fill=(255, 236, 244, 255),
            )

        _draw_kaomoji_w_mouth(ink_layer, mouth[0], mouth[1], mw, mh, ang, line_col, sw * 0.96, rng)

    else:
        raise ValueError(f"지원하지 않는 마스코트 표정입니다: {expr}")

    out_arr = _apply_ink_grain_and_composite(clean_arr, ink_layer, rng)
    return Image.fromarray(out_arr, mode="RGBA")


def build_mascot_kaomoji_variants(
    cutout_dir: Path = DEFAULT_CUTOUT_DIR,
    sprites_dir: Path = DEFAULT_SPRITES_DIR,
    qa_path: Path | None = DEFAULT_QA_MASCOTS_PATH,
    force: bool = False,
) -> dict[str, dict[str, Path]]:
    """마스코트 3종 × 6 카오모지 표정 (18장, height=92px) + 검수 시트를 생성합니다."""
    sprites_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, dict[str, Path]] = {}

    for kind in MASCOT_KINDS:
        cut_path = cutout_dir / f"mascot_{kind}.png"
        if not cut_path.is_file():
            raise FileNotFoundError(f"마스코트 누끼 파일이 없습니다: {cut_path}")

        with Image.open(cut_path) as cim:
            cut_rgba = np.array(cim.convert("RGBA"))

        # 기준 크기 및 알파는 normal과 100% 동일하게 고정 (0px 흔들림!)
        normal_hi = Image.fromarray(cut_rgba, mode="RGBA")
        normal_92 = _resize_to_height(normal_hi, MASCOT_TARGET_HEIGHT)
        target_size = normal_92.size
        normal_alpha = np.array(normal_92)[:, :, 3].copy()

        # 하위 호환 기본 파일(`mascot_{kind}.png`)을 normal과 동일하게 보장
        base_out = sprites_dir / f"mascot_{kind}.png"
        if force or not base_out.is_file() or (base_out.stat().st_mtime < cut_path.stat().st_mtime):
            normal_92.save(base_out, format="PNG", optimize=True)

        kind_map: dict[str, Path] = {}
        for expr in MASCOT_EXPRESSIONS:
            out_p = sprites_dir / f"mascot_{kind}_{expr}.png"
            need = force or (not out_p.is_file()) or (out_p.stat().st_mtime < cut_path.stat().st_mtime)
            if need:
                if expr == "normal":
                    sp = normal_92.copy()
                else:
                    hi_expr = render_mascot_expression(cut_rgba, kind=kind, expr=expr)
                    # normal 과 똑같은 경로(여백 포함)로 줄여야 6표정의 몸통 위치가 0px 어긋납니다.
                    sp_raw = _resize_to_height(hi_expr, MASCOT_TARGET_HEIGHT)
                    if sp_raw.size != target_size:
                        raise RuntimeError(f"마스코트 표정 크기 불일치: {kind}/{expr} {sp_raw.size} != {target_size}")
                    sp_arr = np.array(sp_raw.convert("RGBA"))
                    # 다운샘플 라운딩 오차까지 완전히 차단해 6장 알파 외곽선 100.0% 일치 고정!
                    sp_arr[:, :, 3] = normal_alpha
                    sp = _clean_transparent_rgb(Image.fromarray(sp_arr, mode="RGBA"))
                sp.save(out_p, format="PNG", optimize=True)
            kind_map[expr] = out_p
        result[kind] = kind_map

    if qa_path is not None:
        generate_qa_mascots_kaomoji(result, qa_path=qa_path)

    return result


def generate_qa_mascots_kaomoji(
    mascot_variants: dict[str, dict[str, Path]],
    qa_path: Path = DEFAULT_QA_MASCOTS_PATH,
) -> Path:
    """3행(여우·토끼·고양이) × 6열(카오모지 6표정) 2× 확대 검수 시트를 생성합니다."""
    font_title = _load_font(20)
    font_row = _load_font(15)
    font_lbl = _load_font(12)

    cols = len(MASCOT_EXPRESSIONS)
    rows = len(MASCOT_KINDS)
    cell_w = 226
    box_h = 204
    cell_h = box_h + 34
    pad = 22
    gap = 12
    header_h = 60
    row_lbl_w = 96

    canvas_w = pad * 2 + row_lbl_w + cols * cell_w + (cols - 1) * gap
    canvas_h = header_h + rows * cell_h + (rows - 1) * gap + pad
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (24, 20, 30, 255))
    draw = ImageDraw.Draw(canvas)

    draw.text(
        (pad, 16),
        "두칠 마스코트 3종 × 6 카오모지 표정 QA (18종 · 2× 확대 + 우하단 1× 실물 · 몸통/외곽선 0px 고정)",
        fill=(255, 236, 246, 255),
        font=font_title,
    )

    row_titles = {
        "fox": "여우\n(fox)",
        "bunny": "토끼\n(bunny)",
        "cat": "깜냥이\n(cat)",
    }

    for r_i, kind in enumerate(MASCOT_KINDS):
        y0 = header_h + r_i * (cell_h + gap)
        draw.text((pad, y0 + 78), row_titles[kind], fill=(255, 214, 232, 255), font=font_row)
        for c_i, expr in enumerate(MASCOT_EXPRESSIONS):
            x0 = pad + row_lbl_w + c_i * (cell_w + gap)
            draw.rounded_rectangle(
                [x0, y0, x0 + cell_w, y0 + cell_h],
                radius=10,
                fill=(34, 28, 42, 255),
                outline=(78, 62, 92, 255),
                width=1,
            )
            bg = _make_checkerboard(cell_w - 8, box_h - 4, tile=10)
            p = mascot_variants[kind][expr]
            with Image.open(p) as im_in:
                im = im_in.convert("RGBA")
            # 2× 확대 (NEAREST로 실제 도트/선명도 그대로 확인) + 우하단 1× 실물 참고
            big = im.resize((im.width * 2, im.height * 2), Image.Resampling.NEAREST)
            bx = max(4, (bg.width - big.width) // 2 - 14)
            by = max(4, (bg.height - big.height) // 2)
            bg.alpha_composite(big, (bx, by))
            # 우하단 1× 실물 비교용 작은 뱃지
            small_x = bg.width - im.width - 4
            small_y = bg.height - im.height - 4
            if small_x > bx + big.width - 28:
                bg.alpha_composite(im, (small_x, small_y))
            canvas.alpha_composite(bg, (x0 + 4, y0 + 4))
            draw.text(
                (x0 + 10, y0 + box_h + 7),
                f"{MASCOT_EXPRESSION_LABELS[expr]}  {im.width}x{im.height}",
                fill=(248, 240, 248, 255),
                font=font_lbl,
            )

    qa_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(qa_path, format="PNG", optimize=True)
    return qa_path


# ---------------------------------------------------------------------------
# 6. 검수 시트 생성 (`cute/qa_cute_assets.png`)
# ---------------------------------------------------------------------------


def _make_checkerboard(w: int, h: int, tile: int = 8) -> Image.Image:
    yy, xx = np.indices((h, w))
    pat = ((xx // tile) + (yy // tile)) % 2
    arr = np.empty((h, w, 4), dtype=np.uint8)
    arr[pat == 0] = (46, 40, 56, 255)
    arr[pat == 1] = (64, 56, 76, 255)
    return Image.fromarray(arr, mode="RGBA")


def generate_qa_assets_sheet(
    cutout_map: dict[str, Path],
    sprite_map: dict[str, Path],
    symbol_map_paths: dict[str, Path],
    qa_path: Path = DEFAULT_QA_ASSETS_PATH,
) -> Path:
    """누끼 스프라이트 + 표정 스티커 + 미니 심볼 25종 검수 시트를 생성합니다."""
    font_title = _load_font(20)
    font_sub = _load_font(13)
    font_sm = _load_font(11)

    canvas_w = 1280
    canvas_h = 980
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (24, 20, 30, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (20, 14),
        "두칠 귀염 모드팩 에셋 QA — 상단: 누끼/리사이즈 스프라이트 · 중단: 낙서 표정 스티커 4종 · 하단: 화자 미니 심볼 25종 (24x24, 3× 확대 포함)",
        fill=(255, 236, 246, 255),
        font=font_title,
    )

    # 1) 누끼 스프라이트
    y_cur = 54
    draw.text((20, y_cur), "1. 크로마키 누끼 + 리사이즈 스프라이트 (cute_cutout & cache/sprites)", fill=(255, 204, 226, 255), font=font_sub)
    y_cur += 24
    items = sorted(cutout_map.items())
    cell_w, cell_h = 148, 176
    for idx, (name, cp) in enumerate(items[:8]):
        x0 = 20 + idx * (cell_w + 8)
        bg = _make_checkerboard(cell_w, 128, tile=8)
        with Image.open(cp) as cim:
            im = cim.convert("RGBA")
        sc = min(114 / max(1, im.width), 114 / max(1, im.height))
        thumb = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.Resampling.LANCZOS)
        bg.alpha_composite(thumb, ((cell_w - thumb.width) // 2, (128 - thumb.height) // 2))
        canvas.alpha_composite(bg, (x0, y_cur))

        sp_p = sprite_map.get(name)
        sp_dim = ""
        if sp_p and sp_p.is_file():
            with Image.open(sp_p) as sim:
                sp_dim = f"sp:{sim.width}x{sim.height}"
        draw.text((x0 + 4, y_cur + 132), name, fill=(248, 240, 248, 255), font=font_sm)
        draw.text((x0 + 4, y_cur + 148), f"{im.width}x{im.height} {sp_dim}", fill=(170, 232, 198, 255), font=font_sm)

    # 2) 표정 스티커 4종 (1× 원본 + 3× 확대)
    y_cur += cell_h + 16
    draw.text((20, y_cur), "2. 낙서풍 표정 스티커 4종 (32×32, 좌: 1× 실물 / 우: 3× 확대)", fill=(255, 204, 226, 255), font=font_sub)
    y_cur += 24
    for idx, name in enumerate(DRAWN_STICKER_NAMES):
        x0 = 20 + idx * 240
        bg = _make_checkerboard(224, 114, tile=8)
        sp_p = sprite_map[name]
        with Image.open(sp_p) as sim:
            im = sim.convert("RGBA")
        bg.alpha_composite(im, (18, (114 - im.height) // 2))
        big = im.resize((im.width * 3, im.height * 3), Image.Resampling.NEAREST)
        bg.alpha_composite(big, (96, (114 - big.height) // 2))
        canvas.alpha_composite(bg, (x0, y_cur))
        draw.text((x0 + 6, y_cur + 118), f"{name} ({im.width}x{im.height})", fill=(248, 240, 248, 255), font=font_sm)

    # 3) 미니 심볼 25종 (9열 × 3행, 1× + 3× 확대)
    y_cur += 152
    draw.text((20, y_cur), "3. 화자 이름표 캐해 미니 심볼 25종 (24×24, 좌: 1× 실물 / 우: 3× 확대)", fill=(255, 204, 226, 255), font=font_sub)
    y_cur += 24
    cols = 9
    sw, sh = 132, 108
    for idx, key in enumerate(SYMBOL_KEYS):
        r, c = divmod(idx, cols)
        x0 = 20 + c * (sw + 8)
        y0 = y_cur + r * (sh + 24)
        bg = _make_checkerboard(sw, 84, tile=8)
        with Image.open(symbol_map_paths[key]) as sim:
            im = sim.convert("RGBA")
        bg.alpha_composite(im, (8, (84 - im.height) // 2))
        big = im.resize((im.width * 3, im.height * 3), Image.Resampling.NEAREST)
        bg.alpha_composite(big, (46, (84 - big.height) // 2))
        canvas.alpha_composite(bg, (x0, y0))
        draw.text((x0 + 4, y0 + 86), key, fill=(248, 240, 248, 255), font=font_sm)

    qa_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(qa_path, format="PNG", optimize=True)
    return qa_path


def _sprites_stamp_path(cache_root: Path) -> Path:
    return Path(cache_root) / "sprites_version.json"


def sprites_cache_current(cache_root: Path = DEFAULT_CACHE_DIR) -> bool:
    """스프라이트 · 심볼 캐시가 지금 코드의 판으로 만들어졌는지 봅니다."""
    try:
        meta = json.loads(_sprites_stamp_path(cache_root).read_text(encoding="utf-8"))
        return meta["sprites_version"] == SPRITES_VERSION
    except (OSError, ValueError, KeyError, TypeError):
        return False


def write_sprites_stamp(cache_root: Path = DEFAULT_CACHE_DIR) -> None:
    path = _sprites_stamp_path(cache_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sprites_version": SPRITES_VERSION}) + "\n", encoding="utf-8")


def build_all_cute_assets(
    raw_dir: Path = DEFAULT_RAW_DIR,
    cutout_dir: Path = DEFAULT_CUTOUT_DIR,
    sprites_dir: Path = DEFAULT_SPRITES_DIR,
    symbols_dir: Path = DEFAULT_SYMBOLS_DIR,
    touqi_dir: Path = TOUQI_DIR,
    qa_path: Path | None = DEFAULT_QA_ASSETS_PATH,
    qa_mascots_path: Path | None = DEFAULT_QA_MASCOTS_PATH,
    force: bool = False,
) -> dict[str, Any]:
    """누끼 스프라이트 + 마스코트 6표정 18종 + 표정 스티커 + 미니 심볼 25종 + symbol_map.json 일괄 생성.

    캐시가 옛 판이면 파일이 남아 있어도 전부 다시 만듭니다.
    """
    cache_root = sprites_dir.parent
    force = force or not sprites_cache_current(cache_root)
    if force:
        _sprites_stamp_path(cache_root).unlink(missing_ok=True)
    raw_res = process_raw_cutouts(raw_dir=raw_dir, cutout_dir=cutout_dir, sprites_dir=sprites_dir, force=force)
    mascot_variants = build_mascot_kaomoji_variants(
        cutout_dir=cutout_dir,
        sprites_dir=sprites_dir,
        qa_path=qa_mascots_path,
        force=force,
    )
    drawn_stickers = build_drawn_stickers(sprites_dir=sprites_dir, force=force)
    all_sprites = {**raw_res["sprites"], **drawn_stickers}
    symbol_icons = build_symbol_icons(symbols_dir=symbols_dir, force=force)
    sym_map = build_symbol_map(touqi_dir=touqi_dir, out_path=symbols_dir / "symbol_map.json")
    write_sprites_stamp(cache_root)

    qa_written = None
    if qa_path is not None:
        qa_written = generate_qa_assets_sheet(
            cutout_map=raw_res["cutouts"],
            sprite_map=all_sprites,
            symbol_map_paths=symbol_icons,
            qa_path=qa_path,
        )

    return {
        "cutouts": raw_res["cutouts"],
        "sprites": all_sprites,
        "mascot_variants": mascot_variants,
        "symbols": symbol_icons,
        "symbol_map_path": symbols_dir / "symbol_map.json",
        "symbol_exact_count": len(sym_map["exact"]),
        "qa_path": qa_written,
        "qa_mascots_path": qa_mascots_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="귀염 모드팩 누끼·마스코트 카오모지 18종·표정 스티커·화자 미니 심볼 25종 생성")
    parser.add_argument("--force", action="store_true", help="기존 결과물을 모두 재생성")
    args = parser.parse_args()

    res = build_all_cute_assets(force=args.force)
    n_mascots = sum(len(v) for v in res["mascot_variants"].values())
    print(f"[cutout] 누끼 {len(res['cutouts'])}종 -> {DEFAULT_CUTOUT_DIR}")
    print(f"[sprites] 게임용 스프라이트 {len(res['sprites'])}종 + 마스코트 카오모지 {n_mascots}종 -> {DEFAULT_SPRITES_DIR}")
    print(f"[symbols] 미니 심볼 {len(res['symbols'])}종 + 매핑 {res['symbol_exact_count']}건 -> {DEFAULT_SYMBOLS_DIR}")
    if res["qa_path"]:
        print(f"[QA] 에셋 검수 시트 -> {res['qa_path']}")
    if res["qa_mascots_path"]:
        print(f"[QA] 마스코트 카오모지 시트 -> {res['qa_mascots_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
