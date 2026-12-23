"""《두칠(頭七)》 공주풍 + 밝은 멀티 UI/UX 스킨 3종 빌더 (`princess`, `daylight`, `pastel`).

핵심 원칙:
  1. 한글 UI 100% 보존: `touqi/images/all/manifest.json`에 한글 식자판이 있으면 반드시 한글판을 베이스로 사용합니다.
  2. 원본 크기·포맷 100% 일치: 모든 출력 이미지는 원본과 정확히 같은 (W, H) 해상도와 PNG/JPG 포맷을 유지합니다.
  3. Map.bin 해시 공유 무충돌: 같은 `hash_str`을 공유하는 논리 경로들은 동일한 캐시 파일을 가리키도록 통합합니다.
  4. 공포 눈알 애니메이션 교체(`replace_eyes=True`): `对话框眼睛`, `背景眼`, `直播眼`, `番外眼` 프레임을
     장미·반짝이 애니메이션으로 교체합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import io
import json
import math
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ko_patch  # noqa: E402
from skins import calm_skins  # noqa: E402

CUTE_THEMES = ("princess", "daylight", "pastel")
THEMES = CUTE_THEMES + calm_skins.CALM_THEMES
CACHE_SCHEMA_VERSION = 8  # 8: 저장 화면의 칸·쪽 넘김, 쪽지 화면 틀도 바꿈(2026-12-23)

# 어두운 판(저장·상점) 위에 얹히는 붉은 조각. 단추 공통 색(짙은 잉크)으로는 벨벳에 묻혀서 따로 칠해요
SAVE_SLOT_PATH = "Graphics/Button/档案按钮.png"
PAGE_ARROW_PATHS = tuple(f"Graphics/Button/{n}{side}翻页.png" for n in ("档案", "商城") for side in ("左", "右"))
DM_FRAME_PATH = "Graphics/Half/私聊/私聊.png"

# ---------------------------------------------------------------------------
# 테마 팔레트 정의
# ---------------------------------------------------------------------------

THEME_PALETTES: dict[str, dict[str, Any]] = {
    "princess": {
        "display_name": "로얄 공주풍",
        "outer_top": (255, 246, 250),       # 크림 아이보리 #FFF6FA
        "outer_bot": (246, 196, 216),       # 베이비 핑크 #F6C4D8
        "frame_fill": (253, 232, 241),
        "metal_hi": (252, 232, 206),        # 로즈골드 하이라이트
        "metal_mid": (214, 161, 112),       # 로즈골드 #D6A170
        "metal_lo": (158, 106, 74),         # 로즈골드 섀도
        "pad_top": (106, 58, 84, 224),      # 소프트 로즈-베리 벨벳 상단
        "pad_bot": (80, 42, 64, 232),       # 소프트 로즈-베리 벨벳 하단
        "tab_top": (118, 64, 92, 236),
        "tab_bot": (88, 46, 70, 240),
        "lace_col": (255, 244, 248, 245),
        "pearl_col": (255, 248, 252),
        "glow_col": (255, 214, 148),        # 호버 골드 글로우
        "sparkle_col": (255, 244, 210),
        "gem_main": (238, 114, 162),        # 타이머 보석 핑크
        "gem_hi": (255, 224, 238),
        "gem_lo": (166, 62, 108),
        # 리컬러 팔레트
        "paper_bg": (255, 243, 248),        # 포럼 밝은 배경
        "paper_alt": (250, 228, 238),
        "velvet_bg": (84, 46, 68),          # 어두운 텍스트 캔버스용 벨벳
        "velvet_hi": (118, 66, 94),
        "pastel_btn": (252, 224, 236),      # 밝은 카드 버튼
        "pastel_btn_hover": (255, 240, 246),
        "accent_mid": (196, 86, 134),       # 흰 글자 뒤 배지 / 강조
        "accent_ink": (162, 46, 94),        # 밝은 배경 위 강조 글자
        "dark_ink": (62, 28, 48),           # 밝은 배경 위 진한 글자
        "light_ink": (255, 224, 238),       # 벨벳 배경 위 밝은 강조 글자
        "teal_target": (238, 198, 216),     # 포럼 심장/그리드 톤
        "cinema_bar": (74, 38, 60),         # 레터박스 벨벳
        "tip_paper": (255, 245, 249),       # 조작 안내 노트 밝은 로즈크림 종이
        "tip_ink": (50, 18, 38),            # 조작 안내 노트 진한 플럼 잉크 (대비 ~15.8:1)
        "tip_accent_ink": (142, 26, 74),    # '알겠어요' 강조 글자 (대비 ~8.6:1)
        "dm_bubble_bg": (74, 34, 58),       # DM 말풍선 균일 짙은 로즈플럼 (흰글자 ~13.3:1)
        "dm_bubble_border": (196, 146, 108),
        "style": "lace",
    },
    "daylight": {
        "display_name": "햇살 잡지사",
        "outer_top": (251, 245, 232),       # 따뜻한 아이보리 페이퍼 #FBF5E8
        "outer_bot": (234, 220, 194),       # 웜 파치먼트
        "frame_fill": (246, 238, 220),
        "metal_hi": (242, 220, 178),        # 허니 브라스 하이라이트
        "metal_mid": (197, 150, 96),        # 허니 우드 #C59660
        "metal_lo": (138, 100, 58),         # 웜 브론즈
        "pad_top": (74, 61, 52, 224),       # 따뜻한 코코아-브라운 벨벳
        "pad_bot": (56, 46, 39, 232),
        "tab_top": (86, 72, 60, 236),
        "tab_bot": (66, 54, 46, 240),
        "lace_col": (249, 242, 228, 242),
        "pearl_col": (252, 246, 232),
        "glow_col": (245, 206, 132),        # 햇살 골드 글로우
        "sparkle_col": (255, 246, 214),
        "gem_main": (214, 158, 76),         # 타이머 허니 앰버
        "gem_hi": (255, 240, 200),
        "gem_lo": (146, 98, 42),
        # 리컬러 팔레트
        "paper_bg": (249, 242, 228),        # #F9F2E4
        "paper_alt": (236, 228, 210),
        "velvet_bg": (68, 56, 48),
        "velvet_hi": (96, 82, 70),
        "pastel_btn": (243, 234, 214),
        "pastel_btn_hover": (252, 245, 228),
        "accent_mid": (118, 152, 124),      # 세이지 그린 #7FA185 계열
        "accent_ink": (74, 114, 82),        # 딥 세이지 잉크
        "dark_ink": (56, 42, 32),           # 딥 에스프레소 잉크
        "light_ink": (248, 234, 206),       # 크림 골드 강조 글자
        "teal_target": (198, 216, 198),     # 세이지 워터마크
        "cinema_bar": (62, 52, 44),
        "tip_paper": (252, 246, 232),       # 조작 안내 노트 따뜻한 햇살 종이
        "tip_ink": (44, 30, 20),            # 조작 안내 노트 진한 에스프레소 잉크 (대비 ~14.9:1)
        "tip_accent_ink": (40, 88, 52),     # '알겠어요' 강조 세이지 잉크 (대비 ~7.7:1)
        "dm_bubble_bg": (54, 42, 34),       # DM 말풍선 균일 짙은 에스프레소 (흰글자 ~14.0:1)
        "dm_bubble_border": (182, 138, 92),
        "style": "editorial",
    },
    "pastel": {
        "display_name": "파스텔 민트·라벤더",
        "outer_top": (222, 247, 240),       # 파스텔 민트 #DEF7F0
        "outer_bot": (222, 207, 247),       # 소프트 라벤더 #DECFF7
        "frame_fill": (234, 242, 250),
        "metal_hi": (242, 244, 255),        # 실버 펄 하이라이트
        "metal_mid": (184, 180, 216),       # 실버 펄 #B8B4D8
        "metal_lo": (126, 122, 166),        # 라벤더 섀도
        "pad_top": (70, 68, 106, 224),      # 소프트 라벤더-슬레이트 벨벳
        "pad_bot": (54, 52, 86, 232),
        "tab_top": (82, 78, 122, 236),
        "tab_bot": (62, 60, 96, 240),
        "lace_col": (240, 248, 252, 245),
        "pearl_col": (246, 250, 255),
        "glow_col": (198, 238, 246),        # 펄 민트-라벤더 글로우
        "sparkle_col": (246, 250, 255),
        "gem_main": (146, 214, 208),        # 민트 펄 보석
        "gem_hi": (236, 248, 255),
        "gem_lo": (108, 100, 168),
        # 리컬러 팔레트
        "paper_bg": (236, 249, 245),        # 밝은 민트 펄 페이퍼
        "paper_alt": (232, 224, 248),       # 소프트 라벤더
        "velvet_bg": (62, 60, 94),
        "velvet_hi": (92, 88, 134),
        "pastel_btn": (222, 244, 238),
        "pastel_btn_hover": (235, 228, 252),
        "accent_mid": (132, 122, 194),      # 라벤더 배지
        "accent_ink": (92, 78, 162),        # 딥 라벤더 잉크
        "dark_ink": (42, 40, 82),           # 딥 인디고 잉크
        "light_ink": (218, 246, 240),       # 민트 펄 강조 글자
        "teal_target": (204, 228, 238),     # 민트-라벤더 워터마크
        "cinema_bar": (56, 54, 86),
        "tip_paper": (238, 250, 246),       # 조작 안내 노트 밝은 민트크림 종이
        "tip_ink": (30, 28, 70),            # 조작 안내 노트 진한 인디고 잉크 (대비 ~15.2:1)
        "tip_accent_ink": (64, 44, 132),    # '알겠어요' 강조 바이올렛 잉크 (대비 ~10.5:1)
        "dm_bubble_bg": (44, 42, 76),       # DM 말풍선 균일 짙은 라벤더네이비 (흰글자 ~13.8:1)
        "dm_bubble_border": (156, 152, 198),
        "style": "pearl",
    },
}

# ---------------------------------------------------------------------------
# 1. 크로마키 누끼 추출 (4변 flood-fill + 내부 순수 네온 홀 제거 + 경계 그린 스필 제거)
# ---------------------------------------------------------------------------


def chroma_key_extract(raw_path: Path, out_path: Path, pad: int = 6) -> Path:
    """#00FF00 배경 이미지에서 장미 잎사귀를 100% 보존하며 깔끔한 RGBA 누끼를 추출합니다."""
    im = Image.open(raw_path).convert("RGB")
    arr = np.array(im, dtype=np.float32)
    h, w, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    max_rb = np.maximum(r, b)
    g_dom = g - max_rb

    # 배경 후보: 네온 그린 영역 (올리브 장미 잎은 max g_dom <= 69, R >= 70)
    bg_cand = ((g_dom > 55.0) & (g > 118.0)) | ((g_dom > 36.0) & (r < 85.0) & (g > 152.0))
    num_labels, labels = cv2.connectedComponents(bg_cand.astype(np.uint8), connectivity=4)

    # 1) 4변에 닿는 외부 컴포넌트 flood-fill 선택
    edge_labels = set()
    edge_labels.update(np.unique(labels[0, :]).tolist())
    edge_labels.update(np.unique(labels[h - 1, :]).tolist())
    edge_labels.update(np.unique(labels[:, 0]).tolist())
    edge_labels.update(np.unique(labels[:, w - 1]).tolist())
    edge_labels.discard(0)

    bg_mask = np.isin(labels, list(edge_labels))

    # 2) 왕관 아치·레이스 구멍 내부에 갇힌 순수 네온 그린 홀도 안전하게 제거 (장미 잎은 mean R > 110, max g_dom <= 69라 절대 미해당)
    for lbl in range(1, num_labels):
        if lbl in edge_labels:
            continue
        comp = labels == lbl
        if int(comp.sum()) < 2:
            continue
        if float(g_dom[comp].max()) > 105.0 and float(g[comp].mean()) > 140.0 and float(r[comp].mean()) < 95.0:
            bg_mask |= comp

    # 2b) 1~2px 미세 틈새에 남은 순수 네온 그린 픽셀 추가 제거 (장미 잎 max g_dom <= 69 안전 마진)
    stray_neon = (~bg_mask) & (g_dom > 92.0) & (g > 158.0) & (r < 98.0)
    bg_mask |= stray_neon

    # 3) 전경 거리 맵 계산 (경계 4.5px 이내에서만 부드러운 알파 페더링 및 그린 스필 제거)
    fg_u8 = (~bg_mask).astype(np.uint8)
    dist = cv2.distanceTransform(fg_u8, cv2.DIST_L2, 5)

    alpha = np.where(bg_mask, 0.0, 255.0).astype(np.float32)

    # 경계 2.4px 이내에서 잔여 그린 헤일로 부드럽게 알파 감쇠
    near_edge = (~bg_mask) & (dist <= 2.4) & (g_dom > 18.0)
    if np.any(near_edge):
        fade = np.clip((g_dom[near_edge] - 18.0) / 52.0, 0.0, 1.0)
        dist_w = np.clip(1.0 - (dist[near_edge] - 1.0) / 1.6, 0.0, 1.0)
        alpha[near_edge] = np.clip(255.0 * (1.0 - fade * (0.45 + 0.55 * dist_w)), 0.0, 255.0)

    # 경계 4.5px 이내 그린 스필 제거 (내부 장미 잎사귀 dist > 4.5 는 100% 보존!)
    out_r, out_g, out_b = r.copy(), g.copy(), b.copy()
    spill_band = (~bg_mask) & (dist <= 4.5)
    if np.any(spill_band):
        ref_g = 0.52 * out_r[spill_band] + 0.48 * out_b[spill_band] + 6.0
        spill = np.maximum(0.0, out_g[spill_band] - ref_g)
        prox = np.clip(1.0 - (dist[spill_band] - 1.0) / 3.8, 0.0, 1.0)
        cut = spill * (0.45 + 0.55 * prox)
        out_g[spill_band] = np.clip(out_g[spill_band] - cut, 0.0, 255.0)
        # 제거된 스필의 미세한 밝기 손실을 R/B에 살짝 보정해 테두리 탁해짐 방지
        out_r[spill_band] = np.clip(out_r[spill_band] + cut * 0.14, 0.0, 255.0)
        out_b[spill_band] = np.clip(out_b[spill_band] + cut * 0.10, 0.0, 255.0)

    # 떨어져 나온 먼지 조각(8px 미만 연결 성분)은 지웁니다. 의도된 반짝이 조각은 48px 이상이라 남습니다.
    n_cc, cc_labels, cc_stats, _ = cv2.connectedComponentsWithStats((alpha > 0).astype(np.uint8), connectivity=8)
    for cc in range(1, n_cc):
        if int(cc_stats[cc, cv2.CC_STAT_AREA]) < 8:
            alpha[cc_labels == cc] = 0.0

    rgba = np.stack(
        [
            np.clip(out_r, 0, 255).astype(np.uint8),
            np.clip(out_g, 0, 255).astype(np.uint8),
            np.clip(out_b, 0, 255).astype(np.uint8),
            np.clip(alpha, 0, 255).astype(np.uint8),
        ],
        axis=-1,
    )

    # 불투명 영역 기준 타이트 크롭 + 여백
    ys, xs = np.where(rgba[:, :, 3] > 8)
    if len(xs) > 0:
        x0 = max(0, int(xs.min()) - pad)
        y0 = max(0, int(ys.min()) - pad)
        x1 = min(w, int(xs.max()) + 1 + pad)
        y1 = min(h, int(ys.max()) + 1 + pad)
        rgba = rgba[y0:y1, x0:x1]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out_path, format="PNG", optimize=True)
    return out_path


def extract_all_ornaments(mods_root: Path, force: bool = False) -> dict[str, Path]:
    """`assets/raw/` 원본 2종에서 `assets/cutout/ornament_*.png` 누끼를 생성합니다.

    파일 이름에 원본 지문을 붙여요. 원본 그림을 고치면 옛 판이 만들어 둔 누끼를 다시 쓰지 않아요.
    """
    raw_dir = mods_root / "assets" / "raw"
    cut_dir = mods_root / "assets" / "cutout"
    mapping = {
        "corner": ("princess_corner.jpg", "ornament_corner"),
        "floral": ("floral_charm.jpg", "ornament_floral"),
    }
    result: dict[str, Path] = {}
    for key, (src_name, dst_name) in mapping.items():
        src = raw_dir / src_name
        if not src.is_file():
            raise FileNotFoundError(f"원본 장식 에셋이 없습니다: {src}")
        dst = cut_dir / f"{dst_name}-{hashlib.sha256(src.read_bytes()).hexdigest()[:8]}.png"
        if force or not dst.is_file():
            chroma_key_extract(src, dst)
        result[key] = dst
    return result


