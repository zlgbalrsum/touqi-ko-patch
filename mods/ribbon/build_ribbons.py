"""頭七(두칠) 전 캐릭터 718장 스탠딩 리본 자동 합성기 (V2 두칠 캐해 26종 기본 + V1 파스텔 하위 호환).

주요 기능:
1. 순정 원본 스탠딩 718장 로드 (touqi/backups/original + Steam Asset/data 조합).
2. `style="auto"` / `style="touqi"` (기본): 두칠 원작 화풍(거친 잉크 해칭 + 굵은 미색 스티커 외곽선)
   캐해 맞춤 26종(`assets/cutout_v2/*.png`)을 718장/71명에 100% 정밀 매핑.
   `style="pastel"`: 기존 V1 파스텔 4종(`assets/cutout/ribbon_*.png`) 하위 호환 유지.
3. 64x36 전체 실루엣 + 48x24 상단 머리 실루엣 포즈 클러스터링으로
   같은 포즈 그룹의 모든 표정이 동일한 리본 종류·좌표·각도를 공유(0px 덜컹거림).
4. `y0 < 26` 상단 밀착·모자 캐릭터도 캔버스 위로 잘리지 않게 옆머리/모자 챙 사이드 핀으로 배치.
5. V2는 원작 화풍·흰 스티커 테두리를 해치지 않는 미세 접지 그림자만 원본 알파 내부로 클리핑 합성.
6. 캐시 재사용(`manifest.json` 핑거프린트 검증), `overrides.json` 정밀 보정,
   `qa_contact_sheet_v2.png` 및 `preview.html` 생성 지원.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import base64
import hashlib
import io
import json
import math
import os
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    from .config import RIBBON_V2_SPECS, resolve_v2_ribbon_id
    from .cutout import (
        DEFAULT_CUTOUT_DIR,
        DEFAULT_CUTOUT_V2_DIR,
        DEFAULT_QA_PATH,
        DEFAULT_QA_V2_PATH,
        DEFAULT_RAW_DIR,
        DEFAULT_RAW_V2_DIR,
        ensure_cutouts,
        ensure_cutouts_v2,
    )
except ImportError:
    from config import RIBBON_V2_SPECS, resolve_v2_ribbon_id
    from cutout import (
        DEFAULT_CUTOUT_DIR,
        DEFAULT_CUTOUT_V2_DIR,
        DEFAULT_QA_PATH,
        DEFAULT_QA_V2_PATH,
        DEFAULT_RAW_DIR,
        DEFAULT_RAW_V2_DIR,
        ensure_cutouts,
        ensure_cutouts_v2,
    )

ALGO_VERSION = "2.0.0"

MODS_ROOT = Path(__file__).resolve().parent.parent
RIBBON_DIR = Path(__file__).resolve().parent


sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

DEFAULT_TOUQI_DIR = ko_patch.discover_touqi_dir()
DEFAULT_STEAM_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")
DEFAULT_CACHE_DIR = RIBBON_DIR / "cache"
DEFAULT_OVERRIDES_PATH = RIBBON_DIR / "overrides.json"
DEFAULT_CONTACT_SHEET_PATH = RIBBON_DIR / "qa_contact_sheet.png"
DEFAULT_CONTACT_SHEET_V2_PATH = RIBBON_DIR / "qa_contact_sheet_v2.png"
DEFAULT_PREVIEW_HTML_PATH = RIBBON_DIR / "preview.html"

TARGET_PREFIXES: tuple[str, ...] = (
    "Graphics/Other/立绘/",
    "Graphics/Other/资料/立绘/",
    "Graphics/Half/鬼王立绘/",
    "Graphics/Half/Q版/",
)
EXCLUDED_SUFFIXES: tuple[str, ...] = ("对话框.png",)

# V1 파스텔 하위 호환용 매핑
V1_RIBBON_TYPE_TO_FILE: dict[str, str] = {
    "pink": "ribbon_pink",
    "rose_gold": "ribbon_rose_gold",
    "mint_lavender": "ribbon_mint_lavender",
    "side_clip": "ribbon_side_clip",
}

# 글자·부적·도장·시계 등 거울상 좌우 반전 금지 V2 리본
NON_FLIPPABLE_V2: frozenset[str] = frozenset(
    {"jache", "jubyeon", "bai_wuchang", "beibei", "fang_suying", "daimi"}
)

V1_CHAR_STYLE_MAP: dict[str, tuple[str, int]] = {
    "女主": ("pink", 1),
    "男主": ("rose_gold", -1),
    "主编": ("rose_gold", 1),
    "子车": ("rose_gold", -1),
    "小莫": ("pink", 1),
    "九九": ("mint_lavender", 1),
    "佴和": ("mint_lavender", -1),
    "白岭": ("rose_gold", 1),
    "青城": ("mint_lavender", 1),
    "小朱": ("pink", -1),
    "刘井": ("mint_lavender", -1),
    "嘤嘤": ("pink", 1),
    "糖豆": ("pink", -1),
    "老怀": ("rose_gold", 1),
    "顺子": ("mint_lavender", 1),
    "安": ("pink", -1),
    "桉": ("mint_lavender", 1),
}


@dataclass
class RibbonPlacement:
    ribbon_type: str  # V2: 26종 ribbon_id / V1: pink|rose_gold|mint_lavender|side_clip
    cx: float
    cy: float
    width: int
    angle: float
    side: int
    flip_x: bool
    mode: str  # "crown" | "side_clip"
    y0: int
    head_cx: float
    head_w: float


def _is_v2_style(style: str) -> bool:
    return style in ("auto", "touqi") or (style in RIBBON_V2_SPECS)


def _normalize_style_key(style: str) -> str:
    if style == "touqi":
        return "auto"
    return style


def _load_pack_module(touqi_dir: Path):
    ko_patch.ensure_tools_on_path(touqi_dir)
    import pack  # type: ignore

    return pack


def _resolve_touqi_orig_dir(touqi_dir: Path, fallback: Path) -> Path:
    orig = ko_patch.original_dir(touqi_dir)
    return orig if (orig / "filemap.bin").is_file() else fallback


def _resolve_steam_data_dir(steam_dir: Path) -> Path:
    if (steam_dir / "data00.bin").is_file() or (steam_dir / "filemap.bin").is_file():
        return steam_dir
    cand = steam_dir / "Asset" / "data"
    if cand.is_dir():
        return cand
    raise FileNotFoundError(f"Steam 데이터 폴더를 찾을 수 없습니다: {steam_dir}")


def _extract_category(logical_path: str) -> str:
    for pref in TARGET_PREFIXES:
        if logical_path.startswith(pref):
            return pref.rstrip("/")
    return "Other"


def _pick_v1_style(char_key: str, style_override: str) -> tuple[str, int]:
    if style_override in V1_RIBBON_TYPE_TO_FILE:
        default_side = V1_CHAR_STYLE_MAP.get(char_key, ("pink", 1))[1]
        return style_override, default_side
    if char_key in V1_CHAR_STYLE_MAP:
        return V1_CHAR_STYLE_MAP[char_key]
    for k, v in V1_CHAR_STYLE_MAP.items():
        if k in char_key:
            return v
    h = int(hashlib.sha256(char_key.encode("utf-8")).hexdigest()[:8], 16)
    palette = ("pink", "rose_gold", "mint_lavender")
    return palette[h % 3], (1 if ((h // 3) % 2 == 0) else -1)


def _load_font_pair(size: int) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    ko_font = ImageFont.load_default()
    zh_font = ImageFont.load_default()
    for p in (Path("C:/Windows/Fonts/malgunbd.ttf"), Path("C:/Windows/Fonts/malgun.ttf"), Path("C:/Windows/Fonts/arial.ttf")):
        if p.is_file():
            try:
                ko_font = ImageFont.truetype(str(p), size=size)
                break
            except OSError:
                continue
    for p in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/malgun.ttf")):
        if p.is_file():
            try:
                zh_font = ImageFont.truetype(str(p), size=size)
                break
            except OSError:
                continue
    return ko_font, zh_font


def _is_cjk_ideograph(ch: str) -> bool:
    cp = ord(ch)
    return (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0xF900 <= cp <= 0xFAFF)


def _draw_mixed_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    fill: tuple[int, int, int] | tuple[int, int, int, int],
    ko_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    zh_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    x, y = xy
    if not text:
        return
    runs: list[tuple[bool, str]] = []
    cur_zh = _is_cjk_ideograph(text[0])
    buf = [text[0]]
    for ch in text[1:]:
        is_zh = _is_cjk_ideograph(ch)
        if is_zh == cur_zh:
            buf.append(ch)
        else:
            runs.append((cur_zh, "".join(buf)))
            cur_zh = is_zh
            buf = [ch]
    runs.append((cur_zh, "".join(buf)))

    cur_x = float(x)
    for is_zh, seg in runs:
        fnt = zh_font if is_zh else ko_font
        draw.text((cur_x, y), seg, fill=fill, font=fnt)
        cur_x += draw.textlength(seg, font=fnt)


def _load_overrides(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"v2_exact": {}, "v2_prefix": {}, "exact": {}, "prefix": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "v2_exact": data.get("v2_exact", {}) if isinstance(data.get("v2_exact"), dict) else {},
        "v2_prefix": data.get("v2_prefix", {}) if isinstance(data.get("v2_prefix"), dict) else {},
        "exact": data.get("exact", {}) if isinstance(data.get("exact"), dict) else {},
        "prefix": data.get("prefix", {}) if isinstance(data.get("prefix"), dict) else {},
    }


def _find_override_entry(
    overrides: dict[str, Any], logical_path: str, cluster_id: str, use_v2: bool
) -> dict[str, Any] | None:
    exact_key = "v2_exact" if use_v2 else "exact"
    prefix_key = "v2_prefix" if use_v2 else "prefix"

    exact = overrides.get(exact_key, {})
    if logical_path in exact:
        return exact[logical_path]
    if cluster_id in exact:
        return exact[cluster_id]

    prefix = overrides.get(prefix_key, {})
    best_k = ""
    best_v = None
    fname = logical_path.split("/")[-1]
    for k, v in prefix.items():
        if (logical_path.startswith(k) or fname.startswith(k)) and len(k) > len(best_k):
            best_k = k
            best_v = v
    return best_v


def _main_component_mask(binary_mask: np.ndarray, x_min: int = 0, x_max: int | None = None) -> np.ndarray:
    h, w = binary_mask.shape
    if x_max is None:
        x_max = w
    sub = np.zeros_like(binary_mask, dtype=np.uint8)
    sub[:, x_min:x_max] = binary_mask[:, x_min:x_max].astype(np.uint8)
    n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    if n_labels <= 1:
        return sub > 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    best_label = int(np.argmax(areas)) + 1
    return labels == best_label


def _is_dual_portrait(alpha: np.ndarray) -> bool:
    fg = alpha > 25
    ys, xs = np.where(fg)
    if len(xs) == 0:
        return False
    total_w = int(xs.max() - xs.min() + 1)
    if total_w < 620:
        return False
    mid_band = fg[180:480, 445:515]
    left_mass = int(fg[180:480, :445].sum())
    right_mass = int(fg[180:480, 515:].sum())
    return (mid_band.mean() < 0.03) and (left_mass > 15000) and (right_mass > 15000)


def _row_central_run(row_mask: np.ndarray, ref_cx: float) -> tuple[int, int] | None:
    xs = np.where(row_mask)[0]
    if len(xs) == 0:
        return None
    splits = np.where(np.diff(xs) > 10)[0]
    starts = np.r_[0, splits + 1]
    ends = np.r_[splits, len(xs) - 1]

    best_run: tuple[int, int] | None = None
    best_score = -1e9
    for s, e in zip(starts, ends):
        xl = int(xs[s])
        xr = int(xs[e])
        rw = xr - xl + 1
        dist = 0.0 if (xl <= ref_cx <= xr) else min(abs(ref_cx - xl), abs(ref_cx - xr))
        score = min(rw, 240) - dist * 2.4
        if score > best_score:
            best_score = score
            best_run = (xl, xr)
    return best_run


def _rotated_bbox_size(w: float, h: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(abs(angle_deg))
    c, s = math.cos(rad), math.sin(rad)
    return w * c + h * s, w * s + h * c


def _estimate_single_head(
    alpha: np.ndarray,
    is_qban: bool,
    char_key: str,
    ribbon_id_v2: str,
    style_key: str,
    use_v2: bool,
    cutout_aspects: dict[str, float],
    x_min: int = 0,
    x_max: int | None = None,
    forced_side: int | None = None,
) -> RibbonPlacement:
    h, w = alpha.shape
    if x_max is None:
        x_max = w

    fg_raw = alpha > 25
    main_mask = _main_component_mask(fg_raw, x_min=x_min, x_max=x_max)
    if not np.any(main_mask):
        main_mask = fg_raw.copy()

    ys, xs = np.where(main_mask)
    y0_raw = int(ys.min())
    y1_raw = int(ys.max())
    x0_raw = int(xs.min())
    x1_raw = int(xs.max())
    body_h = max(1, y1_raw - y0_raw + 1)

    mid_y0 = y0_raw + int(body_h * 0.15)
    mid_y1 = min(h, y0_raw + int(body_h * 0.72) + 1)
    mid_xs = np.where(main_mask[mid_y0:mid_y1, :])[1]
    body_cx = float(np.median(mid_xs)) if len(mid_xs) > 0 else 0.5 * (x0_raw + x1_raw)

    y_crown = y0_raw
    min_crown_w = 22 if body_h > 180 else 14
    for y in range(y0_raw, min(h, y0_raw + 48)):
        run = _row_central_run(main_mask[y], body_cx)
        if run is not None and (run[1] - run[0] + 1) >= min_crown_w:
            y_crown = y
            break

    if is_qban:
        scan_lo = min(h - 1, y_crown + 18)
        scan_hi = min(h, y_crown + 115)
    elif body_h < 220:
        scan_lo = min(h - 1, y_crown + max(6, int(body_h * 0.12)))
        scan_hi = min(h, y_crown + max(24, int(body_h * 0.55)))
    else:
        scan_lo = min(h - 1, y_crown + 18)
        scan_hi = min(h, y_crown + 82)

    runs_cx: list[float] = []
    runs_w: list[float] = []
    cur_cx = body_cx
    for y in range(scan_lo, scan_hi):
        run = _row_central_run(main_mask[y], cur_cx)
        if run is None:
            continue
        xl, xr = run
        rw = xr - xl + 1
        rcx = 0.5 * (xl + xr)
        if rw <= (320 if is_qban else 260):
            runs_cx.append(rcx)
            runs_w.append(float(rw))
            cur_cx = 0.7 * cur_cx + 0.3 * rcx

    if runs_w:
        head_cx = float(np.median(runs_cx))
        raw_head_w = float(np.percentile(runs_w, 65)) - 8.0
    else:
        head_cx = body_cx
        raw_head_w = float(min(x1_raw - x0_raw + 1, 180))

    head_w = float(np.clip(raw_head_w, 120.0, 275.0)) if is_qban else float(np.clip(raw_head_w, 84.0, 225.0))

    # V2 두칠 캐해 26종 배치
    if use_v2:
        rtype = style_key if style_key in RIBBON_V2_SPECS else ribbon_id_v2
        spec = RIBBON_V2_SPECS[rtype]
        aspect = cutout_aspects.get(rtype, 0.95)

        # 캐릭터별 선호 방향 (남주는 좌측, 여주는 우측 등 세밀 분기)
        default_side = spec.preferred_side
        if char_key.startswith("男主"):
            default_side = -1
        elif char_key.startswith("女主"):
            default_side = 1
        side = forced_side if forced_side in (-1, 1) else default_side

        is_top_tight = y0_raw < 26
        if is_top_tight:
            # 상단 밀착·모자 캐릭터: 캔버스 위로 잘리지 않게 옆머리/모자 챙 사이드 핀 배치
            base_w = float(np.clip(0.44 * head_w, 52.0, 84.0))
            ribbon_w = int(np.clip(round(base_w * spec.size_bias), 48, 86))
            ribbon_h = max(24.0, ribbon_w * aspect)

            # 리본 고유 기울기를 고려해 목표 각도(±14°)에 맞춤
            target_angle = -15.0 if side > 0 else 15.0
            flip_x = False
            eff_natural = spec.natural_tilt
            if abs(spec.natural_tilt) >= 6.0 and (spec.natural_tilt * target_angle < 0) and (rtype not in NON_FLIPPABLE_V2):
                flip_x = True
                eff_natural = -spec.natural_tilt
            angle = float(np.clip(target_angle - eff_natural, -18.0, 18.0))
            rot_w, rot_h = _rotated_bbox_size(ribbon_w, ribbon_h, angle)

            y_pin = max(32, y0_raw + 34)
            for probe_y in range(y_pin, min(h - 40, y_pin + 85)):
                run = _row_central_run(main_mask[probe_y], head_cx)
                if run is not None:
                    rxl, rxr = run
                    span = rxr - rxl + 1
                    density = float(main_mask[probe_y, rxl : rxr + 1].mean())
                    if span >= 85 and density >= 0.72:
                        y_pin = probe_y
                        break

            # 회전 후 실제 상단 끝이 y>=3 안에 안전하게 들어오도록 보장 (잘림 0px!)
            min_safe_y = max(32.0, rot_h * 0.50 + 4.0)
            y_pin_f = max(float(y_pin), min_safe_y)

            py_int = int(np.clip(round(y_pin_f), 0, h - 1))
            pin_run = _row_central_run(main_mask[py_int], head_cx)
            if pin_run is not None:
                xl, xr = pin_run
                span = xr - xl + 1
                eff_half = min(0.5 * span, 0.56 * head_w)
                if side > 0:
                    edge_x = min(float(xr), head_cx + eff_half)
                    x_pin = edge_x - max(12.0, 0.14 * min(span, head_w))
                    x_pin = max(x_pin, head_cx + 0.24 * head_w)
                else:
                    edge_x = max(float(xl), head_cx - eff_half)
                    x_pin = edge_x + max(12.0, 0.14 * min(span, head_w))
                    x_pin = min(x_pin, head_cx - 0.24 * head_w)
            else:
                x_pin = head_cx + side * 0.35 * head_w

            x_pin = float(np.clip(x_pin, x_min + rot_w * 0.5 + 3.0, x_max - rot_w * 0.5 - 3.0))

            for _ in range(10):
                px_i = int(np.clip(round(x_pin), 0, w - 1))
                py_i = int(np.clip(round(y_pin_f), 0, h - 1))
                patch = main_mask[max(0, py_i - 8) : min(h, py_i + 9), max(0, px_i - 8) : min(w, px_i + 9)]
                if patch.size > 0 and patch.mean() >= 0.55:
                    break
                x_pin -= side * 5.0
                y_pin_f = min(float(h - 40), y_pin_f + 3.0)

            return RibbonPlacement(
                ribbon_type=rtype,
                cx=round(x_pin, 1),
                cy=round(y_pin_f, 1),
                width=ribbon_w,
                angle=round(angle, 1),
                side=side,
                flip_x=flip_x,
                mode="side_clip",
                y0=y0_raw,
                head_cx=round(head_cx, 1),
                head_w=round(head_w, 1),
            )

        # 여백 충분 (y0 >= 26): 정수리 한쪽 배치
        if is_qban:
            base_w = float(np.clip(0.40 * head_w, 58.0, 102.0))
        else:
            base_w = float(np.clip(0.46 * head_w, 52.0, 96.0))
        ribbon_w = int(np.clip(round(base_w * spec.size_bias), 48, 102))
        ribbon_h = max(24.0, ribbon_w * aspect)

        h_val = int(hashlib.md5(char_key.encode("utf-8")).hexdigest()[:4], 16)
        tilt_mag = 10.0 + (h_val % 5)  # 10~14°
        target_angle = -tilt_mag if side > 0 else tilt_mag
        flip_x = False
        eff_natural = spec.natural_tilt
        if abs(spec.natural_tilt) >= 6.0 and (spec.natural_tilt * target_angle < 0) and (rtype not in NON_FLIPPABLE_V2):
            flip_x = True
            eff_natural = -spec.natural_tilt
        angle = float(np.clip(target_angle - eff_natural, -16.0, 16.0))
        rot_w, rot_h = _rotated_bbox_size(ribbon_w, ribbon_h, angle)

        x_pos = head_cx + side * 0.22 * head_w
        x_pos = float(np.clip(x_pos, x_min + rot_w * 0.5 + 3.0, x_max - rot_w * 0.5 - 3.0))

        xi = int(np.clip(round(x_pos), 0, w - 1))
        col_band = main_mask[y0_raw : min(h, y_crown + 90), max(0, xi - 6) : min(w, xi + 7)]
        col_ys = np.where(col_band)[0]
        y_hair_at_x = float(y0_raw + int(np.percentile(col_ys, 5))) if len(col_ys) > 0 else float(y_crown)

        y_formula = float(y_crown) + 0.09 * head_w
        y_pos = max(y_formula, y_hair_at_x + 0.06 * ribbon_h)
        y_pos = min(y_pos, float(y_crown) + 0.25 * head_w)
        y_pos = max(y_pos, rot_h * 0.50 + 3.0)

        for _ in range(8):
            px_i = int(np.clip(round(x_pos), 0, w - 1))
            py_i = int(np.clip(round(y_pos + ribbon_h * 0.14), 0, h - 1))
            patch = main_mask[max(0, py_i - 6) : min(h, py_i + 7), max(0, px_i - 6) : min(w, px_i + 7)]
            if patch.size > 0 and patch.mean() >= 0.35:
                break
            y_pos += 4.0
            x_pos -= side * 2.5

        return RibbonPlacement(
            ribbon_type=rtype,
            cx=round(x_pos, 1),
            cy=round(y_pos, 1),
            width=ribbon_w,
            angle=round(angle, 1),
            side=side,
            flip_x=flip_x,
            mode="crown",
            y0=y0_raw,
            head_cx=round(head_cx, 1),
            head_w=round(head_w, 1),
        )

    # ===== V1 파스텔 하위 호환 모드 (`style="pastel"` 또는 V1 단일 리본) =====
    char_ribbon, default_side = _pick_v1_style(char_key, style_key)
    side = forced_side if forced_side in (-1, 1) else default_side
    use_side_clip = (y0_raw < 26) or (style_key == "side_clip")

    if use_side_clip:
        ribbon_w = int(np.clip(round(0.42 * head_w), 48, 92))
        ribbon_h = int(round(ribbon_w * 0.96))
        y_pin = max(32, y0_raw + 34)
        for probe_y in range(y_pin, min(h - 40, y_pin + 85)):
            run = _row_central_run(main_mask[probe_y], head_cx)
            if run is not None:
                rxl, rxr = run
                if (rxr - rxl + 1) >= 85 and float(main_mask[probe_y, rxl : rxr + 1].mean()) >= 0.72:
                    y_pin = probe_y
                    break
        y_pin_f = max(float(y_pin), max(32.0, ribbon_h * 0.54 + 4.0))
        pin_run = _row_central_run(main_mask[int(np.clip(round(y_pin_f), 0, h - 1))], head_cx)
        if pin_run is not None:
            xl, xr = pin_run
            span = xr - xl + 1
            eff_half = min(0.5 * span, 0.56 * head_w)
            if side > 0:
                x_pin = max(min(float(xr), head_cx + eff_half) - max(12.0, 0.14 * min(span, head_w)), head_cx + 0.24 * head_w)
            else:
                x_pin = min(max(float(xl), head_cx - eff_half) + max(12.0, 0.14 * min(span, head_w)), head_cx - 0.24 * head_w)
        else:
            x_pin = head_cx + side * 0.36 * head_w
        x_pin = float(np.clip(x_pin, x_min + ribbon_w * 0.52 + 4, x_max - ribbon_w * 0.52 - 4))
        for _ in range(10):
            px_i, py_i = int(np.clip(round(x_pin), 0, w - 1)), int(np.clip(round(y_pin_f), 0, h - 1))
            patch = main_mask[max(0, py_i - 8) : min(h, py_i + 9), max(0, px_i - 8) : min(w, px_i + 9)]
            if patch.size > 0 and patch.mean() >= 0.55:
                break
            x_pin -= side * 5.0
            y_pin_f = min(float(h - 40), y_pin_f + 3.0)
        return RibbonPlacement(
            ribbon_type="side_clip",
            cx=round(x_pin, 1),
            cy=round(y_pin_f, 1),
            width=ribbon_w,
            angle=round(-3.0 * side, 1),
            side=side,
            flip_x=(side < 0),
            mode="side_clip",
            y0=y0_raw,
            head_cx=round(head_cx, 1),
            head_w=round(head_w, 1),
        )

    ribbon_type = char_ribbon if char_ribbon != "side_clip" else "pink"
    ribbon_w = int(np.clip(round(0.38 * head_w), 56, 112)) if is_qban else int(np.clip(round(0.45 * head_w), 48, 108))
    ribbon_h = int(round(ribbon_w * 1.0))
    x_pos = float(np.clip(head_cx + side * 0.22 * head_w, x_min + ribbon_w * 0.5 + 4, x_max - ribbon_w * 0.5 - 4))
    xi = int(np.clip(round(x_pos), 0, w - 1))
    col_ys = np.where(main_mask[y0_raw : min(h, y_crown + 90), max(0, xi - 6) : min(w, xi + 7)])[0]
    y_hair = float(y0_raw + int(np.percentile(col_ys, 5))) if len(col_ys) > 0 else float(y_crown)
    y_pos = max(min(max(float(y_crown) + 0.08 * head_w, y_hair + 0.06 * ribbon_h), float(y_crown) + 0.24 * head_w), ribbon_h * 0.44 + 2.0)
    for _ in range(8):
        px_i, py_i = int(np.clip(round(x_pos), 0, w - 1)), int(np.clip(round(y_pos + ribbon_h * 0.14), 0, h - 1))
        patch = main_mask[max(0, py_i - 6) : min(h, py_i + 7), max(0, px_i - 6) : min(w, px_i + 7)]
        if patch.size > 0 and patch.mean() >= 0.35:
            break
        y_pos += 4.0
        x_pos -= side * 2.5
    h_val = int(hashlib.md5(char_key.encode("utf-8")).hexdigest()[:4], 16)
    tilt_mag = 9.0 + (h_val % 5)
    return RibbonPlacement(
        ribbon_type=ribbon_type,
        cx=round(x_pos, 1),
        cy=round(y_pos, 1),
        width=ribbon_w,
        angle=round(-tilt_mag if side > 0 else tilt_mag, 1),
        side=side,
        flip_x=False,
        mode="crown",
        y0=y0_raw,
        head_cx=round(head_cx, 1),
        head_w=round(head_w, 1),
    )


def estimate_placements(
    alpha: np.ndarray,
    is_qban: bool,
    char_key: str,
    ribbon_id_v2: str,
    style_key: str,
    use_v2: bool,
    cutout_aspects: dict[str, float],
) -> list[RibbonPlacement]:
    if _is_dual_portrait(alpha):
        left_p = _estimate_single_head(
            alpha, is_qban, char_key, ribbon_id_v2, style_key, use_v2, cutout_aspects, x_min=0, x_max=470, forced_side=-1
        )
        right_p = _estimate_single_head(
            alpha, is_qban, char_key, ribbon_id_v2, style_key, use_v2, cutout_aspects, x_min=490, x_max=960, forced_side=1
        )
        return [left_p, right_p]
    return [_estimate_single_head(alpha, is_qban, char_key, ribbon_id_v2, style_key, use_v2, cutout_aspects)]


def _apply_override(
    placements: list[RibbonPlacement], ov: dict[str, Any] | None, valid_types: set[str]
) -> list[RibbonPlacement]:
    if not ov:
        return placements
    out: list[RibbonPlacement] = []
    for p in placements:
        np_p = RibbonPlacement(**asdict(p))
        if "ribbon_type" in ov and ov["ribbon_type"] in valid_types:
            np_p.ribbon_type = str(ov["ribbon_type"])
            if np_p.ribbon_type == "side_clip":
                np_p.mode = "side_clip"
        if "abs_width" in ov:
            np_p.width = max(24, int(round(float(ov["abs_width"]))))
        elif "scale" in ov:
            np_p.width = max(24, int(round(np_p.width * float(ov["scale"]))))
        if "abs_cx" in ov:
            np_p.cx = round(float(ov["abs_cx"]), 1)
        elif "dx" in ov:
            np_p.cx = round(np_p.cx + float(ov["dx"]), 1)
        if "abs_cy" in ov:
            np_p.cy = round(float(ov["abs_cy"]), 1)
        elif "dy" in ov:
            np_p.cy = round(np_p.cy + float(ov["dy"]), 1)
        if "abs_angle" in ov:
            np_p.angle = round(float(ov["abs_angle"]), 1)
        elif "angle" in ov:
            np_p.angle = round(np_p.angle + float(ov["angle"]), 1)
        if "side" in ov:
            np_p.side = int(ov["side"])
        if "flip_x" in ov:
            np_p.flip_x = bool(ov["flip_x"])
        out.append(np_p)
    return out


def composite_ribbons_on_sprite(
    base_rgba: Image.Image,
    placements: list[RibbonPlacement],
    cutout_images: dict[str, Image.Image],
    use_v2: bool = True,
) -> Image.Image:
    """원본 960x540 RGBA 스탠딩에 원본 알파로 클리핑된 미세 접지 그림자 + 리본을 합성합니다."""
    w, h = base_rgba.size
    orig_alpha = np.array(base_rgba.getchannel("A"), dtype=np.float32) / 255.0

    ribbon_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for p in placements:
        src = cutout_images[p.ribbon_type]
        if p.flip_x:
            src = src.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        rw = max(16, int(p.width))
        rh = max(16, int(round(src.height * (rw / src.width))))
        resized = src.resize((rw, rh), Image.Resampling.LANCZOS)
        rotated = resized.rotate(p.angle, resample=Image.Resampling.BICUBIC, expand=True) if abs(p.angle) > 0.1 else resized

        px = int(round(p.cx - rotated.width * 0.5))
        py = int(round(p.cy - rotated.height * 0.5))
        src_x0, src_y0 = max(0, -px), max(0, -py)
        dst_x0, dst_y0 = max(0, px), max(0, py)
        copy_w = min(rotated.width - src_x0, w - dst_x0)
        copy_h = min(rotated.height - src_y0, h - dst_y0)
        if copy_w > 0 and copy_h > 0:
            tmp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            tmp.paste(rotated.crop((src_x0, src_y0, src_x0 + copy_w, src_y0 + copy_h)), (dst_x0, dst_y0))
            ribbon_layer = Image.alpha_composite(ribbon_layer, tmp)

    # 그림자 파라미터: V2는 원작 화풍 + 흰 스티커 테두리를 해치지 않는 미세 접지 그림자만 조심스럽게 적용
    if use_v2:
        sh_rgb, sh_max_a, sh_blur, sh_off = (24, 16, 26), 58.0, 1.8, (1, 2)
    else:
        sh_rgb, sh_max_a, sh_blur, sh_off = (35, 12, 24), 105.0, 3.0, (1, 3)

    rib_a = ribbon_layer.getchannel("A")
    shifted_a = Image.new("L", (w, h), 0)
    shifted_a.paste(rib_a, sh_off)
    blurred_a = shifted_a.filter(ImageFilter.GaussianBlur(radius=sh_blur))

    # 원본 캐릭터 불투명 알파 내부로만 클리핑 (투명 배경에 0px 삐져나옴)
    sh_arr = np.array(blurred_a, dtype=np.float32) * (sh_max_a / 255.0) * orig_alpha
    shadow_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    shadow_rgba[:, :, 0] = sh_rgb[0]
    shadow_rgba[:, :, 1] = sh_rgb[1]
    shadow_rgba[:, :, 2] = sh_rgb[2]
    shadow_rgba[:, :, 3] = np.clip(np.rint(sh_arr), 0, 255).astype(np.uint8)

    out = Image.alpha_composite(base_rgba, Image.fromarray(shadow_rgba, mode="RGBA"))
    out = Image.alpha_composite(out, ribbon_layer)
    return out


def _compute_cache_fingerprint(
    cutout_paths: dict[str, Path],
    overrides_path: Path,
    style_key: str,
    use_v2: bool,
) -> str:
    h = hashlib.sha256()
    h.update(f"algo={ALGO_VERSION}|v2={use_v2}|style={style_key}\n".encode("utf-8"))
    for k in sorted(cutout_paths):
        p = cutout_paths[k]
        h.update(k.encode("utf-8"))
        h.update(hashlib.sha256(p.read_bytes()).digest())
    if overrides_path.is_file():
        h.update(overrides_path.read_bytes())
    cfg_p = RIBBON_DIR / "config.py"
    if cfg_p.is_file():
        h.update(cfg_p.read_bytes())
    return h.hexdigest()


def _safe_cache_rel_path(logical_path: str) -> str:
    digest = hashlib.sha1(logical_path.encode("utf-8")).hexdigest()[:12]
    stem = logical_path.split("/")[-1].rsplit(".", 1)[0]
    safe_stem = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in stem)[:40]
    cat = _extract_category(logical_path).replace("/", "_")
    return f"{cat}/{digest}_{safe_stem}.png"


def _load_target_sprites(touqi_dir: Path, steam_dir: Path) -> list[tuple[str, bytes]]:
    pack = _load_pack_module(touqi_dir)
    fallback = _resolve_steam_data_dir(steam_dir)
    primary = _resolve_touqi_orig_dir(touqi_dir, fallback)
    fm_entries, _, map_entries = pack.load_index_and_map(primary, fallback)
    by_url = {e.url: e for e in fm_entries}

    items: list[tuple[str, bytes]] = []
    for me in map_entries:
        if any(me.path.startswith(p) for p in TARGET_PREFIXES):
            if any(me.path.endswith(ex) for ex in EXCLUDED_SUFFIXES):
                continue
            url = pack.shareres_url(me.hash_str)
            data = pack.read_entry_bytes(by_url[url], primary, fallback)
            items.append((me.path, data))
    items.sort(key=lambda x: x[0])
    return items


def build_ribbon_overrides(
    touqi_dir: Path | str = DEFAULT_TOUQI_DIR,
    steam_dir: Path | str = DEFAULT_STEAM_DIR,
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
    style: str = "auto",
    force: bool = False,
    overrides_path: Path | str = DEFAULT_OVERRIDES_PATH,
    raw_dir: Path | str | None = None,
    cutout_dir: Path | str | None = None,
) -> dict[str, Path]:
    """718장 스탠딩에 리본을 합성하고 {논리 경로: 생성 PNG 경로} 맵을 반환합니다.

    - `style="auto"` / `style="touqi"`: V2 두칠 화풍 캐해 맞춤 26종 사용 (기본).
    - `style="pastel"` (또는 `"pink"`/`"rose_gold"`/`"mint_lavender"`/`"side_clip"`): 기존 V1 파스텔 하위 호환.
    - 캐시가 최신이면 즉시 재사용합니다.
    """
    touqi_p = Path(touqi_dir)
    steam_p = Path(steam_dir)
    cache_p = Path(cache_dir)
    ov_p = Path(overrides_path)

    style_key = _normalize_style_key(style)
    use_v2 = _is_v2_style(style_key)

    if use_v2:
        r_dir = Path(raw_dir) if raw_dir is not None else DEFAULT_RAW_V2_DIR
        c_dir = Path(cutout_dir) if cutout_dir is not None else DEFAULT_CUTOUT_V2_DIR
        cutout_paths = ensure_cutouts_v2(raw_dir=r_dir, out_dir=c_dir, qa_path=DEFAULT_QA_V2_PATH, force=False)
        valid_types = set(RIBBON_V2_SPECS.keys())
    else:
        r_dir = Path(raw_dir) if raw_dir is not None else DEFAULT_RAW_DIR
        c_dir = Path(cutout_dir) if cutout_dir is not None else DEFAULT_CUTOUT_DIR
        cutout_paths = ensure_cutouts(raw_dir=r_dir, out_dir=c_dir, qa_path=DEFAULT_QA_PATH, force=False)
        valid_types = set(V1_RIBBON_TYPE_TO_FILE.keys())

    fingerprint = _compute_cache_fingerprint(cutout_paths, ov_p, style_key, use_v2)
    manifest_path = cache_p / "manifest.json"

    # 1) 캐시 히트 검사
    if not force and manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("fingerprint") == fingerprint and manifest.get("style") == style_key:
                records = manifest.get("records", {})
                if len(records) == 718:
                    result_map: dict[str, Path] = {}
                    all_ok = True
                    for lpath, rec in records.items():
                        fp = cache_p / rec["cache_rel_path"]
                        if not fp.is_file():
                            all_ok = False
                            break
                        result_map[lpath] = fp
                    if all_ok:
                        return result_map
        except (OSError, ValueError, KeyError):
            pass

    # 2) 원본 718장 로드 + 누끼 로드
    t0 = time.perf_counter()
    raw_sprites = _load_target_sprites(touqi_p, steam_p)
    overrides = _load_overrides(ov_p)

    cutout_images: dict[str, Image.Image] = {}
    cutout_aspects: dict[str, float] = {}
    if use_v2:
        for rid, cp in cutout_paths.items():
            with Image.open(cp) as cim:
                img_rgba = cim.convert("RGBA")
            cutout_images[rid] = img_rgba
            cutout_aspects[rid] = img_rgba.height / max(1, img_rgba.width)
    else:
        for short_key, fname in V1_RIBBON_TYPE_TO_FILE.items():
            with Image.open(cutout_paths[fname]) as cim:
                img_rgba = cim.convert("RGBA")
            cutout_images[short_key] = img_rgba
            cutout_aspects[short_key] = img_rgba.height / max(1, img_rgba.width)

    sprite_infos: list[dict[str, Any]] = []
    for lpath, png_bytes in raw_sprites:
        with Image.open(io.BytesIO(png_bytes)) as raw_im:
            im = raw_im.convert("RGBA")
        arr = np.array(im)
        alpha = arr[:, :, 3]
        fg = alpha > 25
        ys, xs = np.where(fg)
        y0 = int(ys.min()) if len(ys) else 0
        x0 = int(xs.min()) if len(xs) else 0
        x1 = int(xs.max()) if len(xs) else 959
        cx = 0.5 * (x0 + x1)
        small = cv2.resize(alpha, (64, 36), interpolation=cv2.INTER_AREA) > 25
        top_crop = alpha[y0 : min(540, y0 + 180), max(0, x0) : min(960, x1 + 1)]
        head_small = (
            cv2.resize(top_crop, (48, 24), interpolation=cv2.INTER_AREA) > 25
            if top_crop.size > 0
            else np.zeros((24, 48), dtype=bool)
        )
        parent_dir = "/".join(lpath.split("/")[:-1])
        ribbon_id_v2, matched_kw, is_fb = resolve_v2_ribbon_id(lpath)
        # 정확한 캐릭터 키: 긴 키워드 매칭 결과를 사용해 小小朱/小小莫/小小青城 등 절대 비혼합!
        char_key = matched_kw if not is_fb else lpath.split("/")[-1].rsplit(".", 1)[0][:3]
        sprite_infos.append(
            {
                "path": lpath,
                "parent_dir": parent_dir,
                "category": _extract_category(lpath),
                "char_key": char_key,
                "ribbon_id_v2": ribbon_id_v2,
                "matched_kw": matched_kw,
                "is_fallback": is_fb,
                "image": im,
                "alpha": alpha,
                "y0": y0,
                "cx": cx,
                "small": small,
                "head_small": head_small,
            }
        )

    # 3) 포즈 클러스터링 (같은 폴더 + 같은 리본 ID + 같은 캐릭터 키 + 실루엣 IoU)
    clusters: list[dict[str, Any]] = []
    for idx, info in enumerate(sprite_infos):
        best_ci = -1
        best_score = 0.0
        for ci, cl in enumerate(clusters):
            rep = sprite_infos[cl["rep_idx"]]
            if rep["parent_dir"] != info["parent_dir"]:
                continue
            if rep["ribbon_id_v2"] != info["ribbon_id_v2"]:
                continue
            if rep["char_key"] != info["char_key"]:
                continue
            if abs(rep["y0"] - info["y0"]) > 5 or abs(rep["cx"] - info["cx"]) > 10.0:
                continue
            inter = int(np.logical_and(rep["small"], info["small"]).sum())
            union = int(np.logical_or(rep["small"], info["small"]).sum())
            iou = inter / union if union > 0 else 0.0

            h_inter = int(np.logical_and(rep["head_small"], info["head_small"]).sum())
            h_union = int(np.logical_or(rep["head_small"], info["head_small"]).sum())
            h_iou = h_inter / h_union if h_union > 0 else 0.0

            matched = (iou >= 0.92) or (h_iou >= 0.93 and abs(rep["y0"] - info["y0"]) <= 3)
            score = 0.6 * iou + 0.4 * h_iou
            if matched and score > best_score:
                best_score = score
                best_ci = ci
        if best_ci >= 0:
            clusters[best_ci]["members"].append(idx)
        else:
            clusters.append({"rep_idx": idx, "members": [idx]})

    # 4) 클러스터별 공통 알파 기반 대표 배치 계산
    cluster_placements: dict[int, tuple[str, list[RibbonPlacement]]] = {}
    for ci, cl in enumerate(clusters):
        mems = cl["members"]
        rep_idx = mems[0]
        for mi in mems:
            if "正常" in sprite_infos[mi]["path"]:
                rep_idx = mi
                break
        rep = sprite_infos[rep_idx]
        cluster_id = f"C{ci:03d}_{rep['char_key']}"

        if len(mems) >= 3:
            stack = np.stack([(sprite_infos[mi]["alpha"] > 25) for mi in mems], axis=0)
            common_alpha = np.where(stack.mean(axis=0) >= 0.5, 255, 0).astype(np.uint8)
            if not np.any(common_alpha):
                common_alpha = rep["alpha"]
        elif len(mems) == 2:
            common_fg = (sprite_infos[mems[0]]["alpha"] > 25) & (sprite_infos[mems[1]]["alpha"] > 25)
            common_alpha = np.where(common_fg, 255, 0).astype(np.uint8)
            if int(common_fg.sum()) < 500:
                common_alpha = rep["alpha"]
        else:
            common_alpha = rep["alpha"]

        is_qban = rep["category"] == "Graphics/Half/Q版"
        placements = estimate_placements(
            alpha=common_alpha,
            is_qban=is_qban,
            char_key=rep["char_key"],
            ribbon_id_v2=rep["ribbon_id_v2"],
            style_key=style_key,
            use_v2=use_v2,
            cutout_aspects=cutout_aspects,
        )
        cluster_placements[ci] = (cluster_id, placements)

    # 5) 718장 합성 및 캐시 PNG 저장
    cache_p.mkdir(parents=True, exist_ok=True)
    result_map = {}
    manifest_records: dict[str, Any] = {}
    fallback_list: list[str] = []
    ribbon_id_counts: Counter[str] = Counter()

    exact_ov_map = overrides.get("v2_exact" if use_v2 else "exact", {})

    for ci, cl in enumerate(clusters):
        cluster_id, base_placements = cluster_placements[ci]
        rep_path = sprite_infos[cl["rep_idx"]]["path"]
        cluster_ov = _find_override_entry(overrides, rep_path, cluster_id, use_v2)
        # 클러스터 내 어떤 멤버라도 exact 오버라이드가 있고 전 멤버 공통 포즈라면, 멤버별 exact 우선 적용
        effective_cluster_placements = _apply_override(base_placements, cluster_ov, valid_types)

        for mi in cl["members"]:
            info = sprite_infos[mi]
            lpath = info["path"]
            file_ov = exact_ov_map.get(lpath)
            placements = (
                _apply_override(base_placements, file_ov, valid_types)
                if file_ov is not None
                else effective_cluster_placements
            )

            out_img = composite_ribbons_on_sprite(info["image"], placements, cutout_images, use_v2=use_v2)
            rel_path = _safe_cache_rel_path(lpath)
            out_path = cache_p / rel_path
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_img.save(out_path, format="PNG", optimize=True)

            result_map[lpath] = out_path
            active_rid = placements[0].ribbon_type
            ribbon_id_counts[active_rid] += 1
            if info["is_fallback"]:
                fallback_list.append(lpath)

            manifest_records[lpath] = {
                "logical_path": lpath,
                "category": info["category"],
                "parent_dir": info["parent_dir"],
                "char_key": info["char_key"],
                "ribbon_id": active_rid,
                "matched_keyword": info["matched_kw"],
                "is_fallback": info["is_fallback"],
                "cluster_id": cluster_id,
                "y0": info["y0"],
                "cache_rel_path": rel_path,
                "placements": [asdict(p) for p in placements],
            }

    manifest_payload = {
        "algo_version": ALGO_VERSION,
        "version": "v2" if use_v2 else "v1_pastel",
        "style": style_key,
        "fingerprint": fingerprint,
        "total_sprites": len(manifest_records),
        "total_clusters": len(clusters),
        "fallback_count": len(fallback_list),
        "fallback_paths": fallback_list,
        "ribbon_id_counts": dict(sorted(ribbon_id_counts.items())),
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "records": manifest_records,
    }
    manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result_map


def _crop_head_box(
    orig_im: Image.Image, mod_im: Image.Image, placements: list[dict[str, Any]], box_size: int = 240
) -> tuple[Image.Image, Image.Image]:
    w, h = orig_im.size
    if len(placements) >= 2:
        crop_rect = (30, 0, 930, 300)
        return orig_im.crop(crop_rect), mod_im.crop(crop_rect)
    p = placements[0]
    # 顺子正常처럼 인형이 같이 있는 경우 리본 실제 위치(cx, cy) 중심으로 크롭해 본체 머리가 중앙에 오게 함
    cx = float(p["cx"])
    y0 = min(int(p["y0"]), int(round(float(p["cy"]))) - 20)
    cy = max(box_size * 0.48, float(p["cy"]) + box_size * 0.22)
    half = box_size // 2
    x0 = int(round(np.clip(cx - half, 0, w - box_size)))
    y_top = int(round(np.clip(cy - half, 0, h - box_size)))
    rect = (x0, y_top, min(w, x0 + box_size), min(h, y_top + box_size))
    return orig_im.crop(rect), mod_im.crop(rect)


def _select_qa_v2_representatives(manifest: dict[str, Any], count: int = 36) -> list[str]:
    """V2 검수용 대표 36명 (주요 전 캐릭터 + 顺子正常 + 糖豆正常 + 白/黑无常 + 戴米 + 砂砂 + 莫医生 + 小芝 + 毋颂 + A1~A5 조연)."""
    records = manifest["records"]
    all_paths = sorted(records.keys())

    desired = [
        # 주연·핵심 18명
        "Graphics/Other/立绘/1/男主正常.png",
        "Graphics/Other/立绘/1/女主正常.png",
        "Graphics/Other/立绘/1/小朱正常.png",
        "Graphics/Other/立绘/1/子车正常.png",
        "Graphics/Other/立绘/1/青城4正常.png",
        "Graphics/Other/立绘/1/安正常原.png",
        "Graphics/Other/立绘/1/校服桉正常.png",
        "Graphics/Other/立绘/1/莫医生正常.png",
        "Graphics/Other/立绘/1/小莫正常.png",
        "Graphics/Other/立绘/1/佴和正常.png",
        "Graphics/Other/立绘/1/老怀民国正常.png",
        "Graphics/Other/立绘/1/糖豆正常.png",
        "Graphics/Other/立绘/1/刘井正常.png",
        "Graphics/Other/立绘/1/白岭正常.png",
        "Graphics/Other/立绘/1/嘤嘤正常.png",
        "Graphics/Other/立绘/1/九九正常.png",
        "Graphics/Other/立绘/1/顺子正常.png",
        "Graphics/Other/立绘/1/方宿影2正常.png",
        # 중요 고유 리본 캐릭터 (편집장/디선배/사사/베베/무송/소지/대미/백무상/흑무상)
        "Graphics/Other/立绘/1/主编正常.png",
        "Graphics/Other/立绘/1/狄姐正常.png",
        "Graphics/Other/立绘/1/砂砂正常.png",
        "Graphics/Other/立绘/1/贝贝正常.png",
        "Graphics/Other/立绘/1/毋颂正常.png",
        "Graphics/Other/立绘/1/小芝正常.png",
        "Graphics/Other/立绘/1/戴米正常.png",
        "Graphics/Half/鬼王立绘/白无常正常.png",
        "Graphics/Half/鬼王立绘/黑无常正常.png",
        # A1~A5 조연 + 특수 장식·Q版·资料
        "Graphics/Other/立绘/1/金姐正常.png",        # A1 office_a1 (화려 머리장식)
        "Graphics/Other/立绘/1/巫姐正常.png",        # A1 office_a1
        "Graphics/Other/立绘/1/魍魉正常.png",        # A2 jache (경극 머리장식)
        "Graphics/Other/立绘/1/木镜理正常.png",      # A3 fang_suying
        "Graphics/Other/立绘/1/钟梦正常.png",        # A4 an_sister
        "Graphics/Other/立绘/1/冲天辫小女孩正常.png", # A5 doll_lace_a5
        "Graphics/Other/立绘/1/快快兔正常.png",      # A5 doll_lace_a5
        "Graphics/Half/Q版/顺子正常.png",            # Q版 (빨간 꽃 회피)
        "Graphics/Other/资料/立绘/砂砂/1.png",       # 资料/立绘 (여우귀 사이)
    ]

    selected: list[str] = []
    used: set[str] = set()
    for p in desired:
        if p in records and p not in used:
            selected.append(p)
            used.add(p)

    seen_cl = {records[p]["cluster_id"] for p in selected}
    for p in all_paths:
        if len(selected) >= count:
            break
        if p not in used and records[p]["cluster_id"] not in seen_cl:
            selected.append(p)
            used.add(p)
            seen_cl.add(records[p]["cluster_id"])
    return selected[:count]


def generate_qa_contact_sheet_v2(
    touqi_dir: Path = DEFAULT_TOUQI_DIR,
    steam_dir: Path = DEFAULT_STEAM_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    out_path: Path = DEFAULT_CONTACT_SHEET_V2_PATH,
    count: int = 36,
) -> Path:
    """V2 두칠 캐해 26종 대표 36명 머리 확대 전후 비교 QA 컨택트 시트를 생성합니다."""
    manifest = json.loads((cache_dir / "manifest.json").read_text(encoding="utf-8"))
    records = manifest["records"]
    selected = _select_qa_v2_representatives(manifest, count=count)

    pack = _load_pack_module(touqi_dir)
    primary = ko_patch.original_dir(touqi_dir)
    fallback = _resolve_steam_data_dir(steam_dir)
    fm_entries, _, map_entries = pack.load_index_and_map(primary, fallback)
    by_url = {e.url: e for e in fm_entries}
    map_by_path = {me.path: me for me in map_entries}

    cols = 3
    rows = math.ceil(len(selected) / cols)
    thumb = 190
    gap_pair = 6
    cell_w = thumb * 2 + gap_pair + 20
    cell_h = thumb + 54
    pad = 20
    gap = 14
    header_h = 56

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    canvas_h = header_h + rows * cell_h + (rows - 1) * gap + pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), (24, 19, 24))
    draw = ImageDraw.Draw(canvas)

    ko_title, zh_title = _load_font_pair(22)
    ko_label, zh_label = _load_font_pair(13)
    ko_sub, zh_sub = _load_font_pair(12)

    _draw_mixed_text(
        draw,
        (pad, 14),
        f"두칠 V2 캐해 맞춤 리본 26종 QA 컨택트 시트 (대표 {len(selected)}명 · 좌: 원본 / 우: V2 리본)",
        (252, 234, 242),
        ko_title,
        zh_title,
    )

    for idx, lpath in enumerate(selected):
        rec = records[lpath]
        me = map_by_path[lpath]
        orig_bytes = pack.read_entry_bytes(by_url[pack.shareres_url(me.hash_str)], primary, fallback)
        with Image.open(io.BytesIO(orig_bytes)) as raw_o:
            orig_im = raw_o.convert("RGBA")
        with Image.open(cache_dir / rec["cache_rel_path"]) as raw_m:
            mod_im = raw_m.convert("RGBA")

        c_orig, c_mod = _crop_head_box(orig_im, mod_im, rec["placements"], box_size=240)
        bg_col = (44, 36, 46, 255)
        r_i, c_i = divmod(idx, cols)
        x0 = pad + c_i * (cell_w + gap)
        y0 = header_h + r_i * (cell_h + gap)
        draw.rounded_rectangle([x0, y0, x0 + cell_w, y0 + cell_h], radius=10, fill=(34, 27, 36), outline=(78, 60, 76), width=1)

        for side_i, crop_im in enumerate((c_orig, c_mod)):
            scale = min(thumb / crop_im.width, thumb / crop_im.height)
            nw, nh = max(1, int(round(crop_im.width * scale))), max(1, int(round(crop_im.height * scale)))
            rs = crop_im.resize((nw, nh), Image.Resampling.LANCZOS)
            tile = Image.new("RGBA", (thumb, thumb), bg_col)
            tile.alpha_composite(rs, ((thumb - nw) // 2, (thumb - nh) // 2))
            canvas.paste(tile.convert("RGB"), (x0 + 10 + side_i * (thumb + gap_pair), y0 + 8))

        p0 = rec["placements"][0]
        short_name = (
            lpath.replace("Graphics/Other/立绘/", "立绘/")
            .replace("Graphics/Other/资料/立绘/", "资料/")
            .replace("Graphics/Half/", "")
        )
        if len(short_name) > 34:
            short_name = "..." + short_name[-31:]
        meta_str = f"y0={rec['y0']} | {rec['ribbon_id']} | w={p0['width']}px | ({p0['cx']:.0f},{p0['cy']:.0f}) {p0['angle']:+.0f}°"
        _draw_mixed_text(draw, (x0 + 10, y0 + thumb + 12), short_name, (255, 236, 246), ko_label, zh_label)
        badge_col = (166, 232, 206) if p0["mode"] == "crown" else (255, 210, 166)
        _draw_mixed_text(draw, (x0 + 10, y0 + thumb + 31), meta_str, badge_col, ko_sub, zh_sub)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def _img_to_data_uri(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def generate_preview_html(
    touqi_dir: Path = DEFAULT_TOUQI_DIR,
    steam_dir: Path = DEFAULT_STEAM_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    out_path: Path = DEFAULT_PREVIEW_HTML_PATH,
    count: int = 80,
) -> Path:
    """V2 캐시 기준 대표 80종 전후 비교 + 캐릭터/카테고리/26종 리본 ID 실시간 검색·필터 HTML 생성."""
    manifest = json.loads((cache_dir / "manifest.json").read_text(encoding="utf-8"))
    records = manifest["records"]

    selected = _select_qa_v2_representatives(manifest, count=36)
    used = set(selected)
    seen_clusters = {records[p]["cluster_id"] for p in selected}

    # 모든 26종 리본 ID가 최소 1개 이상 포함되고, 각 카테고리도 골고루 포함되도록 추가 선정
    extra_pools = [
        [p for p in sorted(records) if records[p]["category"] == "Graphics/Half/鬼王立绘"],
        [p for p in sorted(records) if records[p]["category"] == "Graphics/Half/Q版"],
        [p for p in sorted(records) if records[p]["category"] == "Graphics/Other/资料/立绘"],
        [p for p in sorted(records) if records[p]["y0"] < 26],
        sorted(records),
    ]
    for pool in extra_pools:
        for p in pool:
            if len(selected) >= count:
                break
            cid = records[p]["cluster_id"]
            if p not in used and cid not in seen_clusters:
                selected.append(p)
                used.add(p)
                seen_clusters.add(cid)

    pack = _load_pack_module(touqi_dir)
    primary = ko_patch.original_dir(touqi_dir)
    fallback = _resolve_steam_data_dir(steam_dir)
    fm_entries, _, map_entries = pack.load_index_and_map(primary, fallback)
    by_url = {e.url: e for e in fm_entries}
    map_by_path = {me.path: me for me in map_entries}

    def _fit(im: Image.Image, target: int = 200) -> Image.Image:
        sc = min(target / im.width, target / im.height)
        return im.resize((max(1, int(round(im.width * sc))), max(1, int(round(im.height * sc)))), Image.Resampling.LANCZOS)

    cards_data = []
    for lpath in selected:
        rec = records[lpath]
        me = map_by_path[lpath]
        orig_bytes = pack.read_entry_bytes(by_url[pack.shareres_url(me.hash_str)], primary, fallback)
        with Image.open(io.BytesIO(orig_bytes)) as raw_o:
            orig_im = raw_o.convert("RGBA")
        with Image.open(cache_dir / rec["cache_rel_path"]) as raw_m:
            mod_im = raw_m.convert("RGBA")

        c_orig, c_mod = _crop_head_box(orig_im, mod_im, rec["placements"], box_size=240)
        p0 = rec["placements"][0]
        rid = rec["ribbon_id"]
        spec_ko = RIBBON_V2_SPECS[rid].label_ko if rid in RIBBON_V2_SPECS else rid
        cards_data.append(
            {
                "path": lpath,
                "name": lpath.split("/")[-1],
                "char": rec["char_key"],
                "cat": rec["category"].replace("Graphics/Other/", "").replace("Graphics/Half/", ""),
                "cluster": rec["cluster_id"],
                "y0": rec["y0"],
                "ribbon": rid,
                "ribbon_ko": spec_ko,
                "mode": p0["mode"],
                "w": p0["width"],
                "cx": p0["cx"],
                "cy": p0["cy"],
                "angle": p0["angle"],
                "orig": _img_to_data_uri(_fit(c_orig)),
                "mod": _img_to_data_uri(_fit(c_mod)),
            }
        )

    total_n = manifest["total_sprites"]
    cluster_n = manifest["total_clusters"]
    fb_n = manifest.get("fallback_count", 0)
    distinct_rids = sorted({c["ribbon"] for c in cards_data})
    rib_options = "\n".join(
        f'      <option value="{rid}">{rid} ({RIBBON_V2_SPECS[rid].label_ko if rid in RIBBON_V2_SPECS else rid})</option>'
        for rid in distinct_rids
    )

    cards_json = json.dumps(cards_data, ensure_ascii=False)
    html_doc = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>頭七 V2 캐해 맞춤 26종 리본 미리보기 ({len(cards_data)}종 / 전체 {total_n}장)</title>
<style>
  :root {{
    --bg: #161218;
    --panel: #221b26;
    --card: #2a2130;
    --border: #483852;
    --text: #f9eef4;
    --muted: #b8a5c2;
    --accent: #e9a3b8;
    --mint: #9fe0c8;
    --gold: #efc98e;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Malgun Gothic", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }}
  header {{ position: sticky; top: 0; z-index: 20; background: rgba(22, 18, 24, 0.94); backdrop-filter: blur(8px); border-bottom: 1px solid var(--border); padding: 14px 20px; }}
  .top-row {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
  h1 {{ margin: 0; font-size: 19px; color: var(--accent); }}
  .stats {{ font-size: 13px; color: var(--muted); }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
  input, select {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 7px 11px; font-size: 13px; }}
  input {{ min-width: 220px; flex: 1; max-width: 360px; }}
  main {{ padding: 18px 20px 40px; display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 14px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 10px; display: flex; flex-direction: column; gap: 8px; }}
  .pair {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }}
  .slot {{ position: relative; background: repeating-conic-gradient(#2d2433 0% 25%, #231b28 0% 50%) 50% / 16px 16px; border-radius: 8px; aspect-ratio: 1 / 1; display: flex; align-items: center; justify-content: center; overflow: hidden; }}
  .slot img {{ max-width: 100%; max-height: 100%; object-fit: contain; }}
  .tag {{ position: absolute; top: 6px; left: 6px; font-size: 11px; padding: 2px 6px; border-radius: 5px; background: rgba(18, 12, 22, 0.78); color: var(--muted); }}
  .meta {{ display: flex; flex-direction: column; gap: 3px; }}
  .title {{ font-size: 13px; font-weight: 700; word-break: break-all; }}
  .sub {{ font-size: 12px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 6px; }}
  .pill {{ display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 11px; border: 1px solid #6c5074; color: var(--gold); }}
  .empty {{ grid-column: 1 / -1; text-align: center; color: var(--muted); padding: 48px; }}
</style>
</head>
<body>
<header>
  <div class="top-row">
    <h1>頭七(두칠) V2 원작 화풍 · 캐해 맞춤 26종 리본 미리보기</h1>
    <div class="stats">전체 {total_n}장 · 포즈 클러스터 {cluster_n}개 · 26종 캐해 매핑 (미분류 {fb_n}건) · 미리보기 {len(cards_data)}종</div>
  </div>
  <div class="controls">
    <input id="q" type="search" placeholder="캐릭터·파일명·리본ID 검색 (예: 顺子, 糖豆, soju, jache, 黑无常)..." />
    <select id="cat">
      <option value="">전체 카테고리</option>
      <option value="立绘">立绘</option>
      <option value="资料/立绘">资料/立绘</option>
      <option value="鬼王立绘">鬼王立绘</option>
      <option value="Q版">Q版</option>
    </select>
    <select id="rib">
      <option value="">전체 V2 리본 26종</option>
{rib_options}
    </select>
    <span id="shown" style="align-self:center;font-size:13px;color:var(--muted);"></span>
  </div>
</header>
<main id="grid"></main>
<script>
const ITEMS = {cards_json};
const grid = document.getElementById('grid');
const qEl = document.getElementById('q');
const catEl = document.getElementById('cat');
const ribEl = document.getElementById('rib');
const shownEl = document.getElementById('shown');

function esc(s) {{
  return String(s).replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));
}}

function render() {{
  const q = qEl.value.trim().toLowerCase();
  const cat = catEl.value;
  const rib = ribEl.value;
  const filtered = ITEMS.filter(it => {{
    if (cat && it.cat !== cat) return false;
    if (rib && it.ribbon !== rib) return false;
    if (q) {{
      const hay = (it.path + ' ' + it.char + ' ' + it.ribbon + ' ' + it.ribbon_ko + ' ' + it.cluster).toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});
  shownEl.textContent = filtered.length + ' / ' + ITEMS.length + '종 표시';
  if (!filtered.length) {{
    grid.innerHTML = '<div class="empty">조건에 맞는 스탠딩이 없습니다.</div>';
    return;
  }}
  grid.innerHTML = filtered.map(it => `
    <article class="card">
      <div class="pair">
        <div class="slot"><span class="tag">원본</span><img src="${{it.orig}}" loading="lazy" alt="원본" /></div>
        <div class="slot"><span class="tag">V2 리본</span><img src="${{it.mod}}" loading="lazy" alt="V2 리본" /></div>
      </div>
      <div class="meta">
        <div class="title" title="${{esc(it.path)}}">${{esc(it.cat)}} / ${{esc(it.name)}}</div>
        <div class="sub">
          <span class="pill">${{esc(it.ribbon)}} · ${{esc(it.ribbon_ko)}}</span>
          <span>y0=${{it.y0}}</span>
          <span>w=${{it.w}}px</span>
          <span>(${{Math.round(it.cx)}}, ${{Math.round(it.cy)}}) ${{it.angle > 0 ? '+' : ''}}${{it.angle}}°</span>
        </div>
      </div>
    </article>
  `).join('');
}}

qEl.addEventListener('input', render);
catEl.addEventListener('change', render);
ribEl.addEventListener('change', render);
render();
</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="頭七 전 캐릭터 718장 V2 리본 자동 합성 및 QA 생성")
    parser.add_argument("--touqi-dir", type=Path, default=DEFAULT_TOUQI_DIR)
    parser.add_argument("--steam-dir", type=Path, default=DEFAULT_STEAM_DIR)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--style", default="auto", help="auto|touqi(V2 26종) 또는 pastel(V1 하위 호환)")
    parser.add_argument("--force", action="store_true", help="캐시 무시하고 718장 전체 재생성")
    parser.add_argument("--qa", action="store_true", help="qa_contact_sheet_v2.png 생성")
    parser.add_argument("--preview", action="store_true", help="preview.html 생성")
    parser.add_argument("--all", action="store_true", help="빌드 + QA 시트 + HTML 미리보기 일괄 생성")
    args = parser.parse_args()

    t0 = time.perf_counter()
    res = build_ribbon_overrides(
        touqi_dir=args.touqi_dir,
        steam_dir=args.steam_dir,
        cache_dir=args.cache_dir,
        style=args.style,
        force=args.force,
    )
    print(f"[BUILD] {len(res)}장 완료 (style={args.style}, {time.perf_counter() - t0:.2f}s)")

    if args.qa or args.all:
        qa_p = generate_qa_contact_sheet_v2(args.touqi_dir, args.steam_dir, args.cache_dir)
        print(f"[QA_V2] {qa_p}")
    if args.preview or args.all:
        pv_p = generate_preview_html(args.touqi_dir, args.steam_dir, args.cache_dir)
        print(f"[PREVIEW] {pv_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
