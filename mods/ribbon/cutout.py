"""고품질 크로마키 누끼 + 경계 그린 스필 제거 모듈 (V1 파스텔 4종 + V2 두칠 26종).

- V1 (`assets/raw/` -> `assets/cutout/`): 기존 4종 파스텔 리본 하위 호환 유지.
- V2 (`assets/raw_v2/` -> `assets/cutout_v2/`): 두칠 원작 화풍(굵은 미색/순백 스티커 외곽선) 26종.
  1) 4변 테두리 시작 4-연결 flood-fill로 외부 형광 초록(#00FF00) 배경만 제거 (내부 연두/올리브/청록/이끼색 100% 보존).
  2) 외곽 굵은 미색/순백 스티커 테두리를 깎지 않고 100% 선명하게 보존.
  3) 경계 1~2px의 초록 번짐(green spill)만 알파 매팅 + 디프린지 색상 복원으로 제거(어두운/밝은 배경 모두 초록 0px).
  4) `ribbon/qa_cutouts_v2.png`에 26종 누끼를 체크보드 + 다크 배경으로 나란히 검수 시트 생성.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

RIBBON_NAMES: tuple[str, ...] = (
    "ribbon_pink",
    "ribbon_rose_gold",
    "ribbon_mint_lavender",
    "ribbon_side_clip",
)

RIBBON_V2_NAMES: tuple[str, ...] = (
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
    "office_a1",
    "doll_lace_a5",
)

# 프로젝트 기본 경로 (ribbon/cutout.py 기준 상위 디렉터리)
MODS_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = MODS_ROOT / "assets" / "raw"
DEFAULT_CUTOUT_DIR = MODS_ROOT / "assets" / "cutout"
DEFAULT_QA_PATH = Path(__file__).resolve().parent / "qa_cutouts.png"

DEFAULT_RAW_V2_DIR = MODS_ROOT / "assets" / "raw_v2"
DEFAULT_CUTOUT_V2_DIR = MODS_ROOT / "assets" / "cutout_v2"
DEFAULT_QA_V2_PATH = Path(__file__).resolve().parent / "qa_cutouts_v2.png"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/malgunbd.ttf"),
        Path("C:/Windows/Fonts/malgun.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ]
    for p in candidates:
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def chroma_cutout_rgba(rgb: np.ndarray) -> np.ndarray:
    """V1 리본용: RGB ndarray (H, W, 3) uint8에서 네온 그린 배경을 제거한 RGBA ndarray를 반환합니다."""
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError(f"RGB 이미지 형식이 아닙니다: {rgb.shape}")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)  # H: 0..179 (deg/2), S: 0..255, V: 0..255

    r = rgb[:, :, 0].astype(np.float32)
    g = rgb[:, :, 1].astype(np.float32)
    b = rgb[:, :, 2].astype(np.float32)
    hue = hsv[:, :, 0]
    sat = hsv[:, :, 1]

    max_rb = np.maximum(r, b)
    g_excess = g - max_rb

    # 1) 네온 그린 후보 (Hue 90~150° => OpenCV H 45~75, 강한 G 우세, 높은 채도)
    neon_cand = (g > 140.0) & (g_excess > 45.0) & (hue >= 45) & (hue <= 75) & (sat > 95)

    # 4변 테두리에서 시작하는 flood-fill (연결 성분)
    _, labels = cv2.connectedComponents(neon_cand.astype(np.uint8), connectivity=4)
    border_labels = (
        set(np.unique(labels[0, :]).tolist())
        | set(np.unique(labels[-1, :]).tolist())
        | set(np.unique(labels[:, 0]).tolist())
        | set(np.unique(labels[:, -1]).tolist())
    )
    border_labels.discard(0)
    bg_mask = np.isin(labels, list(border_labels))

    # 2) V1 레이스/장식 사이에 고립된 '순수 형광 네온 그린' 내부 홀 추가 제거
    strict_internal_seed = (
        (~bg_mask)
        & (g > 145.0)
        & (g_excess > 52.0)
        & (hue >= 45)
        & (hue <= 75)
        & (sat > 110)
    )
    if np.any(strict_internal_seed):
        int_labels = set(np.unique(labels[strict_internal_seed]).tolist())
        int_labels.discard(0)
        if int_labels:
            bg_mask |= np.isin(labels, list(int_labels))
        bg_mask |= strict_internal_seed

    fg_u8 = (~bg_mask).astype(np.uint8)
    dist_to_bg = cv2.distanceTransform(fg_u8, cv2.DIST_L2, 5)

    # 3) 경계 1~2px 부드러운 알파 페더링
    alpha = np.where(bg_mask, 0.0, 255.0).astype(np.float32)
    edge_band = (~bg_mask) & (dist_to_bg <= 2.6)
    green_tint_edge = edge_band & (hue >= 38) & (hue <= 82) & (g_excess > 8.0)

    edge_factor = np.clip(1.0 - (g_excess - 8.0) / 44.0, 0.0, 1.0)
    outer_1px = (~bg_mask) & (dist_to_bg <= 1.15)
    outer_factor = np.where(
        outer_1px & (g_excess > 2.0) & (hue >= 36) & (hue <= 84),
        np.clip(1.0 - (g_excess - 2.0) / 36.0, 0.0, 1.0),
        1.0,
    )
    combined_factor = np.where(green_tint_edge, np.minimum(edge_factor, outer_factor), outer_factor)
    alpha = np.where(edge_band, alpha * combined_factor, alpha)

    alpha_blur = cv2.GaussianBlur(alpha, (3, 3), sigmaX=0.55)
    aa_zone = (dist_to_bg > 0.0) & (dist_to_bg <= 1.6)
    alpha = np.where(aa_zone, np.minimum(alpha, alpha_blur), alpha)
    alpha = np.where(bg_mask, 0.0, alpha)
    alpha = np.where(alpha < 6.0, 0.0, alpha)

    # 4) 경계 픽셀 그린 스필 제거: G = min(G, (R + B) / 2)
    spill_zone = (dist_to_bg <= 3.5) & (alpha > 0.0)
    avg_rb = 0.5 * (r + b)
    g_out = np.where(spill_zone, np.minimum(g, avg_rb), g)
    r_out = r.copy()
    b_out = b.copy()

    semi_zone = spill_zone & (alpha < 235.0) & (g > avg_rb)
    if np.any(semi_zone):
        g_out = np.where(semi_zone, np.minimum(g_out, avg_rb * 0.96), g_out)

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


def chroma_cutout_v2_rgba(rgb: np.ndarray) -> np.ndarray:
    """V2 두칠 화풍 스티커 리본용 크로마키 누끼.

    - 4변 테두리 시작 4-연결 flood-fill로 외부 형광 초록(#00FF00) 배경만 제거.
    - 내부 구멍을 절대 뚫지 않아 연두/올리브/청록/이끼색 등 리본 내부 색을 100% 보존.
    - 바깥의 굵은 미색/순백 스티커 외곽선을 깎지 않고 100% 선명하게 보존.
    - 경계 1~2px의 초록 블리딩을 흰/미색 스티커 × #00FF00 알파 매팅 공식으로 정확히 디프린지.
    """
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

    # 1) 순수 형광 네온 그린 후보 (미색/순백 스티커 테두리는 sat이 매우 낮고 g_excess ≈ 0이므로 절대 침범 안 됨)
    neon_cand = (g > 135.0) & (g_excess > 45.0) & (hue >= 40) & (hue <= 80) & (sat > 85)

    # 4변 테두리 시작 4-연결 flood-fill (오직 외부 연결 배경만!)
    _, labels = cv2.connectedComponents(neon_cand.astype(np.uint8), connectivity=4)
    border_labels = (
        set(np.unique(labels[0, :]).tolist())
        | set(np.unique(labels[-1, :]).tolist())
        | set(np.unique(labels[:, 0]).tolist())
        | set(np.unique(labels[:, -1]).tolist())
    )
    border_labels.discard(0)
    bg_mask = np.isin(labels, list(border_labels))

    # 외부 배경 바로 바깥 1px이 거의 순수 네온 그린(g_excess > 38 & sat > 75)인데
    # 대각선(8-연결)으로 살짝 남은 JPEG 아티팩트 픽셀까지 배경으로 깔끔하게 정리
    bg_dil1 = cv2.dilate(bg_mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    bg_mask |= bg_dil1 & (~bg_mask) & (g > 140.0) & (g_excess > 38.0) & (hue >= 38) & (hue <= 82) & (sat > 75)

    fg_u8 = (~bg_mask).astype(np.uint8)
    dist_to_bg = cv2.distanceTransform(fg_u8, cv2.DIST_L2, 5)

    # 2) 경계 1~2.5px 알파 매팅 + 미색/순백 스티커 외곽선 100% 보존
    #    흰/미색 스티커 테두리(F_r≈F_g≈F_b≈245)와 #00FF00 배경이 α로 섞이면:
    #    g_over_avg = (1 - α) * 255  =>  α = 1 - g_over_avg / 255
    alpha = np.where(bg_mask, 0.0, 255.0).astype(np.float32)

    edge_zone = (~bg_mask) & (dist_to_bg <= 2.6)
    green_edge = edge_zone & (g_over_avg > 6.0) & (hue >= 34) & (hue <= 86)

    # 부드러운 알파 추정: g_over_avg가 6 이하(순수 흰/미색)는 α=1.0 그대로 유지해 스티커 외곽선 두께 100% 보존!
    # g_over_avg가 6..75 구간에서 자연스럽게 1.0 -> 0.0으로 감쇠
    est_alpha_f = np.clip(1.0 - (g_over_avg - 5.0) / 70.0, 0.0, 1.0)
    alpha = np.where(green_edge, 255.0 * est_alpha_f, alpha)

    # 최외곽 1.4px에만 아주 미세한 안티앨리어싱 적용 (스티커 테두리를 깎지 않기 위해 sigma 작게 유지)
    alpha_aa = cv2.GaussianBlur(alpha, (3, 3), sigmaX=0.48)
    aa_zone = (dist_to_bg > 0.0) & (dist_to_bg <= 1.45)
    alpha = np.where(aa_zone, np.minimum(alpha, alpha_aa), alpha)
    alpha = np.where(bg_mask | (alpha < 8.0), 0.0, alpha)

    # 3) 경계 1~3.5px 그린 스필 완벽 제거 + 반투명 흰 테두리 색상 복원 (defringe)
    #    어두운 배경/밝은 배경 어디에 올려도 초록 0px + 회색 칙칙함 0px!
    r_out = r.copy()
    g_out = g.copy()
    b_out = b.copy()

    spill_zone = (dist_to_bg <= 3.6) & (alpha > 0.0)
    # 반투명 경계 픽셀에서 #00FF00 배경 혼합으로 어두워진 R, B를 α로 되살려 원래 미색/순백 외곽선 복원
    semi_sticker = spill_zone & (alpha < 250.0) & (g_over_avg > 4.0)
    if np.any(semi_sticker):
        a_norm = np.clip(alpha / 255.0, 0.18, 1.0)
        # 흰/미색 스티커 경계인 경우 원래 R, B가 밝음(un-premultiply 후 과도 증폭 방지)
        r_rec = np.clip(r / a_norm, r, 252.0)
        b_rec = np.clip(b / a_norm, b, 248.0)
        g_rec = np.clip(0.5 * (r_rec + b_rec), 0.0, 252.0)
        r_out = np.where(semi_sticker, r_rec, r_out)
        b_out = np.where(semi_sticker, b_rec, b_out)
        g_out = np.where(semi_sticker, g_rec, g_out)

    # 경계 3.6px 내 남은 모든 초록 우세 픽셀의 G를 avg(R, B)로 깔끔히 클램핑
    avg_rb_out = 0.5 * (r_out + b_out)
    g_out = np.where(spill_zone & (g_out > avg_rb_out), avg_rb_out, g_out)

    # 완전 투명 픽셀 RGB는 0으로 초기화 (축소/회전 시 초록 프린지 원천 차단)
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
    """알파 > 8 영역을 기준으로 타이트 바운딩박스 크롭합니다."""
    ys, xs = np.where(rgba[:, :, 3] > 8)
    if len(ys) == 0:
        raise ValueError("누끼 결과에 불투명 픽셀이 없습니다.")
    h, w = rgba.shape[:2]
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    return rgba[y0:y1, x0:x1].copy()


def process_one_ribbon(raw_path: Path, out_path: Path, v2: bool = False) -> Image.Image:
    with Image.open(raw_path) as raw_im:
        rgb = np.array(raw_im.convert("RGB"))
    rgba = chroma_cutout_v2_rgba(rgb) if v2 else chroma_cutout_rgba(rgb)
    cropped = tight_crop_rgba(rgba, pad=2)
    out_img = Image.fromarray(cropped, mode="RGBA")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(out_path, format="PNG", optimize=True)
    return out_img


def _make_checkerboard(w: int, h: int, tile: int = 12, c1=(46, 40, 50), c2=(62, 55, 68)) -> Image.Image:
    yy, xx = np.indices((h, w))
    pat = ((xx // tile) + (yy // tile)) % 2
    arr = np.empty((h, w, 4), dtype=np.uint8)
    arr[pat == 0] = (*c1, 255)
    arr[pat == 1] = (*c2, 255)
    return Image.fromarray(arr, mode="RGBA")


def generate_qa_cutouts(cutout_paths: dict[str, Path], qa_path: Path) -> Path:
    """V1 4종 누끼 QA 시트 생성 (#1a1418 다크 배경)."""
    bg_color = (26, 20, 24, 255)
    panel_bg = (34, 26, 32, 255)
    border_col = (84, 64, 78, 255)

    cols = len(RIBBON_NAMES)
    cell_w = 420
    top_h = 420
    zoom_h = 240
    header_h = 56
    pad = 24
    gap = 18

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    canvas_h = header_h + top_h + 16 + zoom_h + pad

    canvas = Image.new("RGBA", (canvas_w, canvas_h), bg_color)
    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(22)
    font_label = _load_font(15)
    font_small = _load_font(13)

    draw.text(
        (pad, 14),
        "리본 V1 4종 크로마키 누끼 QA (#1a1418 다크 배경 · 상단: 전체 / 하단: 중앙·경계 확대)",
        fill=(248, 226, 238, 255),
        font=font_title,
    )

    zoom_notes = {
        "ribbon_pink": ("중앙 진주·레이스 틈새 확대", (0.50, 0.42), 0.36),
        "ribbon_rose_gold": ("장미·올리브 잎사귀 보존 확대", (0.50, 0.30), 0.36),
        "ribbon_mint_lavender": ("민트 본체·프릴 경계 확대", (0.50, 0.34), 0.40),
        "ribbon_side_clip": ("기울어진 핀 외곽·그린스필 확대", (0.50, 0.45), 0.50),
    }

    for idx, name in enumerate(RIBBON_NAMES):
        with Image.open(cutout_paths[name]) as im_in:
            img = im_in.convert("RGBA")
        arr = np.array(img)
        w, h = img.size
        x0 = pad + idx * (cell_w + gap)
        y0 = header_h
        draw.rounded_rectangle([x0, y0, x0 + cell_w, y0 + top_h], radius=12, fill=panel_bg, outline=border_col, width=1)
        scale = min((cell_w - 36) / w, (top_h - 62) / h)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        thumb = img.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas.alpha_composite(thumb, (x0 + (cell_w - nw) // 2, y0 + 16 + (top_h - 62 - nh) // 2))

        a = arr[:, :, 3]
        r_c = arr[:, :, 0].astype(np.int16)
        g_c = arr[:, :, 1].astype(np.int16)
        b_c = arr[:, :, 2].astype(np.int16)
        vis = a > 20
        neon_rem = int(np.sum(vis & ((g_c - np.maximum(r_c, b_c)) > 45) & (g_c > 140)))
        opaque_pct = float(np.mean(a > 200) * 100.0)
        draw.text((x0 + 14, y0 + top_h - 44), f"{name}.png ({w}x{h})", fill=(255, 232, 244, 255), font=font_label)
        draw.text(
            (x0 + 14, y0 + top_h - 23),
            f"불투명 {opaque_pct:.1f}% · 잔여 네온그린: {neon_rem}px",
            fill=(155, 240, 190, 255) if neon_rem == 0 else (255, 120, 120, 255),
            font=font_small,
        )

        zy0 = y0 + top_h + 16
        draw.rounded_rectangle([x0, zy0, x0 + cell_w, zy0 + zoom_h], radius=12, fill=panel_bg, outline=border_col, width=1)
        note, (cx_f, cy_f), frac = zoom_notes[name]
        crop_s = max(64, int(min(w, h) * frac))
        cx, cy = int(w * cx_f), int(h * cy_f)
        cl = max(0, min(w - crop_s, cx - crop_s // 2))
        ct = max(0, min(h - crop_s, cy - crop_s // 2))
        crop_im = img.crop((cl, ct, min(w, cl + crop_s), min(h, ct + crop_s)))
        z_scale = min((cell_w - 28) / crop_im.width, (zoom_h - 42) / crop_im.height)
        zw, zh = max(1, int(round(crop_im.width * z_scale))), max(1, int(round(crop_im.height * z_scale)))
        z_thumb = crop_im.resize((zw, zh), Image.Resampling.NEAREST)
        canvas.alpha_composite(z_thumb, (x0 + (cell_w - zw) // 2, zy0 + 8 + (zoom_h - 42 - zh) // 2))
        draw.text((x0 + 14, zy0 + zoom_h - 28), note, fill=(224, 198, 214, 255), font=font_small)

    qa_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(qa_path, format="PNG", optimize=True)
    return qa_path


def generate_qa_cutouts_v2(cutout_paths: dict[str, Path], qa_path: Path) -> Path:
    """V2 두칠 26종 누끼 QA 시트 생성 (좌반 체크보드 + 우반 다크 배경으로 밝은/어두운 배경 동시 검증)."""
    cols = 6
    rows = math.ceil(len(RIBBON_V2_NAMES) / cols)
    box = 230
    cell_w = box + 16
    cell_h = box + 50
    pad = 22
    gap = 12
    header_h = 62

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    canvas_h = header_h + rows * cell_h + (rows - 1) * gap + pad
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (22, 18, 24, 255))
    draw = ImageDraw.Draw(canvas)

    font_title = _load_font(22)
    font_label = _load_font(13)
    font_sub = _load_font(11)

    draw.text(
        (pad, 16),
        f"두칠 V2 캐해 맞춤 리본 {len(RIBBON_V2_NAMES)}종 누끼 QA (좌: 체크보드 / 우: #161218 다크 · 흰 스티커 테두리 100% 보존)",
        fill=(252, 236, 244, 255),
        font=font_title,
    )

    # 좌반 체크보드(밝은 회색) + 우반 다크 배경(#161218) 타일 템플릿
    split_bg = _make_checkerboard(box, box, tile=10, c1=(206, 202, 210), c2=(236, 232, 238))
    dark_half = Image.new("RGBA", (box // 2, box), (22, 18, 24, 255))
    split_bg.paste(dark_half, (box // 2, 0))

    for idx, name in enumerate(RIBBON_V2_NAMES):
        with Image.open(cutout_paths[name]) as im_in:
            img = im_in.convert("RGBA")
        arr = np.array(img)
        w, h = img.size

        r_i, c_i = divmod(idx, cols)
        x0 = pad + c_i * (cell_w + gap)
        y0 = header_h + r_i * (cell_h + gap)
        draw.rounded_rectangle([x0, y0, x0 + cell_w, y0 + cell_h], radius=10, fill=(32, 26, 36, 255), outline=(74, 58, 78, 255), width=1)

        tile = split_bg.copy()
        sc = min((box - 18) / w, (box - 18) / h)
        nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
        thumb = img.resize((nw, nh), Image.Resampling.LANCZOS)
        tile.alpha_composite(thumb, ((box - nw) // 2, (box - nh) // 2))
        canvas.alpha_composite(tile, (x0 + 8, y0 + 8))

        a = arr[:, :, 3]
        r_c = arr[:, :, 0].astype(np.int16)
        g_c = arr[:, :, 1].astype(np.int16)
        b_c = arr[:, :, 2].astype(np.int16)
        vis = a > 20
        # 외곽 3px 이내 경계 초록 할로 검사
        fg_u8 = (a > 20).astype(np.uint8)
        dist = cv2.distanceTransform(fg_u8, cv2.DIST_L2, 5)
        edge_neon = int(np.sum(vis & (dist <= 3.5) & (g_c > 130) & ((g_c - np.maximum(r_c, b_c)) > 35)))
        any_neon = int(np.sum(vis & (g_c > 140) & ((g_c - np.maximum(r_c, b_c)) > 45)))

        draw.text((x0 + 10, y0 + box + 12), f"{name} ({w}x{h})", fill=(255, 238, 246, 255), font=font_label)
        ok_col = (156, 240, 194, 255) if (edge_neon == 0 and any_neon == 0) else (255, 130, 130, 255)
        draw.text(
            (x0 + 10, y0 + box + 30),
            f"경계초록:{edge_neon}px · 잔여네온:{any_neon}px",
            fill=ok_col,
            font=font_sub,
        )

    qa_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(qa_path, format="PNG", optimize=True)
    return qa_path


def ensure_cutouts(
    raw_dir: Path = DEFAULT_RAW_DIR,
    out_dir: Path = DEFAULT_CUTOUT_DIR,
    qa_path: Path | None = DEFAULT_QA_PATH,
    force: bool = False,
) -> dict[str, Path]:
    """V1 4종 리본 누끼 PNG를 보장(최신이면 재사용)하고 경로 맵을 반환합니다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    rebuilt = False

    for name in RIBBON_NAMES:
        raw_path = raw_dir / f"{name}.jpg"
        if not raw_path.is_file():
            raise FileNotFoundError(f"원본 V1 리본 이미지를 찾을 수 없습니다: {raw_path}")
        out_path = out_dir / f"{name}.png"
        need_build = force or (not out_path.is_file()) or (out_path.stat().st_mtime < raw_path.stat().st_mtime)
        if need_build:
            process_one_ribbon(raw_path, out_path, v2=False)
            rebuilt = True
        result[name] = out_path

    if qa_path is not None and (force or rebuilt or not qa_path.is_file()):
        generate_qa_cutouts(result, qa_path)

    return result


def ensure_cutouts_v2(
    raw_dir: Path = DEFAULT_RAW_V2_DIR,
    out_dir: Path = DEFAULT_CUTOUT_V2_DIR,
    qa_path: Path | None = DEFAULT_QA_V2_PATH,
    force: bool = False,
) -> dict[str, Path]:
    """V2 두칠 26종 리본 누끼 PNG를 보장(최신이면 재사용)하고 경로 맵을 반환합니다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    rebuilt = False

    for name in RIBBON_V2_NAMES:
        raw_path = raw_dir / f"{name}.jpg"
        if not raw_path.is_file():
            raise FileNotFoundError(f"원본 V2 리본 이미지를 찾을 수 없습니다: {raw_path}")
        out_path = out_dir / f"{name}.png"
        need_build = force or (not out_path.is_file()) or (out_path.stat().st_mtime < raw_path.stat().st_mtime)
        if need_build:
            process_one_ribbon(raw_path, out_path, v2=True)
            rebuilt = True
        result[name] = out_path

    if qa_path is not None and (force or rebuilt or not qa_path.is_file()):
        generate_qa_cutouts_v2(result, qa_path)

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="리본 크로마키 누끼 및 QA 시트 생성 (V1/V2)")
    parser.add_argument("--version", choices=("v1", "v2", "all"), default="v2")
    parser.add_argument("--force", action="store_true", help="기존 누끼를 덮어쓰고 재생성")
    args = parser.parse_args()

    if args.version in ("v1", "all"):
        out1 = ensure_cutouts(force=args.force)
        print(f"[V1] {len(out1)}종 완료 -> {DEFAULT_CUTOUT_DIR} (QA: {DEFAULT_QA_PATH})")
    if args.version in ("v2", "all"):
        out2 = ensure_cutouts_v2(force=args.force)
        print(f"[V2] {len(out2)}종 완료 -> {DEFAULT_CUTOUT_V2_DIR} (QA: {DEFAULT_QA_V2_PATH})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