def _tint_ornament(img: Image.Image, theme: str) -> Image.Image:
    """테마 색감에 맞춰 장식(코너·장미) 색조를 조화롭게 보정합니다."""
    if theme == "princess":
        return img.copy()

    rgba = np.array(img.convert("RGBA"))
    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    # OpenCV Hue: 0..179 (핑크/로즈는 150..179 또는 0..14, 골드는 12..28, 올리브 잎은 30..78)
    is_pink = ((h >= 145) | (h <= 12)) & (s > 18)
    is_gold = (h >= 12) & (h <= 30) & (s > 30)
    is_leaf = (h >= 30) & (h <= 82) & (s > 18)

    if theme == "daylight":
        # 핑크 장미 -> 따뜻한 살구/피치 크림 장미, 로즈골드 -> 웜 허니 골드, 잎 -> 맑은 세이지 그린
        h = np.where(is_pink, 14.0 + (h % 18) * 0.25, h)
        s = np.where(is_pink, np.clip(s * 0.78, 0, 255), s)
        v = np.where(is_pink, np.clip(v * 1.03, 0, 255), v)
        h = np.where(is_gold, np.clip(h + 2.5, 0, 179), h)
        h = np.where(is_leaf, np.clip(h + 10.0, 35, 85), h)
        s = np.where(is_leaf, np.clip(s * 0.92, 0, 255), s)
    elif theme == "pastel":
        # 핑크 장미 -> 소프트 라벤더-라일락, 로즈골드 -> 실버 펄 라벤더, 잎 -> 파스텔 민트
        h = np.where(is_pink, 134.0 + (h % 12) * 0.4, h)
        s = np.where(is_pink, np.clip(s * 0.72, 0, 255), s)
        v = np.where(is_pink, np.clip(v * 1.04, 0, 255), v)
        h = np.where(is_gold, 122.0, h)
        s = np.where(is_gold, np.clip(s * 0.34, 0, 255), s)
        v = np.where(is_gold, np.clip(v * 1.08, 0, 255), v)
        h = np.where(is_leaf, np.clip(h + 36.0, 68, 92), h)
        s = np.where(is_leaf, np.clip(s * 0.85, 0, 255), s)
        v = np.where(is_leaf, np.clip(v * 1.06, 0, 255), v)

    hsv_out = np.stack(
        [np.mod(h, 180).astype(np.uint8), np.clip(s, 0, 255).astype(np.uint8), np.clip(v, 0, 255).astype(np.uint8)],
        axis=-1,
    )
    rgb_out = cv2.cvtColor(hsv_out, cv2.COLOR_HSV2RGB)
    out = np.dstack([rgb_out, alpha])
    return Image.fromarray(out, mode="RGBA")


# ---------------------------------------------------------------------------
# 2. 2× 슈퍼샘플링 고급 프레임·버튼·타이머·초상화 프레임 렌더러
# ---------------------------------------------------------------------------


def _vgrad_rgba(
    w: int,
    h: int,
    top_rgba: tuple[int, int, int, int],
    bot_rgba: tuple[int, int, int, int],
) -> Image.Image:
    t = np.linspace(0.0, 1.0, max(1, h), dtype=np.float32)[:, None, None]
    c0 = np.array(top_rgba, dtype=np.float32)[None, None, :]
    c1 = np.array(bot_rgba, dtype=np.float32)[None, None, :]
    col = np.clip(c0 * (1.0 - t) + c1 * t, 0, 255).astype(np.uint8)
    arr = np.broadcast_to(col, (h, w, 4)).copy()
    return Image.fromarray(arr, mode="RGBA")


def _fill_rounded_grad(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    radius: int,
    top_rgba: tuple[int, int, int, int],
    bot_rgba: tuple[int, int, int, int],
) -> None:
    x0, y0, x1, y1 = rect
    rw, rh = max(1, x1 - x0), max(1, y1 - y0)
    grad = _vgrad_rgba(rw, rh, top_rgba, bot_rgba)
    mask = Image.new("L", (rw, rh), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, rw - 1, rh - 1], radius=min(radius, rw // 2, rh // 2), fill=255)
    # 기존 grad alpha와 라운드 마스크 결합
    ga = grad.getchannel("A")
    comb_a = ImageChops.multiply(ga, mask)
    grad.putalpha(comb_a)
    canvas.alpha_composite(grad, (x0, y0))


def _draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: tuple[int, ...]) -> None:
    """4각 반짝이 별을 그립니다."""
    inner = max(1.0, r * 0.24)
    pts = [
        (cx, cy - r),
        (cx + inner, cy - inner),
        (cx + r, cy),
        (cx + inner, cy + inner),
        (cx, cy + r),
        (cx - inner, cy + inner),
        (cx - r, cy),
        (cx - inner, cy - inner),
    ]
    draw.polygon(pts, fill=color)


def _draw_pearl(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, pal: dict[str, Any]) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*pal["metal_lo"], 210))
    ir = max(1.0, r - 1.2)
    draw.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=(*pal["pearl_col"], 255))
    hr = max(0.8, r * 0.38)
    draw.ellipse([cx - ir * 0.5, cy - ir * 0.55, cx - ir * 0.5 + hr, cy - ir * 0.55 + hr], fill=(255, 255, 255, 255))


def _draw_scalloped_lace(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    step: int,
    r: int,
    lace_col: tuple[int, int, int, int],
    trim_col: tuple[int, int, int, int],
) -> None:
    x0, y0, x1, y1 = rect
    d = ImageDraw.Draw(canvas)
    # 상·하단 프릴 레이스
    for xx in range(x0 + r + 8, x1 - r - 6, step):
        d.ellipse([xx - r, y0 - r // 2, xx + r, y0 + r + r // 2], fill=lace_col, outline=trim_col, width=1)
        d.ellipse([xx - r, y1 - r - r // 2, xx + r, y1 + r // 2], fill=lace_col, outline=trim_col, width=1)
    # 좌·우측 프릴 레이스
    for yy in range(y0 + r + 8, y1 - r - 6, step):
        d.ellipse([x0 - r // 2, yy - r, x0 + r + r // 2, yy + r], fill=lace_col, outline=trim_col, width=1)
        d.ellipse([x1 - r - r // 2, yy - r, x1 + r // 2, yy + r], fill=lace_col, outline=trim_col, width=1)


def _paste_fitted(canvas: Image.Image, src: Image.Image, center_xy: tuple[float, float], target_max: int) -> None:
    sw, sh = src.size
    sc = target_max / max(sw, sh)
    nw, nh = max(1, int(round(sw * sc))), max(1, int(round(sh * sc)))
    rs = src.resize((nw, nh), Image.LANCZOS)
    px = int(round(center_xy[0] - nw / 2))
    py = int(round(center_xy[1] - nh / 2))
    canvas.alpha_composite(rs, (px, py))


def _paste_corner_ornament(
    canvas: Image.Image,
    corner_img: Image.Image,
    pos_xy: tuple[int, int],
    target_w: int,
    flip_x: bool = False,
    flip_y: bool = False,
) -> None:
    im = corner_img
    if flip_x:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if flip_y:
        im = im.transpose(Image.FLIP_TOP_BOTTOM)
    sw, sh = im.size
    sc = target_w / sw
    nw, nh = max(1, int(round(sw * sc))), max(1, int(round(sh * sc)))
    rs = im.resize((nw, nh), Image.LANCZOS)
    # 캔버스 밖으로 약간 넘쳐도 안전하게 클리핑 합성
    x0, y0 = pos_xy
    src_x0 = max(0, -x0)
    src_y0 = max(0, -y0)
    dst_x0 = max(0, x0)
    dst_y0 = max(0, y0)
    src_x1 = min(nw, canvas.width - x0)
    src_y1 = min(nh, canvas.height - y0)
    if src_x1 > src_x0 and src_y1 > src_y0:
        crop = rs.crop((src_x0, src_y0, src_x1, src_y1))
        canvas.alpha_composite(crop, (dst_x0, dst_y0))


def _render_dialog_box(
    size: tuple[int, int],
    box_rect: tuple[int, int, int, int],
    pal: dict[str, Any],
    ornaments: dict[str, Image.Image],
    tab_rect: tuple[int, int, int, int] | None = None,
    portrait_center_r: tuple[int, int, int] | None = None,
    compact_top: bool = False,
) -> Image.Image:
    """주력 대화창(对话框0~3, UI/对话框)을 2× 슈퍼샘플링으로 고급스럽게 합성합니다."""
    w, h = size
    S = 2
    canvas = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    bx0, by0, bx1, by1 = [v * S for v in box_rect]

    # 1) 부드러운 파스텔 외곽 섀도
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([bx0 - 2, by0 + 4, bx1 + 2, by1 + 6], radius=24, fill=(*pal["metal_lo"], 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    canvas.alpha_composite(shadow)

    # 2) 테마 스타일별 외곽 레이스/프릴 또는 에디토리얼 이중선
    if pal["style"] in ("lace", "pearl"):
        _draw_scalloped_lace(
            canvas,
            (bx0 + 4, by0 + 4, bx1 - 4, by1 - 4),
            step=22,
            r=8,
            lace_col=pal["lace_col"],
            trim_col=(*pal["metal_mid"], 165),
        )

    # 3) 외곽 크림·파스텔 베젤
    _fill_rounded_grad(
        canvas,
        (bx0, by0, bx1, by1),
        radius=22,
        top_rgba=(*pal["outer_top"], 250),
        bot_rgba=(*pal["outer_bot"], 248),
    )

    d = ImageDraw.Draw(canvas)
    # 외곽 메탈릭 테두리 (로즈골드 / 허니골드 / 실버펄)
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=22, outline=(*pal["metal_mid"], 255), width=4)
    d.rounded_rectangle([bx0 + 4, by0 + 4, bx1 - 4, by1 - 4], radius=19, outline=(*pal["metal_hi"], 235), width=2)

    # 4) 가독성 보장 벨벳 텍스트 패드 (7:1+ 대비 유지, 시뻘건 색 0%)
    inset = 16
    px0, py0, px1, py1 = bx0 + inset, by0 + inset, bx1 - inset, by1 - inset
    _fill_rounded_grad(canvas, (px0, py0, px1, py1), radius=14, top_rgba=pal["pad_top"], bot_rgba=pal["pad_bot"])
    # 벨벳 안쪽 얇은 메탈릭 이중 헤어라인
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([px0, py0, px1, py1], radius=14, outline=(*pal["metal_hi"], 220), width=2)
    d.rounded_rectangle([px0 + 6, py0 + 6, px1 - 6, py1 - 6], radius=11, outline=(*pal["metal_mid"], 120), width=1)

    # 에디토리얼 스타일(daylight)은 안쪽 코너에 우아한 잡지사 브라스 장식선 추가
    if pal["style"] == "editorial":
        cl = 22
        for cx, cy, sx, sy in [(px0 + 14, py0 + 14, 1, 1), (px1 - 14, py0 + 14, -1, 1), (px0 + 14, py1 - 14, 1, -1), (px1 - 14, py1 - 14, -1, -1)]:
            d.line([(cx, cy), (cx + sx * cl, cy)], fill=(*pal["metal_hi"], 210), width=2)
            d.line([(cx, cy), (cx, cy + sy * cl)], fill=(*pal["metal_hi"], 210), width=2)
            _draw_sparkle(d, cx + sx * 6, cy + sy * 6, 4.5, (*pal["sparkle_col"], 220))

    # 5) 화자 이름 탭 (对话框1 좌측 / 对话框2 우측 / 对话框3 좌측)
    if tab_rect is not None:
        tx0, ty0, tx1, ty1 = [v * S for v in tab_rect]
        # 아래 대화창과 자연스럽게 이어지도록 약간 겹치기
        ty1_ext = max(ty1, by0 + 18)
        _fill_rounded_grad(
            canvas,
            (tx0 - 4, ty0, tx1 + 4, ty1_ext),
            radius=16,
            top_rgba=(*pal["outer_top"], 252),
            bot_rgba=(*pal["outer_bot"], 250),
        )
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([tx0 - 4, ty0, tx1 + 4, ty1_ext], radius=16, outline=(*pal["metal_mid"], 255), width=3)
        _fill_rounded_grad(
            canvas,
            (tx0 + 6, ty0 + 8, tx1 - 6, ty1_ext - 6),
            radius=10,
            top_rgba=pal["tab_top"],
            bot_rgba=pal["tab_bot"],
        )
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([tx0 + 6, ty0 + 8, tx1 - 6, ty1_ext - 6], radius=10, outline=(*pal["metal_hi"], 210), width=2)
        _draw_pearl(d, tx0 + 12, (ty0 + ty1_ext) / 2, 5.0, pal)
        _draw_pearl(d, tx1 - 12, (ty0 + ty1_ext) / 2, 5.0, pal)

    # 6) 하단 진주 포인트 + 상단 좌/우 코너 왕관·장미
    d = ImageDraw.Draw(canvas)
    for px in range(bx0 + 60, bx1 - 50, 72):
        _draw_pearl(d, px, by1 - 7, 4.2, pal)

    corner_w = 192 if not compact_top else 156
    # 좌상단 코너 (초상화 프레임이 있으면 겹치지 않도록 우상단 위주)
    if portrait_center_r is None:
        _paste_corner_ornament(canvas, ornaments["corner"], (bx0 - 34, max(0, by0 - 38)), corner_w, flip_x=False, flip_y=False)
    # 우상단 코너 (좌우 반전 — 왕관+장미가 대화창 상단 모서리를 화사하게 감쌈)
    _paste_corner_ornament(canvas, ornaments["corner"], (bx1 - corner_w + 34, max(0, by0 - 38)), corner_w, flip_x=True, flip_y=False)

    # 반짝이 포인트
    d = ImageDraw.Draw(canvas)
    _draw_sparkle(d, bx0 + 30, by1 - 24, 9.0, (*pal["sparkle_col"], 235))
    _draw_sparkle(d, bx1 - 30, by1 - 24, 9.0, (*pal["sparkle_col"], 235))

    # 7) 원형 초상화 프레임 내장 (对话框3 전용)
    if portrait_center_r is not None:
        pcx, pcy, pr = portrait_center_r
        cameo = _render_cameo_frame((pr * 2, pr * 2), pal, ornaments, supersample=1)
        cameo_2x = cameo.resize((pr * 2 * S, pr * 2 * S), Image.LANCZOS)
        canvas.alpha_composite(cameo_2x, ((pcx - pr) * S, (pcy - pr) * S))

    return canvas.resize((w, h), Image.LANCZOS)


def _render_cameo_frame(
    size: tuple[int, int],
    pal: dict[str, Any],
    ornaments: dict[str, Image.Image],
    supersample: int = 2,
) -> Image.Image:
    """원형 초상화 프레임(`对话头像框.png`, 167x166)을 로얄 카메오 브로치로 렌더링합니다."""
    w, h = size
    S = supersample
    cw, ch = w * S, h * S
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    cx, cy = cw / 2.0, ch / 2.0
    outer_r = min(cw, ch) / 2.0 - 4 * S

    # 외곽 레이스 스캘럽
    n_scallops = 28
    sr = 5.5 * S
    for i in range(n_scallops):
        ang = 2 * math.pi * i / n_scallops
        sx = cx + math.cos(ang) * (outer_r - 1.5 * S)
        sy = cy + math.sin(ang) * (outer_r - 1.5 * S)
        d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=pal["lace_col"], outline=(*pal["metal_mid"], 190), width=max(1, S))

    # 외곽 크림·메탈 링
    r1 = outer_r - 2.5 * S
    d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], fill=(*pal["outer_top"], 252), outline=(*pal["metal_mid"], 255), width=3 * S)
    r2 = r1 - 6.5 * S
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(*pal["outer_bot"], 248), outline=(*pal["metal_hi"], 240), width=2 * S)

    # 내부 벨벳 카메오 원판
    r3 = r2 - 4.0 * S
    grad = _vgrad_rgba(int(r3 * 2 + 4), int(r3 * 2 + 4), pal["pad_top"], pal["pad_bot"])
    mask = Image.new("L", grad.size, 0)
    ImageDraw.Draw(mask).ellipse([1, 1, grad.width - 2, grad.height - 2], fill=255)
    grad.putalpha(ImageChops.multiply(grad.getchannel("A"), mask))
    canvas.alpha_composite(grad, (int(cx - grad.width / 2), int(cy - grad.height / 2)))
    d = ImageDraw.Draw(canvas)
    d.ellipse([cx - r3, cy - r3, cx + r3, cy + r3], outline=(*pal["metal_hi"], 235), width=max(1, int(1.8 * S)))

    # 링 둘레 진주 비즈 16개
    r_pearl = (r1 + r2) / 2.0
    for i in range(16):
        ang = 2 * math.pi * i / 16
        px = cx + math.cos(ang) * r_pearl
        py = cy + math.sin(ang) * r_pearl
        _draw_pearl(d, px, py, 2.7 * S, pal)

    # 좌상단 작은 꽃 브로치 포인트
    _paste_fitted(canvas, ornaments["floral"], (cx - r1 * 0.64, cy - r1 * 0.64), int(34 * S))
    _draw_sparkle(d, cx + r1 * 0.68, cy - r1 * 0.65, 5.5 * S, (*pal["sparkle_col"], 240))

    if S > 1:
        return canvas.resize((w, h), Image.LANCZOS)
    return canvas


def _render_namebox(size: tuple[int, int], pal: dict[str, Any]) -> Image.Image:
    """단독 화자 이름표(`Graphics/UI/姓名框.png`, 157x62)."""
    w, h = size
    S = 2
    canvas = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    x0, y0, x1, y1 = 8, 12, w * S - 8, h * S - 12
    _fill_rounded_grad(canvas, (x0, y0, x1, y1), radius=18, top_rgba=(*pal["outer_top"], 250), bot_rgba=(*pal["outer_bot"], 248))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x0, y0, x1, y1], radius=18, outline=(*pal["metal_mid"], 255), width=4)
    _fill_rounded_grad(canvas, (x0 + 10, y0 + 10, x1 - 10, y1 - 10), radius=12, top_rgba=pal["tab_top"], bot_rgba=pal["tab_bot"])
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x0 + 10, y0 + 10, x1 - 10, y1 - 10], radius=12, outline=(*pal["metal_hi"], 220), width=2)
    _draw_pearl(d, x0 + 14, (y0 + y1) / 2, 5.5, pal)
    _draw_pearl(d, x1 - 14, (y0 + y1) / 2, 5.5, pal)
    return canvas.resize((w, h), Image.LANCZOS)


def _render_livestream_dialog(
    size: tuple[int, int],
    pal: dict[str, Any],
    variant: int = 0,
) -> Image.Image:
    """생방송 대화창(`Graphics/Half/直播对话框0~2.png`, 960x161)."""
    w, h = size
    S = 2
    canvas = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    x0, y0, x1, y1 = 40, 2, (w - 22) * S, (h - 2) * S
    split_y = 82  # y=41 * 2

    # 전체 카드 베젤
    _fill_rounded_grad(canvas, (x0, y0, x1, y1), radius=18, top_rgba=(*pal["outer_top"], 250), bot_rgba=(*pal["outer_bot"], 248))
    # 본문 벨벳 영역
    _fill_rounded_grad(canvas, (x0 + 8, split_y, x1 - 8, y1 - 8), radius=12, top_rgba=pal["pad_top"], bot_rgba=pal["pad_bot"])
    # 상단 헤더 파스텔 띠
    _fill_rounded_grad(
        canvas,
        (x0 + 8, y0 + 8, x1 - 8, split_y - 4),
        radius=12,
        top_rgba=(*pal["accent_mid"], 238),
        bot_rgba=(*pal["pad_top"][:3], 235),
    )

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x0, y0, x1, y1], radius=18, outline=(*pal["metal_mid"], 255), width=4)
    d.line([(x0 + 10, split_y - 2), (x1 - 10, split_y - 2)], fill=(*pal["metal_hi"], 240), width=3)

    # variant 1(좌 화자 강조) / variant 2(우 화자 강조)
    if variant == 1:
        _fill_rounded_grad(canvas, (50, 10, 302, 72), radius=12, top_rgba=(*pal["outer_top"], 235), bot_rgba=(*pal["outer_bot"], 225))
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([50, 10, 302, 72], radius=12, outline=(*pal["metal_hi"], 255), width=3)
    elif variant == 2:
        _fill_rounded_grad(canvas, (1614, 10, 1866, 72), radius=12, top_rgba=(*pal["outer_top"], 235), bot_rgba=(*pal["outer_bot"], 225))
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([1614, 10, 1866, 72], radius=12, outline=(*pal["metal_hi"], 255), width=3)

    d = ImageDraw.Draw(canvas)
    _draw_sparkle(d, x0 + 30, split_y + 24, 7.5, (*pal["sparkle_col"], 220))
    _draw_sparkle(d, x1 - 30, split_y + 24, 7.5, (*pal["sparkle_col"], 220))
    return canvas.resize((w, h), Image.LANCZOS)


def _render_ghostking_dialog(size: tuple[int, int], pal: dict[str, Any]) -> Image.Image:
    """귀왕 스탠딩 씬 대화띠(`Graphics/Half/鬼王立绘/对话框.png`, 960x540, y=393..443)."""
    w, h = size
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y0, y1 = 393, 444
    bar = _vgrad_rgba(w, y1 - y0, (*pal["pad_top"][:3], 172), (*pal["pad_bot"][:3], 184))
    canvas.alpha_composite(bar, (0, y0))
    d = ImageDraw.Draw(canvas)
    d.line([(0, y0), (w - 1, y0)], fill=(*pal["metal_hi"], 225), width=2)
    d.line([(0, y0 + 3), (w - 1, y0 + 3)], fill=(*pal["metal_mid"], 130), width=1)
    d.line([(0, y1 - 1), (w - 1, y1 - 1)], fill=(*pal["metal_hi"], 225), width=2)
    d.line([(0, y1 - 4), (w - 1, y1 - 4)], fill=(*pal["metal_mid"], 130), width=1)
    for x in (28, w - 28):
        _draw_sparkle(d, x, (y0 + y1) / 2, 6.0, (*pal["sparkle_col"], 220))
    return canvas


def _render_choice_card(
    size: tuple[int, int],
    box_rect: tuple[int, int, int, int],
    pal: dict[str, Any],
    hover: bool = False,
    sheer: bool = False,
) -> Image.Image:
    """선택지 카드(`选项框A/B`, `选项框2A/B`, `短选项框A/B`, `番外按钮A/B`, `UI/气泡`)를 렌더링합니다."""
    w, h = size
    S = 2
    canvas = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    x0, y0, x1, y1 = [v * S for v in box_rect]

    if sheer:
        # 번외 버튼(원본 alpha=3 히트박스): 배경 글자/아트를 가리지 않는 투명 크리스탈 테두리
        _fill_rounded_grad(
            canvas,
            (x0, y0, x1, y1),
            radius=18,
            top_rgba=(*pal["outer_top"], 32),
            bot_rgba=(*pal["outer_bot"], 26),
        )
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([x0, y0, x1, y1], radius=18, outline=(*pal["metal_mid"], 195), width=3)
        d.rounded_rectangle([x0 + 5, y0 + 5, x1 - 5, y1 - 5], radius=14, outline=(*pal["metal_hi"], 145), width=1)
        _draw_sparkle(d, x0 + 20, (y0 + y1) / 2, 7.0, (*pal["sparkle_col"], 210))
        _draw_sparkle(d, x1 - 20, (y0 + y1) / 2, 7.0, (*pal["sparkle_col"], 210))
        return canvas.resize((w, h), Image.LANCZOS)

    # 호버 B: 화사한 골드/펄 외곽 글로우
    if hover:
        glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rounded_rectangle([max(2, x0 - 8), max(2, y0 - 6), min(w * S - 3, x1 + 8), min(h * S - 3, y1 + 6)], radius=24, fill=(*pal["glow_col"], 170))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=7))
        canvas.alpha_composite(glow)

    # 크림·파스텔 외곽 카드
    top_outer = pal["pastel_btn_hover"] if hover else pal["outer_top"]
    bot_outer = pal["outer_top"] if hover else pal["outer_bot"]
    _fill_rounded_grad(canvas, (x0, y0, x1, y1), radius=20, top_rgba=(*top_outer, 250), bot_rgba=(*bot_outer, 246))

    d = ImageDraw.Draw(canvas)
    border_col = pal["glow_col"] if hover else pal["metal_mid"]
    d.rounded_rectangle([x0, y0, x1, y1], radius=20, outline=(*border_col, 255), width=4 if hover else 3)

    # 내부 벨벳 텍스트 패드 (선택지 밝은 글자 $26 가독성 100% 보장)
    ins = 10
    if hover:
        # 호버 시 살짝 화사해진 로즈/허니/라벤더 벨벳
        in_top = tuple(min(255, c + 24) for c in pal["pad_top"][:3]) + (228,)
        in_bot = tuple(min(255, c + 16) for c in pal["pad_bot"][:3]) + (236,)
    else:
        in_top = pal["pad_top"]
        in_bot = pal["pad_bot"]
    _fill_rounded_grad(canvas, (x0 + ins, y0 + ins, x1 - ins, y1 - ins), radius=14, top_rgba=in_top, bot_rgba=in_bot)

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        [x0 + ins, y0 + ins, x1 - ins, y1 - ins],
        radius=14,
        outline=(*(pal["sparkle_col"] if hover else pal["metal_hi"]), 235),
        width=2,
    )

    # 좌우 포인트 (진주 / 호버 반짝이 — 중앙 선택지 텍스트 영역을 넉넉히 비워둠)
    cy = (y0 + y1) / 2.0
    if hover:
        _draw_pearl(d, x0 + 18, cy, 6.4, pal)
        _draw_pearl(d, x1 - 18, cy, 6.4, pal)
        _draw_sparkle(d, x0 + 42, y0 + 14, 8.0, (*pal["sparkle_col"], 250))
        _draw_sparkle(d, x1 - 42, y1 - 14, 8.0, (*pal["sparkle_col"], 250))
        _draw_sparkle(d, (x0 + x1) / 2, y0 + 7, 7.0, (*pal["glow_col"], 245))
    else:
        _draw_pearl(d, x0 + 18, cy, 5.2, pal)
        _draw_pearl(d, x1 - 18, cy, 5.2, pal)
        _draw_sparkle(d, x0 + 34, cy, 4.8, (*pal["metal_hi"], 200))
        _draw_sparkle(d, x1 - 34, cy, 4.8, (*pal["metal_hi"], 200))

    out = canvas.resize((w, h), Image.LANCZOS)
    if hover:
        # 호버 글로우가 캔버스 끝에서 알파 ~40% 인 채로 뚝 잘려 네모난 경계가 보이던 것을,
        # 바깥 3px 에서 0 으로 부드럽게 떨어뜨립니다(카드 테두리는 끝에서 3px 이상 안쪽이라 영향 없음).
        arr = np.array(out, dtype=np.float32)
        yy = np.minimum(np.arange(h), np.arange(h)[::-1]).astype(np.float32)[:, None]
        xx = np.minimum(np.arange(w), np.arange(w)[::-1]).astype(np.float32)[None, :]
        ramp = np.clip((np.minimum(yy, xx) + 0.5) / 3.0, 0.0, 1.0)
        arr[:, :, 3] *= ramp
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")
    return out


def _render_dm_bubble(size: tuple[int, int], pal: dict[str, Any]) -> Image.Image:
    """개인 DM 말풍선(`Graphics/UI/气泡.png`, 476x56) 전용 렌더러.

    엔진이 여러 줄 DM 메시지를 그릴 때 상단/중단 슬라이스를 세로로 크게 늘려도
    윗줄·아랫줄 어디서나 균일하게 어두운 바탕이 유지되어 흰/연회색 글자 명암비 ≥ 7:1을 보장합니다.
    - 상단 크림 띠·광택·그라데이션·내부 장식 완전 금지!
    - 최외곽 1~2px만 얇은 메탈릭 테두리, 내부 `y=2..h-3` 전 행은 100% 균일한 단색 짙은 본체.
    """
    w, h = size
    bg = pal["dm_bubble_bg"]
    border = pal["dm_bubble_border"]

    arr = np.zeros((h, w, 4), dtype=np.uint8)
    # 1) 내부 전체를 100% 균일한 단색 짙은 본체로 채움
    arr[:, :, 0] = bg[0]
    arr[:, :, 1] = bg[1]
    arr[:, :, 2] = bg[2]
    arr[:, :, 3] = 248

    # 2) 최외곽 1px 소프트 AA 림 + 바로 안쪽 1px 얇은 메탈릭 테두리 (총 2px 이내)
    arr[1, 1 : w - 1] = (*border, 245)
    arr[h - 2, 1 : w - 1] = (*border, 245)
    arr[1 : h - 1, 1] = (*border, 245)
    arr[1 : h - 1, w - 2] = (*border, 245)

    arr[0, 1 : w - 1] = (*border, 150)
    arr[h - 1, 1 : w - 1] = (*border, 150)
    arr[1 : h - 1, 0] = (*border, 150)
    arr[1 : h - 1, w - 1] = (*border, 150)

    # 4 모서리 1~2px 부드러운 라운드 AA
    for cy, cx in ((0, 0), (0, w - 1), (h - 1, 0), (h - 1, w - 1)):
        arr[cy, cx] = (*border, 36)
    for cy, cx in ((0, 1), (1, 0), (0, w - 2), (1, w - 1), (h - 1, 1), (h - 2, 0), (h - 1, w - 2), (h - 2, w - 1)):
        arr[cy, cx] = (*border, 165)

    return Image.fromarray(arr, mode="RGBA")


def _recolor_friendly_tip(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """조작 안내 노트(`Graphics/Half/贴心提示.png`, 960x540) 전용 고가독성 밝은 종이 노트 렌더러.

    원본 구조:
      - 노트 바깥 여백: RGBA(0, 0, 0, 128) 반투명 딤
      - 노트 종이 바탕: RGB(44, 48, 59)
      - 한국어 안내 본문: RGB(128, 128, 128)
      - 내부 사각 테두리 & 펀치 구멍: RGB(0, 0, 0, 255)
      - 좌측 스프링 링: 빨간색(R > 120)
    변환 결과:
      - 밝은 테마 종이(`tip_paper`) + 짙고 선명한 잉크 본문(`tip_ink`, 명암비 ~15:1)
      - 메탈릭 노트 테두리·스프링 링 + 부드러운 반투명 바깥 딤 유지
    """
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    h, w, _ = rgba.shape
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.35)

    paper = np.array(pal["tip_paper"], dtype=np.float32)
    ink = np.array(pal["tip_ink"], dtype=np.float32)
    metal_mid = np.array(pal["metal_mid"], dtype=np.float32)
    metal_lo = np.array(pal["metal_lo"], dtype=np.float32)
    velvet_bg = np.array(pal["velvet_bg"], dtype=np.float32)

    # 아주 은은한 종이 결 세로 톤(±1.5% 이내로 명암비 저하 0)
    vgrad = np.linspace(1.008, 0.985, max(1, h), dtype=np.float32)[:, None, None]
    paper_grad = np.clip(paper[None, None, :] * vgrad, 0, 255)

    # 1) 기본: 노트 종이(luma ~ 48) -> 밝은 종이, 한국어 본문 회색 글자(luma ~ 128) -> 진한 잉크
    t_text = np.clip((luma - 62.0) / (122.0 - 62.0), 0.0, 1.0)
    out_rgb = paper_grad * (1.0 - t_text[:, :, None]) + ink[None, None, :] * t_text[:, :, None]

    # 2) 불투명 순검정(luma < 18, alpha >= 210): 내부 사각 테두리 및 좌측 펀치 구멍
    is_opaque_black = (luma < 18.0) & (a >= 210.0) & (red_ex < 20.0)
    x_grid = np.arange(w)[None, :]
    frame_col = metal_lo * 0.65 + metal_mid * 0.35
    hole_col = velvet_bg * 0.55 + metal_lo * 0.45
    blk_target = np.where((x_grid < 72)[:, :, None], hole_col[None, None, :], frame_col[None, None, :])
    blk_w = np.where(is_opaque_black, np.clip((18.0 - luma) / 14.0, 0.0, 1.0), 0.0)
    out_rgb = out_rgb * (1.0 - blk_w[:, :, None]) + blk_target * blk_w[:, :, None]

    # 3) 노트 바깥 반투명 딤(alpha <= 150 & luma < 20): 부드러운 테마 다크 딤 유지
    is_outer_scrim = (a <= 150.0) & (luma < 20.0) & (red_ex < 20.0)
    out_rgb = np.where(is_outer_scrim[:, :, None], velvet_bg[None, None, :] * 0.72, out_rgb)

    # 4) 좌측 빨간 스프링 링 -> 우아한 메탈릭/로즈골드·허니골드·실버펄 스프링 링
    red_w = np.clip(red_ex / 55.0, 0.0, 1.0) * (r > 38.0).astype(np.float32)
    ring_shade = np.clip(r / 185.0, 0.55, 1.15)[:, :, None]
    ring_col = np.clip((metal_mid * 0.72 + np.array(pal["accent_mid"], dtype=np.float32) * 0.28)[None, None, :] * ring_shade, 0, 255)
    out_rgb = out_rgb * (1.0 - red_w[:, :, None]) + ring_col * red_w[:, :, None]

    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)])
    return Image.fromarray(out, mode="RGBA")


def _recolor_got_it_button(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """`Graphics/Half/我知道了.png`('알겠어요' 세로 버튼, 72x250) 전용 고대비 잉크 렌더러.

    밝은 종이 노트(`贴心提示.png`) 위에 겹쳐지므로, 검은 글자('알','요')는 `tip_ink`,
    빨간 글자('겠','어')는 진한 테마 강조 잉크(`tip_accent_ink`)로 변환해 4글자 모두 ≥ 7.7:1 명암비를 보장합니다.
    """
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    red_ex = np.maximum(0.0, r - np.maximum(g, b) * 1.35)
    red_w = np.clip(red_ex / 60.0, 0.0, 1.0) * (r > 40.0).astype(np.float32)

    ink = np.array(pal["tip_ink"], dtype=np.float32)
    accent_ink = np.array(pal["tip_accent_ink"], dtype=np.float32)
    out_rgb = ink[None, None, :] * (1.0 - red_w[:, :, None]) + accent_ink[None, None, :] * red_w[:, :, None]
    return Image.fromarray(np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)]), mode="RGBA")


def _render_timer_pips(size: tuple[int, int], pal: dict[str, Any], filled: bool) -> Image.Image:
    """제한시간 게이지(`Graphics/Other/限时条A/B.png`, 284x36 — 6개 원형 핍 정확 좌표 유지)."""
    w, h = size
    S = 3
    canvas = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    centers = [(17.5, 17.5), (67.5, 17.5), (116.5, 17.5), (166.5, 17.5), (216.5, 17.5), (265.5, 17.5)]
    r_out = 15.8 * S
    r_in = 12.2 * S

    for cx0, cy0 in centers:
        cx, cy = cx0 * S, cy0 * S
        if not filled:
            # 限时条A: 속이 빈 로즈골드/허니골드/실버펄 링
            d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], outline=(*pal["metal_mid"], 245), width=int(3.2 * S))
            d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], outline=(*pal["metal_hi"], 220), width=int(1.4 * S))
            # 4방 미세 진주 점
            for dx, dy in [(0, -r_out + S), (0, r_out - S), (-r_out + S, 0), (r_out - S, 0)]:
                d.ellipse([cx + dx - 1.8 * S, cy + dy - 1.8 * S, cx + dx + 1.8 * S, cy + dy + 1.8 * S], fill=(*pal["pearl_col"], 245))
        else:
            # 限时条B: 찬란하게 빛나는 로즈핑크/앰버골드/민트펄 보석
            d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=(*pal["metal_mid"], 255), outline=(*pal["metal_hi"], 255), width=int(1.6 * S))
            r_gem = r_out - 2.6 * S
            d.ellipse([cx - r_gem, cy - r_gem, cx + r_gem, cy + r_gem], fill=(*pal["gem_lo"], 255))
            r_mid = r_gem - 2.0 * S
            d.ellipse([cx - r_mid, cy - r_mid - 0.8 * S, cx + r_mid, cy + r_mid - 0.8 * S], fill=(*pal["gem_main"], 255))
            # 상단 광택 하이라이트 + 작은 반짝이
            d.ellipse(
                [cx - r_mid * 0.65, cy - r_mid * 0.78, cx + r_mid * 0.35, cy - r_mid * 0.05],
                fill=(*pal["gem_hi"], 210),
            )
            _draw_sparkle(d, cx + r_mid * 0.35, cy - r_mid * 0.35, 3.8 * S, (255, 255, 255, 245))

    return canvas.resize((w, h), Image.LANCZOS)


# ---------------------------------------------------------------------------
# 3. 한글 글자 보존 스마트 리컬러링 엔진 (포럼 · 메뉴 · 시스템 UI · 帖子 35종 · 한글 버튼 64종)
# ---------------------------------------------------------------------------


def _solid_regions(mask: np.ndarray, open_k: int, min_area: int, min_solidity: float, max_hole: int = 520) -> np.ndarray:
    """마스크에서 '속이 찬 덩어리'(버튼·탭·원)만 골라, 글자 자리의 작은 구멍을 메운 영역 마스크를 돌려줍니다.

    얇은 선(목록 틀·검색창 테두리)은 열림 연산으로 떨어져 나가고, 큰 구멍(틀 안쪽)은 메우지 않습니다.
    """
    m8 = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    contours, hier = cv2.findContours(m8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is not None:
        for c, hinfo in zip(contours, hier[0]):
            if hinfo[3] >= 0 and cv2.contourArea(c) <= max_hole:
                cv2.drawContours(m8, [c], -1, 1, thickness=cv2.FILLED)
    opened = cv2.morphologyEx(m8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (open_k, open_k)))
    out = np.zeros_like(m8)
    contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for c in contours:
        area = cv2.contourArea(c)
        if area < min_area:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        if area / float(max(1, bw * bh)) < min_solidity:
            continue
        cv2.drawContours(out, [c], -1, 1, thickness=cv2.FILLED)
    return out > 0


def _smoothstep(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / max(1e-6, hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _recolor_forum_light(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """`论坛主页*.jpg`, `帖子界面.png` — 어두운 배경을 밝은 크림/파스텔로 전환하며 한글 글자를 또렷하게 보존합니다.

    원본 구조(실측):
      - 검정 바탕 + 어두운 청록 점묘/심장 워터마크
      - 밝은 빨강 채움 버튼(검색·로그인·쪽지·글쓰기·뒤로·댓글) 안에 **검은** 한글
      - 어두운 빨강 채움 탭(홈·인기·생방송·내 정보) 안에 **밝은 빨강** 한글
      - 얇은 빨강 선(목록 틀·검색창·화살표)과 붉은 붓글씨 로고
    영역을 먼저 나눈 뒤(버튼 / 탭 / 그 밖), 영역마다 '채움 ↔ 글자' 두 색 사이만 부드럽게 보간합니다.
    상자 필터로 번진 마스크를 쓰지 않으므로 글자 둘레에 검은 후광이 생기지 않습니다.
    """
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.32)
    red_w = np.clip(red_ex / 48.0, 0.0, 1.0) * (r > 30.0).astype(np.float32)

    paper = np.array(pal["paper_bg"], dtype=np.float32)
    paper_alt = np.array(pal["paper_alt"], dtype=np.float32)
    pastel_btn = np.array(pal["pastel_btn"], dtype=np.float32)
    accent_mid = np.array(pal["accent_mid"], dtype=np.float32)
    accent_ink = np.array(pal["accent_ink"], dtype=np.float32)
    dark_ink = np.array(pal["dark_ink"], dtype=np.float32)
    teal_t = np.array(pal["teal_target"], dtype=np.float32)
    white = np.array([255.0, 252.0, 254.0], dtype=np.float32)

    is_red = red_w > 0.5
    any_red = is_red & (r > 55.0)

    # --- 영역 나누기: 빨강으로 속이 찬 덩어리(버튼·탭·원) ---
    region = _solid_regions(any_red, open_k=9, min_area=600, min_solidity=0.68)
    # 붓글씨 로고의 닫힌 획(구멍이 메워져 덩어리처럼 보이는 곳)은 빨강 비율이 낮으므로 버튼·탭에서 뺍니다(실측: 로고 0.64, 버튼·탭 0.89 이상).
    n_reg, reg_labels = cv2.connectedComponents(region.astype(np.uint8), connectivity=8)
    for lab in range(1, n_reg):
        comp = reg_labels == lab
        if float(any_red[comp].mean()) < 0.80:
            region &= ~comp
    # 밝은 무채색 덩어리(꽃잎 등) — 그 안과 둘레의 검은 선은 잉크로 남깁니다.
    neutral = (np.abs(r - g) < 26.0) & (np.abs(g - b) < 26.0)
    pale = (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)) < 62.0
    bright_blob = _solid_regions(pale & (luma > 150.0), open_k=5, min_area=420, min_solidity=0.35)
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    bright_near = cv2.dilate(bright_blob.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0

    def soft(m: np.ndarray) -> np.ndarray:
        return cv2.GaussianBlur(m.astype(np.float32), (0, 0), 0.8)[:, :, None]

    # --- 그 밖(검정 바탕): 밝은 종이 + 청록 워터마크 + 붉은 선/로고 ---
    luma_s = cv2.GaussianBlur(luma, (0, 0), 2.2)  # JPEG 잡음·점묘를 그대로 증폭하지 않도록 부드럽게
    t_lum = np.clip(luma_s / 170.0, 0.0, 1.0)[:, :, None]
    base_rgb = paper[None, None, :] * (1.0 - 0.55 * t_lum) + paper_alt[None, None, :] * (0.55 * t_lum)
    teal_w = cv2.GaussianBlur(np.clip((max_gb - r) / 40.0, 0.0, 1.0) * np.clip(luma / 110.0, 0.0, 1.0), (0, 0), 1.0)[:, :, None]
    base_rgb = base_rgb * (1.0 - teal_w * 0.50) + teal_t[None, None, :] * (teal_w * 0.50)
    line_w = (red_w * _smoothstep(r, 24.0, 92.0))[:, :, None]
    out_rgb = base_rgb * (1.0 - line_w) + accent_ink[None, None, :] * line_w
    # 어두운 바탕 위 가늘고 밝은 무채색·청록 선(돋보기, 흐린 탭의 글자)은 잉크로 남깁니다.
    tophat = cv2.morphologyEx(luma, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7)))
    thin_w = (_smoothstep(tophat, 26.0, 66.0) * (1.0 - red_w) * (~bright_near).astype(np.float32) * 0.9)[:, :, None]
    out_rgb = out_rgb * (1.0 - thin_w) + dark_ink[None, None, :] * thin_w
    # 밝은 무채색(꽃잎·흰 장식)은 크림 화이트, 그 둘레 검은 선은 잉크
    white_w = (_smoothstep(luma, 150.0, 215.0) * pale * soft(bright_blob)[:, :, 0] * (1.0 - red_w))[:, :, None]
    out_rgb = out_rgb * (1.0 - white_w) + white[None, None, :] * white_w
    blob_ink = (soft(bright_near)[:, :, 0] * (1.0 - _smoothstep(luma, 28.0, 80.0)) * (1.0 - red_w))[:, :, None]
    out_rgb = out_rgb * (1.0 - blob_ink) + dark_ink[None, None, :] * blob_ink

    # --- 빨강 덩어리: 덩어리마다 채움 밝기(중앙값)를 재고, 그보다 훨씬 밝거나 어두운 화소만 글자로 봅니다 ---
    #   탭(어두운 빨강 채움 + 밝은 빨강 글자) → 진한 파스텔 채움 + 진한 잉크 글자 (점무늬·홈은 채움으로 흡수)
    #   버튼(밝은 빨강 채움 + 검은 글자)     → 파스텔 채움 + 진한 잉크 글자 (원 안 결 무늬는 채움으로 흡수)
    tab_fill = pastel_btn * 0.50 + accent_mid * 0.50
    btn_fill = pastel_btn * 0.74 + accent_mid * 0.26
    n_lab, labels = cv2.connectedComponents(region.astype(np.uint8), connectivity=8)
    for lab in range(1, n_lab):
        comp = labels == lab
        inner = cv2.erode(comp.astype(np.uint8), k5) > 0  # 가장자리 2px 는 글자로 보지 않음(경계 띠 방지)
        if int(inner.sum()) < 40:
            continue
        fill_r = float(np.median(r[inner & is_red])) if np.any(inner & is_red) else 120.0
        bright_frac = float((r[inner] > fill_r + 70.0).mean())
        inner_s = cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 0.8)
        if bright_frac >= 0.02 and fill_r < 150.0:
            text_w = _smoothstep(r, fill_r + 40.0, fill_r + 96.0) * inner_s
            fill = tab_fill
        else:
            text_w = (1.0 - _smoothstep(r, fill_r * 0.22, fill_r * 0.62)) * inner_s
            fill = btn_fill
        comp_rgb = fill[None, None, :] * (1.0 - text_w[:, :, None]) + dark_ink[None, None, :] * text_w[:, :, None]
        m = soft(comp)
        out_rgb = out_rgb * (1.0 - m) + comp_rgb * m
    rim = region & ~(cv2.erode(region.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))) > 0)
    rim_w = soft(rim) * 0.85
    out_rgb = out_rgb * (1.0 - rim_w) + accent_ink[None, None, :] * rim_w

    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)])
    return Image.fromarray(out, mode="RGBA")


def _recolor_velvet_canvas(img: Image.Image, pal: dict[str, Any], red_mode: str = "bright") -> Image.Image:
    """어두운 캔버스 위 게임 밝은 글자($18/$26)가 출력되는 메뉴·저장·회고·상점·마이페이지 리컬러."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.35)
    red_w = np.clip(red_ex / 60.0, 0.0, 1.0) * (r > 35.0).astype(np.float32)

    velvet = np.array(pal["velvet_bg"], dtype=np.float32)
    velvet_hi = np.array(pal["velvet_hi"], dtype=np.float32)
    light_ink = np.array(pal["light_ink"], dtype=np.float32)
    accent_mid = np.array(pal["accent_mid"], dtype=np.float32)
    outer_top = np.array(pal["outer_top"], dtype=np.float32)
    metal = np.array(pal["metal_mid"], dtype=np.float32)

    # 1) 검정~중간 회색 -> 우아한 테마 벨벳 ~ 파스텔 화이트 (흰 글자·꽃잎 도안 100% 보존!)
    t = np.clip(luma / 225.0, 0.0, 1.0)
    # 저휘도(0..40)는 벨벳, 고휘도(180..255)는 크림 화이트로 부드러운 S커브
    white_preserve = np.clip((luma - 155.0) / 70.0, 0.0, 1.0)
    neutral_rgb = velvet[None, None, :] * (1.0 - t[:, :, None] * 0.35) + velvet_hi[None, None, :] * (t[:, :, None] * 0.35)
    neutral_rgb = neutral_rgb * (1.0 - white_preserve[:, :, None]) + outer_top[None, None, :] * white_preserve[:, :, None]

    # 2) 빨간 영역 처리
    if red_mode == "badge":
        # 상품 상세(商品详情.png): 빨간 원 위에 흰 한글("상품 상세")이 있으므로 중간 톤 테마 배지로 유지
        # 배지 위 밝은 글자(크림 화이트)와 4.5:1 이상이 되도록 배지 색을 강조 잉크 쪽으로 내립니다
        # (전: accent_mid 단독 → 흰 글자 대비 공주 4.0 / 햇살 3.2 / 파스텔 3.9).
        badge_col = accent_mid * 0.35 + np.array(pal["accent_ink"], dtype=np.float32) * 0.65
        red_target = badge_col[None, None, :] * (0.86 + 0.14 * np.clip(r / 180.0, 0.0, 1.0))[:, :, None]
        # 배지 위 회색~흰색 글자는 중간 회색으로 남기지 않고 크림 화이트까지 끌어올립니다.
        white_preserve = np.maximum(white_preserve, _smoothstep(luma, 96.0, 150.0) * (1.0 - red_w))
        neutral_rgb = neutral_rgb * (1.0 - white_preserve[:, :, None]) + outer_top[None, None, :] * white_preserve[:, :, None]
    else:
        # 메뉴·저장·회고·상점·마이페이지: 빨간 헤더/테두리/글자 -> 화사한 파스텔/로즈골드 강조
        is_red_u8 = (red_w > 0.35).astype(np.float32)
        local_red = cv2.boxFilter(is_red_u8, -1, (19, 19), normalize=True)
        # 굵은 상단 헤더 바는 파스텔 로즈/크림-메탈, 얇은 글자("메뉴", "저장 기록")는 밝은 크림 핑크로 또렷하게!
        is_bar = np.clip((local_red - 0.55) / 0.20, 0.0, 1.0)
        bar_col = np.array(pal["pastel_btn"], dtype=np.float32) * 0.72 + metal * 0.28
        red_target = light_ink[None, None, :] * (1.0 - is_bar[:, :, None]) + bar_col[None, None, :] * is_bar[:, :, None]

    out_rgb = neutral_rgb * (1.0 - red_w[:, :, None]) + red_target * red_w[:, :, None]

    # 빨간 헤더 바 안의 검은 글자(있다면) 보존
    is_black = ((luma < 32.0) & (red_w < 0.25) & (a > 20.0)).astype(np.float32)
    local_red_btn = cv2.boxFilter((red_w > 0.35).astype(np.float32), -1, (15, 15), normalize=True)
    if red_mode != "badge":
        dark_in_bar = is_black * np.clip((local_red_btn - 0.30) / 0.18, 0.0, 1.0)
        dark_ink = np.array(pal["dark_ink"], dtype=np.float32)
        out_rgb = out_rgb * (1.0 - dark_in_bar[:, :, None]) + dark_ink[None, None, :] * dark_in_bar[:, :, None]

    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)])
    return Image.fromarray(out, mode="RGBA")


def _red_mask(rgba: np.ndarray) -> np.ndarray:
    """붉은 화소인지(0/1). 저장 칸·화살표·쪽지 틀은 붉은색 하나로만 그려져 있어요."""
    r, g, b, a = (rgba[:, :, i].astype(np.float32) for i in range(4))
    return ((r > 35.0) & (r > np.maximum(g, b) * 1.35) & (a > 20.0)).astype(np.uint8)


def _recolor_page_arrow(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """저장·상점 화면의 쪽 넘김 화살표 → 벨벳 위에서 보이는 밝은 강조색. 모양(투명도)은 그대로예요."""
    rgba = np.array(img.convert("RGBA"))
    rgba[:, :, :3] = pal["light_ink"]
    return Image.fromarray(rgba, mode="RGBA")


def _recolor_save_slot(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """저장 칸: 얇은 틀과 띠 테두리는 메탈, 띠 속은 짙은 벨벳. 띠 위의 날짜·이름은 게임이 밝은 글자로 써요."""
    rgba = np.array(img.convert("RGBA"))
    inside = cv2.erode(_red_mask(rgba), np.ones((3, 3), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
    band = tuple(int(v * 0.62) for v in pal["velvet_bg"])
    rgba[:, :, :3] = np.where(inside[:, :, None], np.array(band, np.uint8), np.array(pal["metal_mid"], np.uint8))
    return Image.fromarray(rgba, mode="RGBA")


def _recolor_dm_frame(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """쪽지 화면: 붉은 틀만 바꾸고 넓은 검은 바탕은 원작 그대로 둬요. 이야기가 그 위에 붉은 글자를 얹거든요."""
    src = np.array(img.convert("RGBA"))
    out = np.array(_recolor_velvet_canvas(img, pal, red_mode="bright"))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(1 - _red_mask(src), connectivity=4)
    wide = np.isin(labels, np.flatnonzero(stats[:, cv2.CC_STAT_AREA] > 2000)) & (labels > 0)
    out[wide] = src[wide]
    return Image.fromarray(out, mode="RGBA")


def _recolor_light_panel(img: Image.Image, pal: dict[str, Any], hover: bool = False) -> Image.Image:
    """빨간 바탕 + 검은 한글 글자 패널(`设置.png`, `取名.png`, `封面/*.png`, `我知道了.png`, `商品A/B`, `已购/未上`)."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.32)
    red_w = np.clip(red_ex / 55.0, 0.0, 1.0) * (r > 32.0).astype(np.float32)

    panel_col = np.array(pal["pastel_btn_hover"] if hover else pal["pastel_btn"], dtype=np.float32)
    outer_top = np.array(pal["outer_top"], dtype=np.float32)
    dark_ink = np.array(pal["dark_ink"], dtype=np.float32)
    metal = np.array(pal["metal_mid"], dtype=np.float32)

    # 세로 은은한 크림 그라데이션 가미
    h = rgba.shape[0]
    vgrad = np.linspace(1.04, 0.94, max(1, h), dtype=np.float32)[:, None, None]
    panel_grad = np.clip(panel_col[None, None, :] * vgrad, 0, 255)

    # 검은 글자/테두리는 진한 테마 잉크, 밝은 흰색(꽃잎 등)은 크림 화이트 유지
    is_black = np.clip((48.0 - luma) / 30.0, 0.0, 1.0) * (1.0 - red_w)
    is_white = np.clip((luma - 175.0) / 55.0, 0.0, 1.0) * (1.0 - red_w)

    # 중간 회색은 부드러운 메탈릭 틴트
    base = panel_grad * 0.72 + metal[None, None, :] * 0.28
    out_rgb = base * (1.0 - red_w[:, :, None]) + panel_grad * red_w[:, :, None]
    out_rgb = out_rgb * (1.0 - is_black[:, :, None]) + dark_ink[None, None, :] * is_black[:, :, None]
    out_rgb = out_rgb * (1.0 - is_white[:, :, None]) + outer_top[None, None, :] * is_white[:, :, None]

    # (1) 작은 막대 버튼(일괄 수령·구매하기·보유 중·미출시 등, 높이 60px 이하)의 1px 굵기 글자는
    #     안티에일리어싱 때문에 '검정'이 아니라 '어두운 빨강'으로 남아 위 is_black 에 거의 안 잡힙니다.
    #     빨강 채움 밝기(중앙값) 대비 가늘게 어두운 화소(black-hat)를 글자 덮임률로 보고 잉크를 입힙니다.
    solid_red = (red_w > 0.5) & (r > 90.0) & (a > 120.0)
    if h <= 60 and int(solid_red.sum()) >= 40:
        fill_r = float(np.median(r[solid_red]))
        blackhat = cv2.morphologyEx(r, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
        thin_ink = np.clip(blackhat / max(1.0, fill_r * 0.80), 0.0, 1.0) * (a > 120.0)
        thin_ink = np.maximum(thin_ink, np.clip(1.0 - r / max(1.0, fill_r * 0.85), 0.0, 1.0) * (red_w > 0.2))
        thin_ink = np.clip(thin_ink * 1.25, 0.0, 1.0) * (1.0 - is_white)
        out_rgb = out_rgb * (1.0 - thin_ink[:, :, None]) + dark_ink[None, None, :] * thin_ink[:, :, None]

    # (2) 빨강 패널 위의 '작은 흰 표식'(메뉴 호버 화살표 등)은 크림 패널 위에서 크림색이 되어 사라집니다
    #     (전: 명암비 1.02). 작은 흰 덩어리는 강조 잉크로, 큰 흰 면(꽃잎)은 그대로 크림 화이트로 둡니다.
    white_mask = ((is_white > 0.5) & (a > 120.0)).astype(np.uint8)
    if np.any(white_mask):
        accent_ink = np.array(pal["accent_ink"], dtype=np.float32)
        n_w, w_labels, w_stats, _ = cv2.connectedComponentsWithStats(white_mask, connectivity=8)
        small = np.zeros(white_mask.shape, dtype=bool)
        for lab in range(1, n_w):
            if 6 <= int(w_stats[lab, cv2.CC_STAT_AREA]) <= 700:
                small |= w_labels == lab
        if np.any(small):
            mark_w = (cv2.GaussianBlur(small.astype(np.float32), (0, 0), 0.6) * is_white)[:, :, None]
            out_rgb = out_rgb * (1.0 - mark_w) + accent_ink[None, None, :] * mark_w

    # 밝은 패널 바깥 가장자리에 은은한 메탈릭 테두리 보강 (불투명 영역의 외곽 2px)
    opaque = (a > 120).astype(np.uint8)
    eroded = cv2.erode(opaque, np.ones((5, 5), np.uint8), iterations=1)
    rim = (opaque > 0) & (eroded == 0) & (is_black < 0.4)
    if np.any(rim):
        out_rgb[rim] = out_rgb[rim] * 0.35 + metal * 0.65

    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)])
    return Image.fromarray(out, mode="RGBA")


def _recolor_post_banner(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """포럼 게시글 목록 배너 35종(`Graphics/Other/帖子/...`) — 밝은 포럼 홈 위에서 한글 제목이 선명하게 읽히도록 변환."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    h, w, _ = rgba.shape
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.32)
    red_w = np.clip(red_ex / 45.0, 0.0, 1.0) * (r > 35.0).astype(np.float32)

    dark_ink = np.array(pal["dark_ink"], dtype=np.float32)
    accent_ink = np.array(pal["accent_ink"], dtype=np.float32)
    accent_mid = np.array(pal["accent_mid"], dtype=np.float32)

    # 기본(회색/어두운 글자) -> 진한 테마 잉크(밝은 크림 포럼 위 고대비)
    out_rgb = np.broadcast_to(dark_ink[None, None, :], (h, w, 3)).copy()
    # 좌측 작은 아이콘 배지(x < 68) vs 우측 강조 빨간 글자(x >= 68)
    x_grid = np.arange(w)[None, :]
    in_badge = (x_grid < 68).astype(np.float32)
    red_target = accent_mid[None, None, :] * in_badge[:, :, None] + accent_ink[None, None, :] * (1.0 - in_badge[:, :, None])
    out_rgb = out_rgb * (1.0 - red_w[:, :, None]) + red_target * red_w[:, :, None]

    # 반투명 글자 안티앨리어싱 알파는 살짝 선명도 보강
    out_a = np.where(a > 12, np.clip(a * 1.08, 0, 255), a).astype(np.uint8)
    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), out_a])
    return Image.fromarray(out, mode="RGBA")


def _recolor_ko_button(img: Image.Image, lpath: str, pal: dict[str, Any]) -> Image.Image:
    """한글 버튼 64종 및 UI 미니 버튼 자동 구조 판별 리컬러링."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    vis = a > 30
    if not np.any(vis):
        return img.convert("RGBA")

    vr, vg, vb = r[vis], g[vis], b[vis]
    vluma = 0.299 * vr + 0.587 * vg + 0.114 * vb
    v_red = (vr > 45.0) & (vr > np.maximum(vg, vb) * 1.45)
    v_black_ink = (vluma < 42.0) & (~v_red)
    v_bright = vluma > 180.0

    red_ratio = float(v_red.mean())
    black_ratio = float(v_black_ink.mean())
    bright_ratio = float(v_bright.mean())

    name_stem = Path(lpath).stem
    is_hover = name_stem.endswith(("B", "2", "移入", "点击")) and not name_stem.endswith("未点击")

    # 1) 빨간 바탕 + 검은 한글 글자 버튼 (메뉴 버튼, 도감/괴담/성취/결말 원형, 일괄수령 등)
    if red_ratio >= 0.35 and black_ratio >= 0.03:
        return _recolor_light_panel(img, pal, hover=is_hover)

    # 2) 순수 빨간 글자/아이콘 스트로크(투명 배경 위 빨간 글자: 쪽지, 도감뒤로, 힌트, 결말뒤로, 족보진법 등)
    if red_ratio >= 0.65 and black_ratio < 0.03:
        target = np.array(pal["accent_mid"] if is_hover else pal["accent_ink"], dtype=np.float32)
        if is_hover:
            target = np.clip(target * 1.18 + 22.0, 0, 255)
        luma_norm = np.clip(r / 200.0, 0.55, 1.15)[:, :, None]
        out_rgb = np.clip(target[None, None, :] * luma_norm, 0, 255).astype(np.uint8)
        return Image.fromarray(np.dstack([out_rgb, a.astype(np.uint8)]), mode="RGBA")

    # 3) 어두운 검정 바탕 버튼 (스탠딩 전환, 가입 삭제/확인/초기화, 설정 뒤로, 타이틀로 등)
    if black_ratio >= 0.55 and bright_ratio < 0.15:
        return _recolor_velvet_canvas(img, pal, red_mode="bright")

    # 4) 밝은/중립/꽃 도안 버튼 (상점 취소A/구매A, 메뉴 뒤로, 꽃 버튼, 대/소, 이전/다음 페이지 등)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    max_gb = np.maximum(g, b)
    red_ex = np.maximum(0.0, r - max_gb * 1.35)
    red_w = np.clip(red_ex / 55.0, 0.0, 1.0) * (r > 40.0).astype(np.float32)

    tint = np.array(pal["outer_top"] if not is_hover else pal["pastel_btn_hover"], dtype=np.float32) / 255.0
    accent = np.array(pal["accent_mid"], dtype=np.float32)
    dark_ink = np.array(pal["dark_ink"], dtype=np.float32)

    tinted = np.stack([r * (0.72 + 0.28 * tint[0]), g * (0.72 + 0.28 * tint[1]), b * (0.72 + 0.28 * tint[2])], axis=-1)
    # 붉은 꽃 중심/포인트를 테마 파스텔 핑크/세이지/라벤더로 순화
    # 다만 '밝은 상자 위의 빨간 글자'(상점 뒤로·메뉴 돌아가기 등)는 중간 톤 accent_mid 로 두면
    # 회백색 상자와 2.2:1 밖에 안 나오므로, 둘레가 밝은 불투명 면인 빨강만 진한 accent_ink 로 보냅니다.
    # (투명·어두운 바탕 위의 빨강 — 꽃 얼굴, 말풍선 글자 — 은 그대로 accent_mid 를 유지합니다.)
    bright_ctx = cv2.boxFilter(((luma > 150.0) & (a > 120.0) & (red_w < 0.3)).astype(np.float32), -1, (15, 15), normalize=True)
    on_bright = np.clip((bright_ctx - 0.30) / 0.20, 0.0, 1.0)[:, :, None]
    accent_ink = np.array(pal["accent_ink"], dtype=np.float32)
    ink_on_bright = accent_ink * 0.62 + dark_ink * 0.38  # 햇살 테마의 세이지 잉크만으로는 회백 상자와 3.7:1 이라 진한 잉크를 섞습니다
    red_col = ink_on_bright[None, None, :] * on_bright + accent[None, None, :] * (1.0 - on_bright)
    out_rgb = tinted * (1.0 - red_w[:, :, None]) + red_col * red_w[:, :, None]
    # 검은 외곽선/글자는 진한 테마 잉크로 부드럽게
    blk_w = np.clip((38.0 - luma) / 26.0, 0.0, 1.0) * (1.0 - red_w)
    out_rgb = out_rgb * (1.0 - blk_w[:, :, None]) + dark_ink[None, None, :] * blk_w[:, :, None]
    return Image.fromarray(np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)]), mode="RGBA")


def _recolor_cinema_frame(img: Image.Image, pal: dict[str, Any]) -> Image.Image:
    """검정 레터박스/테두리(`背景框.png`, `边框.png`, `直播边框.png`)를 부드러운 테마 벨벳 + 메탈릭 림으로 변환."""
    rgba = np.array(img.convert("RGBA"), dtype=np.float32)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    luma = 0.299 * r + 0.587 * g + 0.114 * b

    bar_col = np.array(pal["cinema_bar"], dtype=np.float32)
    metal_hi = np.array(pal["metal_hi"], dtype=np.float32)
    metal_mid = np.array(pal["metal_mid"], dtype=np.float32)

    # 검정 영역을 테마 벨벳으로
    t = np.clip(luma / 140.0, 0.0, 1.0)
    out_rgb = bar_col[None, None, :] * (1.0 - t[:, :, None] * 0.45) + metal_mid[None, None, :] * (t[:, :, None] * 0.45)

    # 투명 뷰포트와 맞닿는 경계 2px에 섬세한 메탈릭 트림 추가
    opaque = (a > 100).astype(np.uint8)
    eroded = cv2.erode(opaque, np.ones((5, 5), np.uint8), iterations=1)
    edge = (opaque > 0) & (eroded == 0)
    # 화면 바깥 4변 자체는 제외하고 안쪽 뷰포트 경계만 하이라이트
    edge[0:3, :] = False
    edge[-3:, :] = False
    edge[:, 0:3] = False
    edge[:, -3:] = False
    if np.any(edge):
        out_rgb[edge] = metal_hi

    return Image.fromarray(np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), a.astype(np.uint8)]), mode="RGBA")


# ---------------------------------------------------------------------------
# 4. 공포 눈알 애니메이션 교체 (Oafs: 对话框眼睛, 背景眼, 直播眼, 番外眼)
# ---------------------------------------------------------------------------


# 주인공 머리 그림으로 고를 수 있는 「눈」. 대화창 오른쪽 동그라미·인물 상세·쪽지 단추에 나와요.
AVATAR_EYE_WITH_BG = ("Graphics/Button/眼.png", "Graphics/Face/眼.png")
AVATAR_EYE_PATHS = AVATAR_EYE_WITH_BG + (
    "Graphics/Half/头像/眼.png",
    "Graphics/Half/头像/眼-90%.png",
    *(f"Graphics/Other/头像详情/眼{i}.png" for i in range(1, 5)),
    *(f"Graphics/Oafs/{g}/{i}.png" for g in ("眼", "眼-80%", "眼-90%") for i in range(1, 5)),
    *(f"Graphics/Oafs/{g}_容错.png" for g in ("眼", "眼-80%", "眼-90%")),
)
# 머리 그림 애니메이션 묶음마다 따로 들어 있는 테두리(대화창 테두리와 같은 그림)
AVATAR_FRAME_PATHS = tuple(f"Graphics/Oafs/{g}-90%/对话头像框.png" for g in ("耳", "鼻", "嘴", "眼"))


def _is_avatar_eye(lpath: str) -> bool:
    return lpath in AVATAR_EYE_PATHS


def _parse_frame_idx(lpath: str) -> int:
    """파일명 끝의 프레임 번호(1~4)를 추출합니다. `_容错`은 2 반환."""
    stem = Path(lpath).stem
    if "容错" in stem:
        return 2
    m = re.search(r"(\d+)$", stem)
    if m:
        return int(m.group(1))
    return 1


def _render_floral_eye_replacement(
    orig_img: Image.Image,
    lpath: str,
    pal: dict[str, Any],
    floral_img: Image.Image,
) -> Image.Image:
    """원본 공포 눈알 프레임 크기·투명도·위치를 존중하며 장미·반짝이 클러스터로 교체합니다.

    중요: 프레임 2와 4는 동일한 결과를 생성해 Map.bin 공유 해시(`番外眼/2&4`, `图鉴眼2&4`, `直播眼2&4`) 충돌을 100% 방지합니다!
    """
    w, h = orig_img.size
    orig_arr = np.array(orig_img.convert("RGBA"))
    orig_a = orig_arr[:, :, 3]
    vis_a = orig_a[orig_a > 10]
    mean_alpha_scale = float(np.clip((vis_a.mean() / 255.0) if len(vis_a) else 0.9, 0.48, 1.0))

    fidx = _parse_frame_idx(lpath)
    # 1 -> 2 -> 3 -> 4(==2) 부드러운 호흡 펄스
    pulse_map = {1: (0.90, 0.86, 0), 2: (0.98, 0.95, 1), 3: (1.07, 1.00, 2), 4: (0.98, 0.95, 1)}
    scale_f, alpha_f, sparkle_stage = pulse_map.get(fidx, (0.98, 0.95, 1))

    # `背景眼/底图.png`는 눈알 뒤의 검정 네모 배경이므로 부드러운 테마 벨벳 창으로 변환
    if lpath.endswith("背景眼/底图.png"):
        return _recolor_cinema_frame(orig_img, pal)

    # 대화 머리 그림의 눈(바탕 투명)과 그 눈이 박힌 작은 단추·얼굴 그림
    if _is_avatar_eye(lpath):
        canvas = orig_img.convert("RGBA") if lpath in AVATAR_EYE_WITH_BG else Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if lpath in AVATAR_EYE_WITH_BG:
            # 눈 획(어두운 점)만 둘레의 바탕색으로 메우고, 테두리는 그대로 둬요
            arr = np.array(canvas)
            yy, xx = np.mgrid[0:h, 0:w]
            inner = (xx - (w - 1) / 2.0) ** 2 + (yy - (h - 1) / 2.0) ** 2 <= (min(w, h) * 0.415) ** 2
            bright = inner & (arr[:, :, 0] > 90) & (arr[:, :, 3] > 200)
            if bright.any():
                arr[inner] = np.median(arr[bright], axis=0).astype(np.uint8)
                canvas = Image.fromarray(arr, mode="RGBA")
        d = ImageDraw.Draw(canvas)
        sz = int(round(min(w, h) * (0.66 if lpath in AVATAR_EYE_WITH_BG else 0.80) * scale_f))
        _paste_fitted(canvas, floral_img, (w / 2.0, h / 2.0), sz)
        if sparkle_stage >= 1:
            _draw_sparkle(d, w * 0.78, h * 0.24, min(w, h) * 0.055 * scale_f, (*pal["sparkle_col"], 245))
        if sparkle_stage >= 2:
            _draw_sparkle(d, w * 0.22, h * 0.76, min(w, h) * 0.045 * scale_f, (*pal["glow_col"], 240))
        return canvas

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    if "直播眼" in lpath:
        # 41x37 초소형 눈알 -> 아기자기한 장미 송이 + 별 반짝이
        sz = max(20, int(round(min(w, h) * 0.90 * scale_f)))
        _paste_fitted(canvas, floral_img, (w / 2.0, h / 2.0), sz)
        if sparkle_stage >= 1:
            _draw_sparkle(d, w * 0.80, h * 0.22, 4.2 * scale_f, (*pal["sparkle_col"], 245))
        if sparkle_stage >= 2:
            _draw_sparkle(d, w * 0.20, h * 0.78, 3.6 * scale_f, (*pal["glow_col"], 240))
    elif "对话框眼睛" in lpath:
        # 960x540 상단(y=10..115) & 하단(y=425..530) 2줄 눈알 밴드 -> 화사한 장미·반짝이 화환!
        xs = [72, 208, 344, 480, 616, 752, 888]
        for row_idx, cy in enumerate((62, 478)):
            for i, cx in enumerate(xs):
                # 교대로 살짝 크기 변화
                local_sz = int(round((84 if i % 2 == 0 else 68) * scale_f))
                fl = floral_img if (i + row_idx) % 2 == 0 else floral_img.transpose(Image.FLIP_LEFT_RIGHT)
                _paste_fitted(canvas, fl, (cx, cy + (6 if i % 2 else -4)), local_sz)
                # 꽃 사이 반짝이 별
                if i < len(xs) - 1:
                    mx = (cx + xs[i + 1]) / 2.0
                    sr = (8.5 if sparkle_stage == 2 else (6.5 if sparkle_stage == 1 else 4.5))
                    _draw_sparkle(d, mx, cy + (-10 if i % 2 else 10), sr, (*pal["sparkle_col"], 240))
                    if sparkle_stage >= 1:
                        _draw_sparkle(d, mx + 12, cy + (14 if i % 2 else -14), sr * 0.55, (*pal["glow_col"], 215))
    elif "番外眼" in lpath:
        # 960x540 중앙 대형 반투명 눈알 -> 중앙 로맨틱 장미 부케 + 떠다니는 별빛
        main_sz = int(round(320 * scale_f))
        _paste_fitted(canvas, floral_img, (w / 2.0, h / 2.0), main_sz)
        side_sz = int(round(118 * scale_f))
        _paste_fitted(canvas, floral_img.transpose(Image.FLIP_LEFT_RIGHT), (w * 0.27, h * 0.44), side_sz)
        _paste_fitted(canvas, floral_img, (w * 0.73, h * 0.56), side_sz)
        stars = [(220, 180, 14), (740, 190, 13), (260, 385, 11), (700, 365, 15), (480, 118, 12), (480, 422, 12)]
        for sx, sy, sr in stars:
            _draw_sparkle(d, sx, sy, sr * (0.78 + 0.16 * sparkle_stage), (*pal["sparkle_col"], 235))
        # 원본의 은은한 반투명도 반영
        arr = np.array(canvas)
        arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * min(0.76, mean_alpha_scale * 1.15) * alpha_f, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="RGBA")
    else:
        # 背景眼/图鉴眼1~4, 背景眼_容错 (960x540 중앙 중형 장미 엠블럼)
        main_sz = int(round(255 * scale_f))
        _paste_fitted(canvas, floral_img, (w / 2.0, h / 2.0), main_sz)
        stars = [(330, 200, 12), (630, 205, 12), (340, 345, 10), (620, 340, 11)]
        for sx, sy, sr in stars:
            _draw_sparkle(d, sx, sy, sr * (0.75 + 0.18 * sparkle_stage), (*pal["sparkle_col"], 235))
        arr = np.array(canvas)
        arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * min(0.84, mean_alpha_scale * 1.15) * alpha_f, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="RGBA")

    # 프레임 펄스 알파 적용
    if alpha_f < 0.999:
        arr = np.array(canvas)
        arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * alpha_f, 0, 255).astype(np.uint8)
        canvas = Image.fromarray(arr, mode="RGBA")
    return canvas


# ---------------------------------------------------------------------------
# 5. 대상 논리 경로 수집 및 통합 빌더 계약 함수
# ---------------------------------------------------------------------------


def _import_pack_module(touqi_dir: Path):
    ko_patch.ensure_tools_on_path(touqi_dir)
    import pack  # type: ignore

    return pack


def _collect_target_paths(map_paths: set[str], ko_manifest: dict[str, str], replace_eyes: bool) -> list[str]:
    """스킨 교체 대상 논리 경로 목록을 수집합니다."""
    targets: set[str] = set()

    # 1) 주력 대화창·초상화·이름표·생방송·귀왕
    core_dialogs = [
        "Graphics/Half/对话框0.png",
        "Graphics/Half/对话框1.png",
        "Graphics/Half/对话框2.png",
        "Graphics/Half/对话框3.png",
        "Graphics/Half/鬼王立绘/对话框.png",
        "Graphics/Half/直播对话框0.png",
        "Graphics/Half/直播对话框1.png",
        "Graphics/Half/直播对话框2.png",
        "Graphics/UI/对话框.png",
        "Graphics/UI/姓名框.png",
        "Graphics/Half/对话头像框.png",
        "Graphics/Other/对话头像框.png",
        *AVATAR_FRAME_PATHS,
        "Graphics/UI/气泡.png",
    ]
    # 2) 선택지 버튼 & 타이머 바
    core_choices_timers = [
        "Graphics/Button/选项框A.png",
        "Graphics/Button/选项框B.png",
        "Graphics/Button/选项框2A.png",
        "Graphics/Button/选项框2B.png",
        "Graphics/Button/短选项框A.png",
        "Graphics/Button/短选项框B.png",
        "Graphics/Button/直播选择框A.png",
        "Graphics/Button/直播选择框B.png",
        "Graphics/Button/番外按钮A.png",
        "Graphics/Button/番外按钮B.png",
        "Graphics/Other/限时条A.png",
        "Graphics/Other/限时条B.png",
    ]
    # 3) 포럼·메뉴·시스템·레터박스 화면
    core_screens = [
        "Graphics/Background/论坛主页.jpg",
        "Graphics/Background/论坛主页2.jpg",
        "Graphics/Background/论坛主页3.jpg",
        "Graphics/Background/论坛主页4.jpg",
        "Graphics/Other/菜单.png",
        "Graphics/Half/帖子界面.png",
        "Graphics/Half/我的界面.png",
        "Graphics/Half/我的界面2.png",
        "Graphics/Half/我知道了.png",
        "Graphics/Half/贴心提示.png",
        "Graphics/Half/背景框.png",
        "Graphics/Background/背景框.png",
        "Graphics/Half/下背景框.png",
        "Graphics/Half/背景框下.png",
        "Graphics/Half/边框.png",
        "Graphics/Background/1/边框.png",
        "Graphics/Half/直播边框.png",
        "Graphics/Other/封面/开始.png",
        "Graphics/Other/封面/读档.png",
        "Graphics/Other/封面/商城.png",
        "Graphics/Other/封面/番外.png",
        SAVE_SLOT_PATH,
        *PAGE_ARROW_PATHS,
        DM_FRAME_PATH,
    ]
    for p in core_dialogs + core_choices_timers + core_screens:
        if p in map_paths:
            targets.add(p)

    # 4) Graphics/UI/ 시스템 UI 전체 (채팅 말풍선 기본 제외하고 UI 크롬 전부)
    skip_ui = {"Graphics/UI/左气泡框.png", "Graphics/UI/右气泡框.png", "Graphics/UI/中气泡框.png", "Graphics/UI/气泡式默认图片.png", "Graphics/UI/气泡2.png"}
    for p in map_paths:
        if p.startswith("Graphics/UI/") and p.endswith((".png", ".jpg")) and p not in skip_ui:
            targets.add(p)

    # 5) 한글 식자 포럼 게시글 35종 + 한글 식자 버튼 64종
    for lp in ko_manifest:
        if lp not in map_paths:
            continue
        if lp.startswith("Graphics/Other/帖子/") or lp.startswith("Graphics/Button/"):
            targets.add(lp)

    # 6) 공포 눈알 애니메이션 4그룹 + 머리 그림의 눈 (replace_eyes=True)
    if replace_eyes:
        targets.update(p for p in AVATAR_EYE_PATHS if p in map_paths)
        eye_prefixes = (
            "Graphics/Oafs/对话框眼睛/",
            "Graphics/Oafs/对话框眼睛_",
            "Graphics/Oafs/背景眼/",
            "Graphics/Oafs/背景眼_",
            "Graphics/Oafs/直播眼/",
            "Graphics/Oafs/直播眼_",
            "Graphics/Oafs/番外眼/",
            "Graphics/Oafs/番外眼_",
        )
        for p in map_paths:
            if p.endswith(".png") and p.startswith(eye_prefixes):
                targets.add(p)

    return sorted(targets)


def _render_single_asset(
    lpath: str,
    base_img: Image.Image,
    theme: str,
    ornaments: dict[str, Image.Image],
) -> Image.Image:
    """단일 논리 경로에 대해 테마 변환된 RGBA 이미지를 생성합니다."""
    pal = THEME_PALETTES[theme]
    size = base_img.size

    # --- 주력 대화창 ---
    if lpath == "Graphics/Half/对话框0.png":
        return _render_dialog_box(size, (124, 36, 835, 179), pal, ornaments)
    if lpath == "Graphics/Half/对话框1.png":
        return _render_dialog_box(size, (124, 36, 835, 179), pal, ornaments, tab_rect=(230, 5, 386, 38))
    if lpath == "Graphics/Half/对话框2.png":
        return _render_dialog_box(size, (124, 36, 835, 179), pal, ornaments, tab_rect=(573, 5, 729, 38))
    if lpath == "Graphics/Half/对话框3.png":
        return _render_dialog_box(
            size,
            (124, 396, 835, 539),
            pal,
            ornaments,
            tab_rect=(230, 365, 386, 398),
            portrait_center_r=(183, 383, 83),
        )
    if lpath == "Graphics/UI/对话框.png":
        return _render_dialog_box(size, (125, 2, 836, 143), pal, ornaments, compact_top=True)
    if lpath == "Graphics/UI/姓名框.png":
        return _render_namebox(size, pal)
    if lpath in ("Graphics/Half/对话头像框.png", "Graphics/Other/对话头像框.png") or lpath in AVATAR_FRAME_PATHS:
        return _render_cameo_frame(size, pal, ornaments)
    if lpath == "Graphics/Half/鬼王立绘/对话框.png":
        return _render_ghostking_dialog(size, pal)
    if lpath == "Graphics/Half/直播对话框0.png":
        return _render_livestream_dialog(size, pal, variant=0)
    if lpath == "Graphics/Half/直播对话框1.png":
        return _render_livestream_dialog(size, pal, variant=1)
    if lpath == "Graphics/Half/直播对话框2.png":
        return _render_livestream_dialog(size, pal, variant=2)

    # --- 선택지 & 말풍선 & 타이머 ---
    if lpath == "Graphics/Button/选项框A.png":
        return _render_choice_card(size, (22, 8, 425, 54), pal, hover=False)
    if lpath == "Graphics/Button/选项框B.png":
        return _render_choice_card(size, (10, 4, 444, 57), pal, hover=True)
    if lpath in ("Graphics/Button/选项框2A.png", "Graphics/Button/直播选择框A.png"):
        return _render_choice_card(size, (4, 3, size[0] - 4, size[1] - 3), pal, hover=False)
    if lpath in ("Graphics/Button/选项框2B.png", "Graphics/Button/直播选择框B.png"):
        return _render_choice_card(size, (4, 3, size[0] - 4, size[1] - 3), pal, hover=True)
    if lpath == "Graphics/Button/短选项框A.png":
        return _render_choice_card(size, (14, 7, 213, 53), pal, hover=False)
    if lpath == "Graphics/Button/短选项框B.png":
        return _render_choice_card(size, (7, 3, 223, 56), pal, hover=True)
    if lpath in ("Graphics/Button/番外按钮A.png", "Graphics/Button/番外按钮B.png"):
        return _render_choice_card(size, (6, 4, size[0] - 6, size[1] - 4), pal, hover=False, sheer=True)
    if lpath == "Graphics/UI/气泡.png":
        return _render_dm_bubble(size, pal)
    if lpath == "Graphics/Other/限时条A.png":
        return _render_timer_pips(size, pal, filled=False)
    if lpath == "Graphics/Other/限时条B.png":
        return _render_timer_pips(size, pal, filled=True)

    # --- 공포 눈알 교체 ---
    if lpath.startswith("Graphics/Oafs/") or _is_avatar_eye(lpath):
        return _render_floral_eye_replacement(base_img, lpath, pal, ornaments["floral"])

    # --- 포럼 홈 & 게시글 뷰 ---
    if lpath.startswith("Graphics/Background/论坛主页") or lpath == "Graphics/Half/帖子界面.png":
        return _recolor_forum_light(base_img, pal)

    # --- 포럼 게시글 목록 35종 ---
    if lpath.startswith("Graphics/Other/帖子/"):
        return _recolor_post_banner(base_img, pal)

    # --- 조작 안내 노트 & 세로 '알겠어요' 버튼 (밝은 종이 + 짙은 고대비 잉크) ---
    if lpath == "Graphics/Half/贴心提示.png":
        return _recolor_friendly_tip(base_img, pal)
    if lpath == "Graphics/Half/我知道了.png":
        return _recolor_got_it_button(base_img, pal)

    # --- 어두운 텍스트 캔버스 화면 (메뉴, 저장/로드, 회고, 상점, 마이페이지, 상품상세) ---
    if lpath == "Graphics/UI/商品详情.png":
        return _recolor_velvet_canvas(base_img, pal, red_mode="badge")
    if lpath in (
        "Graphics/Other/菜单.png",
        "Graphics/UI/档案.png",
        "Graphics/UI/回顾.png",
        "Graphics/UI/商城.png",
        "Graphics/UI/商城背景.png",
        "Graphics/Half/我的界面.png",
        "Graphics/Half/我的界面2.png",
    ):
        return _recolor_velvet_canvas(base_img, pal, red_mode="bright")

    if lpath == SAVE_SLOT_PATH:
        return _recolor_save_slot(base_img, pal)
    if lpath in PAGE_ARROW_PATHS:
        return _recolor_page_arrow(base_img, pal)
    if lpath == DM_FRAME_PATH:
        return _recolor_dm_frame(base_img, pal)

    # --- 레터박스 / 화면 테두리 ---
    if lpath == "Graphics/Half/直播边框.png":
        # 생방송 창틀은 순검정 레터박스가 아니라 '빨간 제목줄 + 검은 글자 + 회색 스크롤바'가 있는 창 그림이라,
        # 레터박스용 변환을 쓰면 제목·버튼 글자가 바탕에 묻힙니다(전: 명암비 1.66~2.30).
        out = np.array(_recolor_velvet_canvas(base_img, pal, red_mode="bright"), dtype=np.float32)
        src = np.array(base_img.convert("RGBA"), dtype=np.float32)
        # 초록 재생 삼각형은 무채색 변환에서 바탕에 묻히므로 테마 반짝임 색으로 따로 살립니다.
        green_w = np.clip((src[:, :, 1] - np.maximum(src[:, :, 0], src[:, :, 2]) * 1.4) / 60.0, 0.0, 1.0)[:, :, None]
        out[:, :, :3] = out[:, :, :3] * (1.0 - green_w) + np.array(pal["glow_col"], dtype=np.float32)[None, None, :] * green_w
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGBA")
    if lpath in (
        "Graphics/Half/背景框.png",
        "Graphics/Background/背景框.png",
        "Graphics/Half/下背景框.png",
        "Graphics/Half/背景框下.png",
        "Graphics/Half/边框.png",
        "Graphics/Background/1/边框.png",
    ):
        return _recolor_cinema_frame(base_img, pal)

    # --- 빨간 패널 + 검은 글자 화면 (설정, 작명, 표지 버튼, 상점 카드) ---
    if lpath in (
        "Graphics/UI/设置.png",
        "Graphics/UI/取名.png",
        "Graphics/UI/商品A.png",
        "Graphics/UI/商品B.png",
        "Graphics/UI/已购.png",
        "Graphics/UI/未上.png",
        "Graphics/Other/封面/开始.png",
        "Graphics/Other/封面/读档.png",
        "Graphics/Other/封面/商城.png",
        "Graphics/Other/封面/番外.png",
    ):
        return _recolor_light_panel(base_img, pal, hover=lpath.endswith("B.png"))

    # --- 나머지 버튼 64종 및 소형 UI 요소 ---
    return _recolor_ko_button(base_img, lpath, pal)


def _resolve_pack_search_dirs(touqi_path: Path, steam_path: Path, mods_root: Path) -> list[Path]:
    """원본 팩 파일 탐색 우선순위 목록을 반환합니다.

    1) 한패 원본 백업 (filemap.bin, data02~05.bin)
    2) 모드 원본 백업 (data00~01.bin — 게임 폴더의 data00 이 이미 바뀌어 있어도 안전해요)
    3) `steam/Asset/data` (최후 폴백)
    """
    return [
        ko_patch.original_dir(touqi_path),
        ko_patch.mod_state_dir(touqi_path) / "original",
        steam_path / "Asset" / "data",
    ]


def _read_pack_file_multi(pack, filename: str, search_dirs: list[Path]) -> Path:
    for d in search_dirs:
        cand = d / filename
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"원본 팩 파일을 찾을 수 없습니다: {filename} (검색: {[str(d) for d in search_dirs]})")


def _read_entry_bytes_multi(pack, entry, search_dirs: list[Path]) -> bytes:
    path = _read_pack_file_multi(pack, pack.pack_filename(entry.pack_idx), search_dirs)
    with path.open("rb") as f:
        f.seek(entry.offset)
        data = f.read(entry.size)
    if len(data) != entry.size:
        raise IOError(f"읽기 길이 불일치: {path.name} +{entry.offset} ({len(data)}/{entry.size})")
    return data


def _load_index_and_map_multi(pack, search_dirs: list[Path]):
    fm_path = _read_pack_file_multi(pack, "filemap.bin", search_dirs)
    fm_entries = pack.parse_filemap(fm_path.read_bytes())
    map_idx = pack.find_map_bin_index(fm_entries)
    map_bytes = _read_entry_bytes_multi(pack, fm_entries[map_idx], search_dirs)
    map_entries = pack.parse_map_bin(map_bytes)
    return fm_entries, map_idx, map_entries


def _save_matching_format(img: Image.Image, out_path: Path, orig_ext: str, orig_size: tuple[int, int]) -> None:
    if img.size != orig_size:
        img = img.resize(orig_size, Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = orig_ext.lower()
    if ext in (".jpg", ".jpeg"):
        rgb = img.convert("RGB")
        rgb.save(out_path, format="JPEG", quality=93, subsampling=0)
    else:
        img.convert("RGBA").save(out_path, format="PNG", optimize=True)


def _resolve_ko_img_dir(touqi_path: Path) -> Path:
    return ko_patch.images_dir(touqi_path)


def _ko_source_fingerprint(ko_img_dir: Path) -> str:
    """한글 식자 그림 묶음의 지문. 한패가 그림을 고치면 스킨 캐시도 다시 만들게 해요.

    그림 수백 장을 매번 다 읽으면 느려서 목록 내용 + 파일마다 크기·고친 시각만 봐요.
    """
    h = hashlib.sha256()
    manifest_path = ko_img_dir / "manifest.json"
    try:
        raw = manifest_path.read_bytes()
        h.update(raw)
        names = sorted(set(str(v) for v in json.loads(raw.decode("utf-8")).values()))
    except (OSError, ValueError, AttributeError):
        return "none"
    for name in names:
        try:
            st = (ko_img_dir / name).stat()
            h.update(f"{name}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8"))
        except OSError:
            h.update(f"{name}|missing\n".encode("utf-8"))
    return h.hexdigest()[:16]


def build_skin_overrides(
    theme: str,
    touqi_dir: str | Path,
    steam_dir: str | Path,
    cache_dir: str | Path,
    replace_eyes: bool = True,
    force: bool = False,
) -> dict[str, Path]:
    """선택한 테마(`THEMES` 중 하나)의 UI 스킨 오버라이드 파일 맵을 빌드·반환합니다.

    - `theme == "original"`이면 `{}` 반환.
    - 캐시가 유효하면 재사용하고, `force=True`로 강제 재생성합니다.
    - 눈 편한 판 · 밤 판은 `calm_skins.py` 가 그려요. 눈알은 바꾸지 않아서 `replace_eyes` 를 보지 않아요.
    - 반환: `{logical_path: cached_file_path}` (`repack_entries`에 바로 전달 가능, 공유 해시 충돌 0건).
    """
    if theme == "original":
        return {}
    if theme not in THEMES:
        raise ValueError(f"지원하지 않는 테마입니다: {theme} (허용: original, {', '.join(THEMES)})")

    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    theme_cache = Path(cache_dir) / theme
    cache_manifest_path = theme_cache / "cache_manifest.json"
    mods_root = Path(__file__).resolve().parent.parent

    # 누끼 자산 보장 (파일 내용 해시로 캐시 지문 계산 — mtime 변동에 흔들리지 않음)
    orn_paths = extract_all_ornaments(mods_root, force=False)
    h_orn = hashlib.sha256()
    for k, p in sorted(orn_paths.items()):
        h_orn.update(k.encode())
        h_orn.update(p.read_bytes())
    orn_fp = h_orn.hexdigest()[:16]
    ko_img_dir = _resolve_ko_img_dir(touqi_path)
    src_fp = _ko_source_fingerprint(ko_img_dir)
    calm = theme in calm_skins.CALM_THEMES
    if calm:
        orn_fp = calm_skins.cache_stamp(theme)
        replace_eyes = False

    # 캐시 재사용 검사
    if not force and cache_manifest_path.is_file():
        try:
            meta = json.loads(cache_manifest_path.read_text(encoding="utf-8"))
            if (
                meta.get("schema_version") == CACHE_SCHEMA_VERSION
                and meta.get("theme") == theme
                and meta.get("replace_eyes") == bool(replace_eyes)
                and meta.get("orn_fp") == orn_fp
                and meta.get("src_fp") == src_fp
            ):
                overrides_rel: dict[str, str] = meta.get("overrides", {})
                resolved = {lp: theme_cache / rel for lp, rel in overrides_rel.items()}
                if resolved and all(p.is_file() for p in resolved.values()):
                    return resolved
        except (OSError, ValueError, KeyError):
            pass

    # Map.bin 및 한글 패치 manifest.json 로드 (읽기 전용)
    pack = _import_pack_module(touqi_path)
    pack_search_dirs = _resolve_pack_search_dirs(touqi_path, steam_path, mods_root)
    fm_entries, _, map_entries = _load_index_and_map_multi(pack, pack_search_dirs)
    by_url = {e.url: e for e in fm_entries}
    me_by_path = {m.path: m for m in map_entries}
    map_paths = set(me_by_path.keys())

    ko_manifest: dict[str, str] = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))

    # 테마 색조에 맞춘 장식 누끼 준비
    ornaments = {k: _tint_ornament(Image.open(p).convert("RGBA"), theme) for k, p in orn_paths.items()}

    target_paths = _collect_target_paths(map_paths, ko_manifest, replace_eyes=replace_eyes)
    dots: set[str] = set()
    if calm:
        target_paths = calm_skins.target_paths(target_paths, map_paths)
        dots = set(calm_skins.dot_paths(map_paths)) - set(target_paths)
        target_paths += sorted(dots)

    # 공유 해시 그룹화: 같은 hash_str을 쓰는 논리 경로들은 대표 1회만 렌더링해 동일 파일에 매핑
    hash_to_targets: dict[str, list[str]] = defaultdict(list)
    for lp in target_paths:
        hash_to_targets[me_by_path[lp].hash_str].append(lp)

    theme_cache.mkdir(parents=True, exist_ok=True)
    overrides_rel: dict[str, str] = {}
    stats = {"total_logical": len(target_paths), "unique_hashes": len(hash_to_targets), "ko_bases": 0, "pack_bases": 0}

    def render_group(item: tuple[str, list[str]]) -> tuple[str, list[str], bool]:
        """공유 해시 묶음 하나를 그려 저장해요 → (파일 이름, 묶음, 한글판을 썼는지). 안 바꾸는 그림은 이름이 비어요."""
        h_str, group = item
        # 그룹 중 한글 식자판이 있는 경로를 최우선 대표로 선택
        rep = next((lp for lp in group if lp in ko_manifest and (ko_img_dir / ko_manifest[lp]).is_file()), group[0])
        from_ko = rep in ko_manifest and (ko_img_dir / ko_manifest[rep]).is_file()
        if from_ko:
            base_img = Image.open(ko_img_dir / ko_manifest[rep])
        else:
            fe = by_url[pack.shareres_url(h_str)]
            base_img = Image.open(io.BytesIO(_read_entry_bytes_multi(pack, fe, pack_search_dirs)))

        orig_size = base_img.size
        orig_ext = Path(rep).suffix.lower() or ".png"
        if rep in dots:
            rendered = calm_skins.soften_dots(base_img, theme)
            if rendered is None:
                return "", group, from_ko
        elif calm:
            rendered = calm_skins.render_calm_asset(rep, base_img, theme)
        else:
            rendered = _render_single_asset(rep, base_img, theme, ornaments)

        # 안전한 파일명: 해시 앞 12자 + 정규화 이름
        safe_slug = hashlib.sha1(rep.encode("utf-8")).hexdigest()[:8]
        rel_name = f"{h_str[:12]}_{safe_slug}{orig_ext}"
        _save_matching_format(rendered, theme_cache / rel_name, orig_ext, orig_size)
        return rel_name, group, from_ko

    # 새 판은 그림이 많아(배경 포함) 여러 장을 한꺼번에 그려요
    with ThreadPoolExecutor(max_workers=8 if calm else 1) as pool:
        for rel_name, group, from_ko in pool.map(render_group, sorted(hash_to_targets.items())):
            if not rel_name:
                continue
            stats["ko_bases" if from_ko else "pack_bases"] += 1
            for lp in group:
                overrides_rel[lp] = rel_name

    cache_manifest = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "theme": theme,
        "replace_eyes": bool(replace_eyes),
        "orn_fp": orn_fp,
        "src_fp": src_fp,
        "stats": stats,
        "overrides": overrides_rel,
    }
    cache_manifest_path.write_text(json.dumps(cache_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {lp: theme_cache / rel for lp, rel in overrides_rel.items()}


# ---------------------------------------------------------------------------
# 6. QA 비교 시트 (`skins/qa_skins_sheet.png`) & 브라우저 프리뷰 (`skins/preview.html`)
# ---------------------------------------------------------------------------


def _load_ko_font(size: int):
    from PIL import ImageFont

    candidates = [
        Path("C:/Windows/Fonts/malgunbd.ttf"),
        Path("C:/Windows/Fonts/malgun.ttf"),
        Path("C:/Windows/Fonts/HanSantteutDotum-Bold.ttf"),
        Path("C:/Windows/Fonts/NotoSansKR-VF.ttf"),
    ]
    for fp in candidates:
        if fp.is_file():
            try:
                return ImageFont.truetype(str(fp), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_outlined_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font,
    fill: tuple[int, int, int],
    outline: tuple[int, int, int],
) -> None:
    x, y = xy
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            draw.text((x + dx, y + dy), text, font=font, fill=outline)
    draw.text((x, y), text, font=font, fill=fill)


def _compose_dialog_preview(
    dlg_img: Image.Image,
    portrait_img: Image.Image,
    theme: str,
) -> Image.Image:
    """대화창 + 초상화 프레임 + 가상 한글 대사(op=100 연회색 192 + 테마 외곽선) 합성 미리보기."""
    w, h = 960, 250
    bg_cols = {
        "original": ((24, 18, 22), (14, 10, 14)),
        "princess": ((246, 224, 236), (222, 190, 210)),
        "daylight": ((242, 232, 212), (214, 198, 174)),
        "pastel": ((214, 238, 234), (206, 198, 234)),
    }
    outline_cols = {
        "original": (0, 0, 0),
        "princess": (56, 20, 36),
        "daylight": (36, 23, 15),
        "pastel": (31, 28, 61),
    }
    c0, c1 = bg_cols[theme]
    canvas = _vgrad_rgba(w, h, (*c0, 255), (*c1, 255))
    # 하단에 대화창(960x180) 배치
    dlg_rgba = dlg_img.convert("RGBA")
    canvas.alpha_composite(dlg_rgba, (0, h - dlg_rgba.height))
    # 좌측 초상화 프레임 배치
    pf = portrait_img.convert("RGBA").resize((132, 132), Image.LANCZOS)
    canvas.alpha_composite(pf, (72, h - 186))

    d = ImageDraw.Draw(canvas)
    f_name = _load_ko_font(20)
    f_body = _load_ko_font(22)
    oc = outline_cols[theme]
    _draw_outlined_text(d, (254, h - 168), "서봉 편집장", f_name, (255, 246, 232), oc)
    _draw_outlined_text(d, (220, h - 114), "어서 오세요! 오늘은 화사하고 편안한 분위기에서", f_body, (198, 198, 198), oc)
    _draw_outlined_text(d, (220, h - 78), "서봉 잡지사 특집 기사를 함께 정리해 볼까요?", f_body, (198, 198, 198), oc)
    return canvas.convert("RGB")


def _compose_choice_preview(
    opt_a: Image.Image,
    opt_b: Image.Image,
    timer_a: Image.Image,
    timer_b: Image.Image,
    theme: str,
) -> Image.Image:
    w, h = 500, 230
    bg_cols = {
        "original": (28, 22, 24),
        "princess": (248, 234, 242),
        "daylight": (244, 236, 220),
        "pastel": (226, 242, 242),
    }
    outline_cols = {
        "original": (0, 0, 0),
        "princess": (56, 20, 36),
        "daylight": (36, 23, 15),
        "pastel": (31, 28, 61),
    }
    canvas = Image.new("RGBA", (w, h), (*bg_cols[theme], 255))
    oa = opt_a.convert("RGBA")
    ob = opt_b.convert("RGBA")
    canvas.alpha_composite(oa, ((w - oa.width) // 2, 18))
    canvas.alpha_composite(ob, ((w - ob.width) // 2, 92))
    # 타이머 핍 3개 채움 + 3개 빈 상태 합성
    ta = timer_a.convert("RGBA")
    tb = timer_b.convert("RGBA")
    half = ta.width // 2
    mixed_timer = Image.new("RGBA", ta.size, (0, 0, 0, 0))
    mixed_timer.paste(tb.crop((0, 0, half, tb.height)), (0, 0))
    mixed_timer.paste(ta.crop((half, 0, ta.width, ta.height)), (half, 0))
    canvas.alpha_composite(mixed_timer, ((w - mixed_timer.width) // 2, 174))

    d = ImageDraw.Draw(canvas)
    f = _load_ko_font(19)
    oc = outline_cols[theme]
    t1 = "1. 햇살 가득한 자료실을 살펴본다"
    t2 = "2. 따뜻한 차를 마시며 단서를 읽는다"
    b1 = d.textbbox((0, 0), t1, font=f)
    b2 = d.textbbox((0, 0), t2, font=f)
    _draw_outlined_text(d, ((w - (b1[2] - b1[0])) // 2, 35), t1, f, (212, 212, 212), oc)
    _draw_outlined_text(d, ((w - (b2[2] - b2[0])) // 2, 109), t2, f, (255, 250, 226), oc)
    return canvas.convert("RGB")


def _compose_forum_preview(bg_img: Image.Image, post1: Image.Image, post2: Image.Image) -> Image.Image:
    canvas = bg_img.convert("RGBA")
    p1 = post1.convert("RGBA")
    p2 = post2.convert("RGBA")
    # 포럼 홈 게시글 행(y=228, y=304)에 정확히 정렬
    canvas.alpha_composite(p1, (0, 228))
    canvas.alpha_composite(p2, (0, 304))
    return canvas.convert("RGB")


def _compose_menu_preview(menu_img: Image.Image, btn_save: Image.Image, btn_load: Image.Image) -> Image.Image:
    canvas = Image.new("RGBA", menu_img.size, (42, 36, 44, 255))
    canvas.alpha_composite(menu_img.convert("RGBA"), (0, 0))
    canvas.alpha_composite(btn_save.convert("RGBA"), (240, 170))
    canvas.alpha_composite(btn_load.convert("RGBA"), (500, 170))
    return canvas.convert("RGB")


def _compose_eye_preview(eye_img: Image.Image, theme: str) -> Image.Image:
    bg_cols = {
        "original": (20, 16, 18),
        "princess": (92, 54, 76),
        "daylight": (78, 66, 56),
        "pastel": (68, 66, 102),
    }
    canvas = Image.new("RGBA", eye_img.size, (*bg_cols[theme], 255))
    canvas.alpha_composite(eye_img.convert("RGBA"), (0, 0))
    return canvas.convert("RGB")


def generate_qa_and_preview(
    touqi_dir: str | Path,
    steam_dir: str | Path,
    cache_dir: str | Path,
    overrides_by_theme: dict[str, dict[str, Path]],
    out_sheet_path: str | Path,
    out_html_path: str | Path,
) -> dict[str, Path]:
    """4열(원본 한패 / 공주풍 / 햇살 잡지사 / 파스텔 민트) × 6행 고화질 QA 시트 및 `preview.html` 생성."""
    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    mods_root = Path(__file__).resolve().parent.parent
    pack = _import_pack_module(touqi_path)
    pack_search_dirs = _resolve_pack_search_dirs(touqi_path, steam_path, mods_root)
    fm_entries, _, map_entries = _load_index_and_map_multi(pack, pack_search_dirs)
    by_url = {e.url: e for e in fm_entries}
    me_by_path = {m.path: m for m in map_entries}
    ko_img_dir = _resolve_ko_img_dir(touqi_path)
    ko_manifest = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))

    def load_img(theme: str, lpath: str) -> Image.Image:
        if theme != "original" and lpath in overrides_by_theme.get(theme, {}):
            return Image.open(overrides_by_theme[theme][lpath])
        if lpath in ko_manifest and (ko_img_dir / ko_manifest[lpath]).is_file():
            return Image.open(ko_img_dir / ko_manifest[lpath])
        me = me_by_path[lpath]
        raw = _read_entry_bytes_multi(pack, by_url[pack.shareres_url(me.hash_str)], pack_search_dirs)
        return Image.open(io.BytesIO(raw))

    cols = [
        ("original", "원본 한패 (Original)"),
        ("princess", "로얄 공주풍 (Princess)"),
        ("daylight", "햇살 잡지사 (Daylight)"),
        ("pastel", "파스텔 민트 (Pastel)"),
    ]
    rows = [
        ("dialog", "1. 대화창 + 초상화 + 가상 한글 대사"),
        ("choice", "2. 선택지 버튼(일반/호버) + 타이머"),
        ("forum", "3. 포럼 홈 + 한글 게시글 목록"),
        ("menu", "4. 메인 메뉴 + 저장/불러오기 버튼"),
        ("save", "5. 세이브 / 로드 (저장 기록)"),
        ("eyes", "6. 공포 눈알 → 장미·반짝이"),
    ]

    # 각 셀 고화질 렌더 및 preview용 개별 썸네일 저장
    thumbs_dir = Path(cache_dir) / "_preview_thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    cell_imgs: dict[tuple[str, str], Image.Image] = {}
    for theme_key, _ in cols:
        cell_imgs[("dialog", theme_key)] = _compose_dialog_preview(
            load_img(theme_key, "Graphics/Half/对话框1.png"),
            load_img(theme_key, "Graphics/Half/对话头像框.png"),
            theme_key,
        )
        cell_imgs[("choice", theme_key)] = _compose_choice_preview(
            load_img(theme_key, "Graphics/Button/选项框A.png"),
            load_img(theme_key, "Graphics/Button/选项框B.png"),
            load_img(theme_key, "Graphics/Other/限时条A.png"),
            load_img(theme_key, "Graphics/Other/限时条B.png"),
            theme_key,
        )
        cell_imgs[("forum", theme_key)] = _compose_forum_preview(
            load_img(theme_key, "Graphics/Background/论坛主页.jpg"),
            load_img(theme_key, "Graphics/Other/帖子/0/1/1-1.png"),
            load_img(theme_key, "Graphics/Other/帖子/1/1/1/1-1.png"),
        )
        cell_imgs[("menu", theme_key)] = _compose_menu_preview(
            load_img(theme_key, "Graphics/Other/菜单.png"),
            load_img(theme_key, "Graphics/Button/菜单存档A.png"),
            load_img(theme_key, "Graphics/Button/菜单读档B.png"),
        )
        save_im = load_img(theme_key, "Graphics/UI/档案.png").convert("RGBA")
        save_bg = Image.new("RGBA", save_im.size, (48, 38, 46, 255))
        save_bg.alpha_composite(save_im)
        cell_imgs[("save", theme_key)] = save_bg.convert("RGB")
        cell_imgs[("eyes", theme_key)] = _compose_eye_preview(
            load_img(theme_key, "Graphics/Oafs/对话框眼睛/3.png"),
            theme_key,
        )

        for rkey, _ in rows:
            cell_imgs[(rkey, theme_key)].save(thumbs_dir / f"{rkey}_{theme_key}.png", format="PNG", optimize=True)

    # 4열 × 6행 QA 시트 조립
    cell_w, cell_h = 520, 292
    pad = 16
    header_h = 56
    row_label_h = 34
    total_w = pad + len(cols) * (cell_w + pad)
    total_h = header_h + pad + len(rows) * (row_label_h + cell_h + pad)

    sheet = Image.new("RGB", (total_w, total_h), (248, 244, 247))
    draw = ImageDraw.Draw(sheet)
    f_title = _load_ko_font(22)
    f_row = _load_ko_font(18)

    # 열 헤더
    header_bg = {
        "original": (72, 42, 46),
        "princess": (214, 118, 158),
        "daylight": (152, 134, 96),
        "pastel": (124, 146, 184),
    }
    for ci, (tkey, tlabel) in enumerate(cols):
        x0 = pad + ci * (cell_w + pad)
        draw.rounded_rectangle([x0, 10, x0 + cell_w, header_h - 4], radius=10, fill=header_bg[tkey])
        draw.text((x0 + 18, 18), tlabel, font=f_title, fill=(255, 252, 254))

    for ri, (rkey, rlabel) in enumerate(rows):
        ry = header_h + pad + ri * (row_label_h + cell_h + pad)
        draw.text((pad + 4, ry + 4), rlabel, font=f_row, fill=(64, 42, 58))
        cy = ry + row_label_h
        for ci, (tkey, _) in enumerate(cols):
            cx = pad + ci * (cell_w + pad)
            draw.rounded_rectangle([cx - 2, cy - 2, cx + cell_w + 2, cy + cell_h + 2], radius=8, fill=(224, 212, 220))
            im = cell_imgs[(rkey, tkey)]
            # 비율 유지 레터박스 핏
            sc = min(cell_w / im.width, cell_h / im.height)
            nw, nh = max(1, int(im.width * sc)), max(1, int(im.height * sc))
            rs = im.resize((nw, nh), Image.LANCZOS)
            box_bg = Image.new("RGB", (cell_w, cell_h), (34, 30, 36) if tkey == "original" else (246, 240, 244))
            box_bg.paste(rs, ((cell_w - nw) // 2, (cell_h - nh) // 2))
            sheet.paste(box_bg, (cx, cy))

    sheet_path = Path(out_sheet_path)
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, format="PNG", optimize=True)

    # 브라우저 인터랙티브 프리뷰 HTML 생성
    html_path = Path(out_html_path)
    rel_thumbs = Path("cache") / "_preview_thumbs"
    cards_html: list[str] = []
    for rkey, rlabel in rows:
        grid_cells = []
        for tkey, tlabel in cols:
            src_rel = (rel_thumbs / f"{rkey}_{tkey}.png").as_posix()
            grid_cells.append(
                f'<figure class="card theme-{tkey}">'
                f'<figcaption>{tlabel}</figcaption>'
                f'<img src="{src_rel}" alt="{rlabel} - {tlabel}" loading="lazy">'
                f"</figure>"
            )
        cards_html.append(
            f'<section class="row-block"><h2>{rlabel}</h2><div class="grid">{"".join(grid_cells)}</div></section>'
        )

    counts_summary = " · ".join(
        f"{THEME_PALETTES[t]['display_name']}: {len(overrides_by_theme.get(t, {}))}개 파일"
        for t in CUTE_THEMES
    )
    html_doc = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>두칠(頭七) 멀티 UI/UX 스킨 3종 비교 프리뷰</title>
  <style>
    :root {{
      --bg: #fdf7fa;
      --fg: #3b2232;
      --accent: #d4729d;
      --border: #ecd4e0;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px 28px 60px;
      font-family: "Malgun Gothic", "Noto Sans KR", sans-serif;
      background: linear-gradient(160deg, #fff5f9 0%, #f9f4eb 50%, #eef9f6 100%);
      color: var(--fg);
    }}
    header {{
      max-width: 1520px;
      margin: 0 auto 24px;
      padding: 20px 26px;
      border-radius: 18px;
      background: rgba(255, 255, 255, 0.88);
      border: 2px solid #e7bfd2;
      box-shadow: 0 10px 28px rgba(154, 96, 128, 0.12);
    }}
    h1 {{ margin: 0 0 8px; font-size: 24px; }}
    .meta {{ color: #6e4a5e; font-size: 14px; margin-bottom: 14px; }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .toolbar button {{
      border: 1.5px solid #d9a7be;
      background: #fff;
      color: #4a243a;
      padding: 8px 16px;
      border-radius: 999px;
      font-weight: 700;
      cursor: pointer;
      transition: all .15s ease;
    }}
    .toolbar button.active, .toolbar button:hover {{
      background: #d86e9c;
      color: #fff;
      border-color: #c25586;
    }}
    main {{ max-width: 1520px; margin: 0 auto; }}
    .row-block {{
      margin-bottom: 28px;
      padding: 18px 20px;
      border-radius: 16px;
      background: rgba(255, 255, 255, 0.85);
      border: 1.5px solid var(--border);
    }}
    .row-block h2 {{ margin: 0 0 14px; font-size: 18px; color: #4c2840; }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
    }}
    .grid.focus-two {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
    .card {{
      margin: 0;
      border-radius: 12px;
      overflow: hidden;
      border: 1.5px solid #e4cdd9;
      background: #fff;
      box-shadow: 0 4px 12px rgba(90, 52, 74, 0.08);
    }}
    .card.hidden {{ display: none; }}
    .card figcaption {{
      padding: 8px 12px;
      font-size: 13px;
      font-weight: 700;
      background: #f8ecf2;
      color: #4c2840;
    }}
    .card.theme-original figcaption {{ background: #3f2428; color: #fce8eb; }}
    .card.theme-princess figcaption {{ background: #f8cfe0; color: #541d38; }}
    .card.theme-daylight figcaption {{ background: #efe3ca; color: #4a3520; }}
    .card.theme-pastel figcaption {{ background: #d8f2eb; color: #2d2b58; }}
    .card img {{
      display: block;
      width: 100%;
      height: auto;
      background: #221c22;
    }}
    .sheet-link {{
      margin-top: 16px;
      text-align: center;
      font-size: 14px;
    }}
    .sheet-link a {{ color: #b54578; font-weight: 700; }}
    @media (max-width: 1080px) {{
      .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>두칠(頭七) 밝은 멀티 UI/UX 스킨 3종 전후 비교</h1>
    <div class="meta">한글 식자 UI 100% 보존 · 원본 해상도 100% 일치 · 공포 눈알 → 장미·반짝이 교체 · {counts_summary}</div>
    <div class="toolbar">
      <button class="active" data-mode="all">4종 전체 비교</button>
      <button data-mode="princess">원본 vs 로얄 공주풍</button>
      <button data-mode="daylight">원본 vs 햇살 잡지사</button>
      <button data-mode="pastel">원본 vs 파스텔 민트</button>
    </div>
  </header>
  <main>
    {"".join(cards_html)}
    <div class="sheet-link">통합 비교 시트 이미지: <a href="qa_skins_sheet.png" target="_blank">qa_skins_sheet.png 열기</a></div>
  </main>
  <script>
    const buttons = document.querySelectorAll('.toolbar button');
    const grids = document.querySelectorAll('.grid');
    buttons.forEach(btn => {{
      btn.addEventListener('click', () => {{
        buttons.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const mode = btn.dataset.mode;
        grids.forEach(g => {{
          g.classList.toggle('focus-two', mode !== 'all');
          g.querySelectorAll('.card').forEach(c => {{
            if (mode === 'all') {{
              c.classList.remove('hidden');
            }} else {{
              const keep = c.classList.contains('theme-original') || c.classList.contains('theme-' + mode);
              c.classList.toggle('hidden', !keep);
            }}
          }});
        }});
      }});
    }});
  </script>
</body>
</html>
"""
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_doc, encoding="utf-8")
    return {"sheet": sheet_path, "html": html_path}


def _wcag_luminance(rgb: tuple[float, float, float]) -> float:
    def _lin(v: float) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def _wcag_contrast(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    l1, l2 = _wcag_luminance(c1), _wcag_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _stretch_dm_bubble_engine_sim(bubble: Image.Image, target_h: int) -> Image.Image:
    """실제 Touqi.exe 다중 줄 DM처럼 상단 슬라이스를 크게 늘린 9-slice/상단 스트레치 시뮬레이션."""
    b = bubble.convert("RGBA")
    w, h = b.size
    top_cap = 2
    stretch_end = 14
    bot_keep = h - stretch_end
    mid_target = max(1, target_h - top_cap - bot_keep)
    out = Image.new("RGBA", (w, target_h), (0, 0, 0, 0))
    out.paste(b.crop((0, 0, w, top_cap)), (0, 0))
    stretched = b.crop((0, top_cap, w, stretch_end)).resize((w, mid_target), Image.BILINEAR)
    out.paste(stretched, (0, top_cap))
    out.paste(b.crop((0, stretch_end, w, h)), (0, top_cap + mid_target))
    return out


def generate_contrast_fix_qa_sheet(
    overrides_by_theme: dict[str, dict[str, Path]],
    out_path: str | Path,
) -> Path:
    """3테마(`princess`/`daylight`/`pastel`)의 `贴心提示.png`(+`我知道了.png`) 및 `气泡.png`(원본+3배 세로 스트레치+흰 글자) 검수 시트 생성."""
    cols = [
        ("princess", "로얄 공주풍 (Princess)", (214, 118, 158)),
        ("daylight", "햇살 잡지사 (Daylight)", (152, 134, 96)),
        ("pastel", "파스텔 민트 (Pastel)", (124, 146, 184)),
    ]

    col_w = 560
    pad = 18
    header_h = 54
    row1_h = 340  # 贴心提示 + 알겠어요 합성
    row2_h = 128  # 气泡.png 원본(476x56) + 1줄 흰 글자
    row3_h = 248  # 气泡.png 3배 세로 스트레치(168px) + 다중 줄 흰 글자 (엔진 상단 스트레치 + 전체 3배)
    lbl_h = 30

    total_w = pad + len(cols) * (col_w + pad)
    total_h = header_h + pad + (lbl_h + row1_h + pad) + (lbl_h + row2_h + pad) + (lbl_h + row3_h + pad)

    sheet = Image.new("RGB", (total_w, total_h), (248, 245, 247))
    draw = ImageDraw.Draw(sheet)
    f_hdr = _load_ko_font(21)
    f_lbl = _load_ko_font(17)
    f_dm = _load_ko_font(18)
    f_sm = _load_ko_font(14)

    for ci, (_, title, hcol) in enumerate(cols):
        x0 = pad + ci * (col_w + pad)
        draw.rounded_rectangle([x0, 10, x0 + col_w, header_h - 4], radius=10, fill=hcol)
        draw.text((x0 + 18, 16), title, font=f_hdr, fill=(255, 252, 254))

    y_row1_lbl = header_h + pad
    y_row1 = y_row1_lbl + lbl_h
    y_row2_lbl = y_row1 + row1_h + pad
    y_row2 = y_row2_lbl + lbl_h
    y_row3_lbl = y_row2 + row2_h + pad
    y_row3 = y_row3_lbl + lbl_h

    draw.text((pad, y_row1_lbl + 3), "1. 조작 안내 노트 (밝은 종이 배경 + 본문 & 우측 세로 '알겠어요' 4글자 합성)", font=f_lbl, fill=(58, 38, 52))
    draw.text((pad, y_row2_lbl + 3), "2. 개인 DM 말풍선 원본 (476×56 얇은 1.5px 테두리 + 균일 단색 본체 + 1줄 흰 글자)", font=f_lbl, fill=(58, 38, 52))
    draw.text((pad, y_row3_lbl + 3), "3. 다중 줄 DM 3배 세로 스트레치 시뮬레이션 (상단 슬라이스 스트레치 476×168 + 3줄 흰 글자)", font=f_lbl, fill=(58, 38, 52))

    for ci, (tkey, _, _) in enumerate(cols):
        x0 = pad + ci * (col_w + pad)
        pal = THEME_PALETTES[tkey]
        ov = overrides_by_theme[tkey]

        # --- Row 1: 贴心提示 + 我知道了 합성 ---
        tip_im = Image.open(ov["Graphics/Half/贴心提示.png"]).convert("RGBA")
        got_im = Image.open(ov["Graphics/Half/我知道了.png"]).convert("RGBA")
        # 실제 인게임처럼 어두운 타이틀 배경 위에 노트 + 우측 세로 '알겠어요' 배치
        comp1 = Image.new("RGBA", tip_im.size, (58, 42, 46, 255))
        comp1.alpha_composite(tip_im, (0, 0))
        comp1.alpha_composite(got_im, (824, 232))
        sc1 = min((col_w - 12) / comp1.width, (row1_h - 32) / comp1.height)
        rs1 = comp1.convert("RGB").resize((int(comp1.width * sc1), int(comp1.height * sc1)), Image.LANCZOS)
        draw.rounded_rectangle([x0, y_row1, x0 + col_w, y_row1 + row1_h], radius=10, fill=(236, 228, 233))
        sheet.paste(rs1, (x0 + (col_w - rs1.width) // 2, y_row1 + 6))
        cr_main = _wcag_contrast(pal["tip_paper"], pal["tip_ink"])
        cr_acc = _wcag_contrast(pal["tip_paper"], pal["tip_accent_ink"])
        draw.text(
            (x0 + 12, y_row1 + row1_h - 24),
            f"본문 명암비 {cr_main:.1f}:1 · '겠/어' 강조 {cr_acc:.1f}:1 (목표 ≥ 7.0:1)",
            font=f_sm,
            fill=(56, 36, 50),
        )

        # --- Row 2: 气泡.png 원본(476x56) + 1줄 흰/연회색 글자 ---
        bub_im = Image.open(ov["Graphics/UI/气泡.png"]).convert("RGBA")
        cell2 = Image.new("RGBA", (col_w, row2_h), (24, 20, 26, 255))
        bx = (col_w - bub_im.width) // 2
        by = 20
        cell2.alpha_composite(bub_im, (bx, by))
        d2 = ImageDraw.Draw(cell2)
        d2.text((bx + 18, by + 16), "7. 사건이 일단락될 때마다 글을 올려 정리해 주세요.", font=f_dm, fill=(235, 235, 235, 255))
        cr_w = _wcag_contrast(pal["dm_bubble_bg"], (255, 255, 255))
        cr_g = _wcag_contrast(pal["dm_bubble_bg"], (192, 192, 192))
        d2.text((14, row2_h - 28), f"내부 단색 RGB{pal['dm_bubble_bg']} · 흰글자 {cr_w:.1f}:1 / 연회색(192) {cr_g:.1f}:1", font=f_sm, fill=(218, 210, 218, 255))
        sheet.paste(cell2.convert("RGB"), (x0, y_row2))

        # --- Row 3: 气泡.png 3배 세로 스트레치(476x168) + 다중 줄 흰 글자 ---
        stretched = _stretch_dm_bubble_engine_sim(bub_im, bub_im.height * 3)
        cell3 = Image.new("RGBA", (col_w, row3_h), (16, 14, 18, 255))
        sx = (col_w - stretched.width) // 2
        sy = 26
        d3 = ImageDraw.Draw(cell3)
        d3.text((sx + 4, 4), "서봉 편집장-풍 (3배 세로 스트레치 476×168 실기 재현)", font=f_sm, fill=(170, 164, 174, 255))
        cell3.alpha_composite(stretched, (sx, sy))
        d3 = ImageDraw.Draw(cell3)
        lines = [
            "6. 우리는 그저 기록자일 뿐입니다. 간섭하지도, 처리하지",
            "도, 해결하지도 않습니다. 사건 속 인물에게 불필요한 감",
            "정을 품지도 마십시오. 인과의 순환이자 자업자득입니다.",
        ]
        for li, line in enumerate(lines):
            d3.text((sx + 16, sy + 18 + li * 48), line, font=f_dm, fill=(236, 236, 236, 255))
        # 상단/중단/하단 픽셀 실측 표시
        s_arr = np.array(stretched)
        top_rgb = tuple(int(v) for v in s_arr[24, stretched.width // 2, :3])
        mid_rgb = tuple(int(v) for v in s_arr[84, stretched.width // 2, :3])
        bot_rgb = tuple(int(v) for v in s_arr[144, stretched.width // 2, :3])
        d3.text(
            (14, row3_h - 28),
            f"상/중/하 실측 RGB: {top_rgb} / {mid_rgb} / {bot_rgb} (상단 늘어짐 0%)",
            font=f_sm,
            fill=(218, 210, 218, 255),
        )
        sheet.paste(cell3.convert("RGB"), (x0, y_row3))

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="PNG", optimize=True)
    return out


if __name__ == "__main__":
    import argparse

    mods_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="두칠 멀티 UI/UX 스킨 3종 빌더")
    parser.add_argument("--touqi-dir", type=Path, default=ko_patch.discover_touqi_dir())
    parser.add_argument("--steam-dir", type=Path, default=Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七"))
    parser.add_argument("--cache-dir", type=Path, default=mods_dir / "skins" / "cache")
    parser.add_argument("--theme", choices=["all", *THEMES], default="all")
    parser.add_argument("--no-eyes", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--qa", action="store_true", help="qa_skins_sheet.png, qa_fix_contrast.png 및 preview.html 함께 생성")
    args = parser.parse_args()

    if args.force:
        extract_all_ornaments(mods_dir, force=True)
    target_themes = list(THEMES) if args.theme == "all" else [args.theme]
    built: dict[str, dict[str, Path]] = {}
    for t in target_themes:
        built[t] = build_skin_overrides(
            t,
            args.touqi_dir,
            args.steam_dir,
            args.cache_dir,
            replace_eyes=not args.no_eyes,
            force=args.force,
        )
        print(f"[OK] {t}: {len(built[t])}개 논리 경로 생성 완료")

    if args.qa and all(t in built for t in CUTE_THEMES):
        res = generate_qa_and_preview(
            args.touqi_dir,
            args.steam_dir,
            args.cache_dir,
            built,
            mods_dir / "skins" / "qa_skins_sheet.png",
            mods_dir / "skins" / "preview.html",
        )
        fix_qa = generate_contrast_fix_qa_sheet(built, mods_dir / "skins" / "qa_fix_contrast.png")
        print(f"[OK] QA 시트: {res['sheet']}, 명암비 검수 시트: {fix_qa}, 프리뷰: {res['html']}")
