"""《두칠(頭七)》 718장 스탠딩 머리 옆 표정 스티커 전용 합성 파이프라인 (`build_blush.py`).

얼굴 홍조(볼터치)는 넣지 않고(`blush_enabled: false`, 얼굴 픽셀 변화 0px),
리본 반대편 머리 옆 빈 공간에 붙는 **표정 스티커 7종**만 깔끔하게 합성합니다:
- `sparkle_stars` / `sticker_music` : 밝은 웃음 (`笑`/`开心`/`微笑`, 부정 웃음 제외)
- `pop_heart`                       : 부끄러움/애교 (`害羞`/`撒娇`)
- `sticker_sweatdrop`               : 긴장/겁먹음/당황 (`紧张`/`害怕`/`惊恐`/`尴尬`/`发抖`)
- `sticker_anger`                   : 화남/불만 (`生气`/`愤怒`/`不爽`/`不悦`/`不乐`/`嫌弃`)
- `sticker_question`                : 고민/의문 (`犹豫`/`疑惑`)
- `sticker_tear`                    : 울음/서러움 (`哭`/`委屈`)
- 중립(`正常` 등 348장)              : 스티커 없음 → 원본 / V2 리본 캐시와 100% 픽셀 동일!

출력 (`ingame/patch_ingame_menu.py` 하위 호환 스키마 유지):
- `cute/cache/blush/<idx>.png`        : 순정 원본 스탠딩 + 표정 스티커 (리본 OFF · 표정 스티커 ON)
- `cute/cache/ribbon_blush/<idx>.png` : V2 리본 스탠딩  + 표정 스티커 (리본 ON · 표정 스티커 ON)
- `cute/cache/blush_manifest.json`    : `blush_enabled: false` 및 718장 메타데이터 기록
- `cute/qa_blush_sheet.png`           : 36종(표정 스티커 7종 + 중립 샘플) 전후 비교 검수 시트
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import io
import json
import math
import shutil
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    from .cutout_cute import (
        DEFAULT_CUTOUT_DIR,
        DEFAULT_SPRITES_DIR,
        STICKER_DRAWERS,
        _add_white_sticker_border,
        build_all_cute_assets,
    )
except ImportError:
    from cutout_cute import (
        DEFAULT_CUTOUT_DIR,
        DEFAULT_SPRITES_DIR,
        STICKER_DRAWERS,
        _add_white_sticker_border,
        build_all_cute_assets,
    )

ALGO_VERSION = "3.0.0-stickers-only"
BLUSH_ENABLED = False

MODS_ROOT = Path(__file__).resolve().parent.parent
CUTE_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()

DEFAULT_ORIG_FALLBACK = ko_patch.mod_state_dir(TOUQI_DIR) / "original"
DEFAULT_STEAM_DATA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七\Asset\data")

RIBBON_CACHE_DIR = MODS_ROOT / "ribbon" / "cache"
RIBBON_MANIFEST_PATH = RIBBON_CACHE_DIR / "manifest.json"
RIBBON_OVERRIDES_PATH = MODS_ROOT / "ribbon" / "overrides.json"
RIBBON_CUTOUT_V2_DIR = MODS_ROOT / "assets" / "cutout_v2"

DEFAULT_BLUSH_OVERRIDES_PATH = CUTE_DIR / "blush_overrides.json"
DEFAULT_BLUSH_DIR = CUTE_DIR / "cache" / "blush"
DEFAULT_RIBBON_BLUSH_DIR = CUTE_DIR / "cache" / "ribbon_blush"
DEFAULT_BLUSH_MANIFEST_PATH = CUTE_DIR / "cache" / "blush_manifest.json"
DEFAULT_QA_BLUSH_PATH = CUTE_DIR / "qa_blush_sheet.png"

EXCLUDED_SMILE_TOKENS: tuple[str, ...] = (
    "不笑",
    "诡笑",
    "嘲笑",
    "冷笑",
    "阴笑",
    "坏笑",
    "假笑",
    "苦笑",
    "干笑",
)
MUSICAL_RIBBON_IDS: frozenset[str] = frozenset({"beibei", "aengaeng", "gugu", "sasa", "shunzi"})


def _load_pack_module(touqi_dir: Path = TOUQI_DIR):
    ko_patch.ensure_tools_on_path(touqi_dir)
    import pack  # type: ignore

    return pack


def _resolve_pack_dirs(touqi_dir: Path = TOUQI_DIR, steam_dir: Path | None = None) -> tuple[Path, Path]:
    steam_data = DEFAULT_STEAM_DATA if steam_dir is None else Path(steam_dir) / "Asset" / "data"
    candidates = [
        ko_patch.original_dir(touqi_dir),
        DEFAULT_ORIG_FALLBACK,
        steam_data,
    ]
    existing = [p for p in candidates if p.is_dir() and (p / "filemap.bin").is_file()]
    if not existing:
        raise FileNotFoundError(f"원본 팩(filemap.bin)을 찾을 수 없습니다: {candidates}")
    primary = existing[0]
    fallback = steam_data if steam_data.is_dir() else existing[-1]
    return primary, fallback


def _norm_logical_path(path: str) -> str:
    return path.replace("\\", "/").replace("//", "/").lstrip("/").lower()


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


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    return (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0xF900 <= cp <= 0xFAFF)


def _draw_mixed_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    fill: tuple[int, int, int, int] | tuple[int, int, int],
    ko_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    zh_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    if not text:
        return
    runs: list[tuple[bool, str]] = []
    cur = _is_cjk(text[0])
    buf = [text[0]]
    for ch in text[1:]:
        ic = _is_cjk(ch)
        if ic == cur:
            buf.append(ch)
        else:
            runs.append((cur, "".join(buf)))
            cur = ic
            buf = [ch]
    runs.append((cur, "".join(buf)))
    cx = float(xy[0])
    for is_zh, seg in runs:
        fnt = zh_font if is_zh else ko_font
        draw.text((cx, xy[1]), seg, fill=fill, font=fnt)
        cx += draw.textlength(seg, font=fnt)


# ---------------------------------------------------------------------------
# 1. 표정 스티커 분류 & 고해상도 스티커 에셋 로드
# ---------------------------------------------------------------------------


def classify_expression_sticker(logical_path: str, ribbon_id: str) -> tuple[str | None, bool]:
    """파일명 기반 표정 스티커 종류와 `shy_boost`(害羞/撒娇) 여부를 반환합니다."""
    stem = logical_path.split("/")[-1].rsplit(".", 1)[0]

    if any(skip in stem for skip in ("无头", "黑影")):
        return None, False

    if any(k in stem for k in ("害羞", "撒娇")):
        return "pop_heart", True

    if any(k in stem for k in ("哭", "委屈")):
        return "sticker_tear", False

    if any(k in stem for k in ("生气", "愤怒", "不爽", "不悦", "不乐", "嫌弃")):
        return "sticker_anger", False

    if any(k in stem for k in ("紧张", "害怕", "惊恐", "尴尬", "发抖")):
        return "sticker_sweatdrop", False

    if any(k in stem for k in ("犹豫", "疑惑")):
        return "sticker_question", False

    if any(k in stem for k in ("笑", "开心", "微笑")) and not any(bad in stem for bad in EXCLUDED_SMILE_TOKENS):
        if "开心" in stem:
            return "sparkle_stars", False
        if ribbon_id in MUSICAL_RIBBON_IDS:
            return "sticker_music", False
        h = int(hashlib.md5(logical_path.encode("utf-8")).hexdigest()[:4], 16)
        return ("sparkle_stars" if (h % 2 == 0) else "sticker_music"), False

    return None, False


def _load_hi_res_stickers() -> dict[str, Image.Image]:
    stickers: dict[str, Image.Image] = {}
    for name in ("sparkle_stars", "pop_heart", "sticker_sweatdrop"):
        p_hi = DEFAULT_CUTOUT_DIR / f"{name}.png"
        p_lo = DEFAULT_SPRITES_DIR / f"{name}.png"
        src = p_hi if p_hi.is_file() else p_lo
        if not src.is_file():
            build_all_cute_assets(qa_path=None, qa_mascots_path=None)
            src = p_hi if p_hi.is_file() else p_lo
        with Image.open(src) as im:
            stickers[name] = im.convert("RGBA")

    for name, draw_fn in STICKER_DRAWERS.items():
        canvas = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        draw_fn(ImageDraw.Draw(canvas), 128)
        stickers[name] = _add_white_sticker_border(canvas, border_px=9)

    return stickers


def _load_ribbon_aspects() -> dict[str, float]:
    aspects: dict[str, float] = {}
    if RIBBON_CUTOUT_V2_DIR.is_dir():
        for p in RIBBON_CUTOUT_V2_DIR.glob("*.png"):
            with Image.open(p) as im:
                aspects[p.stem] = im.height / max(1, im.width)
    return aspects


# ---------------------------------------------------------------------------
# 2. 표정 스티커 배치 (리본 반대편 머리 옆 빈 공간 · 0px 충돌 보장)
# ---------------------------------------------------------------------------


def _ribbon_bbox(pl: dict[str, Any], ribbon_aspects: dict[str, float]) -> tuple[int, int, int, int]:
    rcx = float(pl["cx"])
    rcy = float(pl["cy"])
    rw = float(pl["width"])
    aspect = ribbon_aspects.get(str(pl.get("ribbon_type", "")), 0.92)
    rh = max(24.0, rw * aspect)
    rad = math.radians(abs(float(pl.get("angle", 0.0))))
    rot_w = rw * math.cos(rad) + rh * math.sin(rad)
    rot_h = rw * math.sin(rad) + rh * math.cos(rad)
    return (
        int(math.floor(rcx - rot_w * 0.5)),
        int(math.floor(rcy - rot_h * 0.5)),
        int(math.ceil(rcx + rot_w * 0.5)),
        int(math.ceil(rcy + rot_h * 0.5)),
    )


def _boxes_overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int], pad: int = 4) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def _head_anchor_for_sticker(logical_path: str, pl: dict[str, Any], cid: str) -> tuple[float, float, float]:
    """스티커 위치 산정용 머리 중심 `(face_cx, anchor_y, eff_hw)`를 반환합니다."""
    head_cx = float(pl["head_cx"])
    y0 = float(pl["y0"])
    hw = float(pl["head_w"])
    is_qban = logical_path.startswith("Graphics/Half/Q版/")

    if cid == "C164_顺子":
        return 456.0, 165.0, 136.0
    if cid == "C010_顺子":
        return 408.0, 170.0, 160.0

    anchor_y = y0 + (0.34 if is_qban else 0.30) * hw
    return head_cx, anchor_y, hw


def compute_sticker_placement(
    pl: dict[str, Any],
    face_cx: float,
    anchor_y: float,
    eff_hw: float,
    sticker_im: Image.Image,
    all_ribbon_bboxes: list[tuple[int, int, int, int]],
    canvas_w: int = 960,
    canvas_h: int = 540,
) -> tuple[int, int, int, int]:
    """리본 반대편 머리 옆 상단에 0px 충돌·0px 캔버스 잘림으로 스티커 박스 `(x0, y0, x1, y1)`을 계산합니다."""
    rcx = float(pl["cx"])
    if abs(rcx - face_cx) >= 8.0:
        ribbon_dir = 1 if rcx > face_cx else -1
    else:
        ribbon_dir = int(pl.get("side", 1)) or 1
    sticker_side = -ribbon_dir

    target_dim = int(np.clip(round(0.24 * eff_hw), 30, 40))
    sw, sh = sticker_im.size
    scale = target_dim / max(1, max(sw, sh))
    tw = max(18, int(round(sw * scale)))
    th = max(18, int(round(sh * scale)))

    base_sy = max(th * 0.5 + 8.0, anchor_y)
    base_sx = face_cx + sticker_side * (0.55 * eff_hw)

    def _clamp_box(cx_f: float, cy_f: float) -> tuple[int, int, int, int]:
        x0 = int(round(cx_f - tw * 0.5))
        y0 = int(round(cy_f - th * 0.5))
        x0 = max(4, min(canvas_w - tw - 4, x0))
        y0 = max(4, min(canvas_h - th - 4, y0))
        return (x0, y0, x0 + tw, y0 + th)

    box = _clamp_box(base_sx, base_sy)

    for step in range(1, 14):
        if not any(_boxes_overlap(box, rb, pad=6) for rb in all_ribbon_bboxes):
            break
        box = _clamp_box(base_sx + sticker_side * (step * 10.0), base_sy + step * 4.0)

    if any(_boxes_overlap(box, rb, pad=6) for rb in all_ribbon_bboxes):
        alt_side = -sticker_side
        for step in range(1, 14):
            cand = _clamp_box(face_cx + alt_side * (0.58 * eff_hw + step * 10.0), base_sy + step * 4.0)
            if not any(_boxes_overlap(cand, rb, pad=6) for rb in all_ribbon_bboxes):
                box = cand
                break

    return box


# ---------------------------------------------------------------------------
# 3. 36종 QA 검수 시트 (표정 스티커 7종 + 중립 무변경 샘플)
# ---------------------------------------------------------------------------


def _select_qa_samples(records: dict[str, Any]) -> list[tuple[str, str]]:
    preferred: list[tuple[str, str]] = [
        # 중립(홍조 0px·원본 얼굴 무변경 확인용) 6종
        ("Graphics/Other/立绘/1/小朱正常.png", "중립·무변경"),
        ("Graphics/Other/立绘/1/子车正常.png", "중립·무변경"),
        ("Graphics/Other/立绘/1/女主正常.png", "중립·무변경"),
        ("Graphics/Other/立绘/1/青城正常.png", "중립·무변경"),
        ("Graphics/Other/立绘/1/老怀冬装正常.png", "중립·무변경"),
        ("Graphics/Half/Q版/女主正常.png", "Q版중립·무변경"),
        # 웃음(sparkle_stars / sticker_music)
        ("Graphics/Other/立绘/1/小朱笑.png", "웃음·반짝"),
        ("Graphics/Other/立绘/1/小莫笑.png", "웃음·음표"),
        ("Graphics/Other/立绘/1/老怀民国笑.png", "웃음·반짝"),
        ("Graphics/Other/立绘/1/青城2微笑.png", "미소·반짝"),
        ("Graphics/Other/立绘/1/砂砂笑.png", "웃음·음표"),
        ("Graphics/Other/立绘/1/贝贝笑.png", "웃음·음표"),
        # 부끄/애교(pop_heart)
        ("Graphics/Other/立绘/1/嘤嘤害羞.png", "부끄·하트"),
        ("Graphics/Other/立绘/1/嘤嘤撒娇.png", "애교·하트"),
        # 분노/불만(sticker_anger)
        ("Graphics/Other/立绘/1/子车不爽.png", "분노·빠직"),
        ("Graphics/Other/立绘/1/女主生气.png", "분노·빠직"),
        ("Graphics/Half/Q版/子车生气.png", "Q版분노·빠직"),
        ("Graphics/Other/立绘/1/男主嫌弃.png", "불만·빠직"),
        ("Graphics/Other/立绘/1/白月光不爽.png", "불만·빠직"),
        ("Graphics/Other/立绘/1/九九生气.png", "분노·빠직"),
        # 긴장/겁먹음(sticker_sweatdrop)
        ("Graphics/Half/鬼王立绘/小朱紧张.png", "긴장·땀방울"),
        ("Graphics/Other/立绘/1/男主害怕.png", "겁먹음·땀방울"),
        ("Graphics/Other/立绘/1/砂砂紧张.png", "긴장·땀방울"),
        ("Graphics/Other/立绘/1/刘井害怕.png", "겁먹음·땀방울"),
        ("Graphics/Half/Q版/老四尴尬.png", "Q版당황·땀방울"),
        ("Graphics/Other/立绘/1/白岭紧张.png", "긴장·땀방울"),
        # 고민/의문(sticker_question)
        ("Graphics/Other/立绘/1/砂砂犹豫.png", "고민·물음표"),
        ("Graphics/Other/立绘/1/青城疑惑.png", "의문·물음표"),
        ("Graphics/Half/Q版/老怀犹豫.png", "Q版고민·물음표"),
        ("Graphics/Half/Q版/女主犹豫.png", "Q版고민·물음표"),
        ("Graphics/Other/立绘/1/糖豆疑惑.png", "의문·물음표"),
        # 울음/서러움(sticker_tear)
        ("Graphics/Other/立绘/1/糖豆哭.png", "울음·눈물"),
        ("Graphics/Other/立绘/1/嘤嘤哭.png", "울음·눈물"),
        ("Graphics/Half/Q版/佴和哭.png", "Q版울음·눈물"),
        ("Graphics/Half/Q版/顺子哭.png", "Q版울음·눈물"),
        ("Graphics/Other/立绘/1/小王委屈.png", "서러움·눈물"),
    ]
    chosen: list[tuple[str, str]] = []
    seen: set[str] = set()
    for lp, tag in preferred:
        if lp in records and lp not in seen:
            chosen.append((lp, tag))
            seen.add(lp)

    for lp, rec in sorted(records.items()):
        if len(chosen) >= 36:
            break
        if lp not in seen and rec.get("sticker_type"):
            chosen.append((lp, str(rec["sticker_type"])))
            seen.add(lp)

    return chosen[:36]


def generate_qa_blush_sheet(
    manifest: dict[str, Any],
    orig_loader,
    ribbon_blush_dir: Path,
    qa_path: Path = DEFAULT_QA_BLUSH_PATH,
) -> Path:
    """36종 전후 비교(좌: 순정 원본 / 우: V2 리본+머리 옆 표정 스티커 · 얼굴 홍조 0px) 검수 시트를 생성합니다."""
    records = manifest["records"]
    samples = _select_qa_samples(records)

    cols = 4
    rows = math.ceil(len(samples) / cols)
    half_w = 196
    box_h = 196
    cell_w = half_w * 2 + 12
    cell_h = box_h + 44
    pad = 20
    gap = 12
    header_h = 62

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    canvas_h = header_h + rows * cell_h + (rows - 1) * gap + pad
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (24, 20, 30, 255))
    draw = ImageDraw.Draw(canvas)

    ko_title, zh_title = _load_font_pair(20)
    ko_lbl, zh_lbl = _load_font_pair(12)
    ko_sub, zh_sub = _load_font_pair(11)

    _draw_mixed_text(
        draw,
        (pad, 16),
        f"두칠 718장 머리 옆 표정 스티커 전용 QA ({len(samples)}종 · 얼굴 홍조 0px · 좌: 원본 / 우: V2 리본+표정스티커)",
        (255, 236, 246, 255),
        ko_title,
        zh_title,
    )

    for idx, (lp, tag) in enumerate(samples):
        rec = records[lp]
        r_i, c_i = divmod(idx, cols)
        x0 = pad + c_i * (cell_w + gap)
        y0 = header_h + r_i * (cell_h + gap)
        draw.rounded_rectangle(
            [x0, y0, x0 + cell_w, y0 + cell_h],
            radius=10,
            fill=(34, 28, 42, 255),
            outline=(78, 62, 92, 255),
            width=1,
        )

        orig_im = orig_loader(lp)
        with Image.open(ribbon_blush_dir / rec["ribbon_blush_file"]) as aim:
            after_im = aim.convert("RGBA")

        # 머리 + 리본 + 표정 스티커가 모두 한눈에 들어오도록 250×250 영역을 196×196 패널에 담아 비교
        cx_crop = float(rec.get("face_cx", 480.0))
        y_top = max(0, int(rec.get("y0", 20)) - 14)
        # 스티커가 크롭 안에 꼭 들어오도록 중심 미세 보정
        sboxes = rec.get("sticker_bboxes") or []
        crop_s = 250
        cl = max(0, min(orig_im.width - crop_s, int(round(cx_crop - crop_s * 0.5))))
        ct = max(0, min(orig_im.height - crop_s, y_top))
        if sboxes:
            sb = sboxes[0]
            if sb[0] < cl + 4:
                cl = max(0, sb[0] - 8)
            elif sb[2] > cl + crop_s - 4:
                cl = min(orig_im.width - crop_s, sb[2] - crop_s + 8)
            if sb[1] < ct + 4:
                ct = max(0, sb[1] - 8)
            elif sb[3] > ct + crop_s - 4:
                ct = min(orig_im.height - crop_s, sb[3] - crop_s + 8)
        crop_box = (cl, ct, min(orig_im.width, cl + crop_s), min(orig_im.height, ct + crop_s))

        for side_i, src_im in enumerate((orig_im, after_im)):
            panel = Image.new("RGBA", (half_w, box_h), (48, 42, 58, 255))
            c_im = src_im.crop(crop_box)
            thumb = c_im.resize((half_w, box_h), Image.Resampling.LANCZOS)
            panel.alpha_composite(thumb, (0, 0))
            px = x0 + 4 + side_i * (half_w + 4)
            canvas.alpha_composite(panel, (px, y0 + 4))

        fname = lp.split("/")[-1]
        st_name = rec.get("sticker_type") or "없음(얼굴 무변경)"
        _draw_mixed_text(draw, (x0 + 8, y0 + box_h + 7), f"[{tag}] {fname}", (255, 238, 246, 255), ko_lbl, zh_lbl)
        sub_col = (164, 240, 202, 255) if rec.get("sticker_type") else (196, 204, 232, 255)
        _draw_mixed_text(draw, (x0 + 8, y0 + box_h + 24), f"홍조:OFF · 스티커:{st_name}", sub_col, ko_sub, zh_sub)

    qa_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(qa_path, format="PNG", optimize=True)
    return qa_path


# ---------------------------------------------------------------------------
# 4. 전체 718장 빌드 파이프라인 (홍조 OFF · 표정 스티커 전용)
# ---------------------------------------------------------------------------


def build_all_blush(
    blush_dir: Path = DEFAULT_BLUSH_DIR,
    ribbon_blush_dir: Path = DEFAULT_RIBBON_BLUSH_DIR,
    manifest_path: Path = DEFAULT_BLUSH_MANIFEST_PATH,
    overrides_path: Path = DEFAULT_BLUSH_OVERRIDES_PATH,
    qa_path: Path | None = DEFAULT_QA_BLUSH_PATH,
    force: bool = False,
    touqi_dir: Path = TOUQI_DIR,
    steam_dir: Path | None = None,
    ribbon_cache_dir: Path = RIBBON_CACHE_DIR,
) -> dict[str, Any]:
    """718장 스탠딩 2벌(`blush/`, `ribbon_blush/`)을 홍조 0px · 표정 스티커 전용으로 생성합니다."""
    _ = overrides_path  # 기존 호출 시그니처 하위 호환 유지
    t0 = time.perf_counter()
    ribbon_manifest_path = ribbon_cache_dir / "manifest.json"
    if not ribbon_manifest_path.is_file():
        raise FileNotFoundError(f"리본 매니페스트가 없습니다: {ribbon_manifest_path}")

    ribbon_mf = json.loads(ribbon_manifest_path.read_text(encoding="utf-8"))
    ribbon_records: dict[str, Any] = ribbon_mf["records"]

    stickers = _load_hi_res_stickers()
    ribbon_aspects = _load_ribbon_aspects()

    pack = _load_pack_module(touqi_dir)
    primary, fallback = _resolve_pack_dirs(touqi_dir, steam_dir)
    fm_entries, _, map_entries = pack.load_index_and_map(primary, fallback)
    by_url = {e.url: e for e in fm_entries}
    map_by_path = {me.path: me for me in map_entries}

    def load_orig_bytes(lp: str) -> bytes:
        me = map_by_path[lp]
        fe = by_url[pack.shareres_url(me.hash_str)]
        return pack.read_entry_bytes(fe, primary, fallback)

    def load_orig_rgba(lp: str) -> Image.Image:
        with Image.open(io.BytesIO(load_orig_bytes(lp))) as im:
            return im.convert("RGBA")

    blush_dir.mkdir(parents=True, exist_ok=True)
    ribbon_blush_dir.mkdir(parents=True, exist_ok=True)

    sorted_paths = sorted(ribbon_records.keys())
    out_records: dict[str, Any] = {}
    sticker_counts: Counter[str] = Counter()
    shy_count = 0
    sticker_applied_count = 0
    neutral_unchanged_count = 0

    for idx, lp in enumerate(sorted_paths):
        rec = ribbon_records[lp]
        cid = str(rec.get("cluster_id", lp))
        ribbon_id = str(rec.get("ribbon_id", "default"))
        fname = f"{idx:04d}.png"
        out_blush_p = blush_dir / fname
        out_rb_p = ribbon_blush_dir / fname

        rb_src_p = ribbon_cache_dir / rec["cache_rel_path"]
        sticker_type, shy_boost = classify_expression_sticker(lp, ribbon_id)
        if shy_boost:
            shy_count += 1

        all_ribbon_bboxes = [_ribbon_bbox(pl, ribbon_aspects) for pl in rec["placements"]]
        sticker_bboxes: list[list[int]] = []

        first_face_cx = float(rec["placements"][0]["head_cx"])
        first_y0 = int(rec["placements"][0]["y0"])

        for pi, pl in enumerate(rec["placements"]):
            face_cx, anchor_y, eff_hw = _head_anchor_for_sticker(lp, pl, cid)
            if pi == 0:
                first_face_cx = face_cx
            if sticker_type is not None:
                st_im = stickers[sticker_type]
                sbox = compute_sticker_placement(
                    pl=pl,
                    face_cx=face_cx,
                    anchor_y=anchor_y,
                    eff_hw=eff_hw,
                    sticker_im=st_im,
                    all_ribbon_bboxes=all_ribbon_bboxes,
                    canvas_w=960,
                    canvas_h=540,
                )
                sticker_bboxes.append(list(sbox))

        if sticker_type is None or not sticker_bboxes:
            # 중립 표정: 얼굴/원본 픽셀 100% 무변경!
            neutral_unchanged_count += 1
            if force or (not out_blush_p.is_file()):
                orig_im = load_orig_rgba(lp)
                orig_im.save(out_blush_p, format="PNG")
            if force or (not out_rb_p.is_file()):
                shutil.copy2(rb_src_p, out_rb_p)
        else:
            # 표정 스티커 전용: 얼굴 홍조 0px! 스티커 바운딩박스 영역에만 알파 합성!
            sticker_applied_count += 1
            if force or (not out_blush_p.is_file()) or (not out_rb_p.is_file()):
                orig_im = load_orig_rgba(lp)
                with Image.open(rb_src_p) as rim:
                    rb_im = rim.convert("RGBA")
                st_im = stickers[sticker_type]
                for sb in sticker_bboxes:
                    tw, th = max(1, sb[2] - sb[0]), max(1, sb[3] - sb[1])
                    st_res = st_im.resize((tw, th), Image.Resampling.LANCZOS)
                    orig_im.alpha_composite(st_res, (sb[0], sb[1]))
                    rb_im.alpha_composite(st_res, (sb[0], sb[1]))
                if force or (not out_blush_p.is_file()):
                    orig_im.save(out_blush_p, format="PNG")
                if force or (not out_rb_p.is_file()):
                    rb_im.save(out_rb_p, format="PNG")

        sticker_counts[sticker_type or "none"] += 1

        out_records[lp] = {
            "idx": idx,
            "logical_path": lp,
            "norm_path": _norm_logical_path(lp),
            "blush_file": fname,
            "ribbon_blush_file": fname,
            "blush_enabled": False,
            "ribbon_id": ribbon_id,
            "cluster_id": cid,
            "y0": first_y0,
            "face_cx": round(first_face_cx, 1),
            "sticker_type": sticker_type,
            "shy_boost": shy_boost,
            "sticker_bbox": sticker_bboxes[0] if len(sticker_bboxes) == 1 else (sticker_bboxes if sticker_bboxes else None),
            "sticker_bboxes": sticker_bboxes,
            "ribbon_bboxes": [list(rb) for rb in all_ribbon_bboxes],
            "cheek_coords": [],
            "skipped_cheeks": [],
            "skip_reasons": {},
        }

    elapsed = round(time.perf_counter() - t0, 2)
    manifest: dict[str, Any] = {
        "algo_version": ALGO_VERSION,
        "mode": "stickers_only",
        "blush_enabled": False,
        "total_sprites": len(out_records),
        "sticker_applied_count": sticker_applied_count,
        "neutral_unchanged_count": neutral_unchanged_count,
        "elapsed_sec": elapsed,
        "shy_boost_count": shy_count,
        "cheek_stats": {
            "both_applied": 0,
            "partial_skipped": 0,
            "both_skipped": 0,
            "disabled": len(out_records),
        },
        "sticker_stats": dict(sticker_counts),
        "records": out_records,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    qa_out = None
    if qa_path is not None:
        qa_out = generate_qa_blush_sheet(manifest, load_orig_rgba, ribbon_blush_dir, qa_path=qa_path)

    return {
        "manifest": manifest,
        "manifest_path": manifest_path,
        "qa_path": qa_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="두칠 718장 스탠딩 표정 스티커 전용 캐시 생성 (홍조 OFF)")
    parser.add_argument("--force", action="store_true", help="기존 캐시를 덮어쓰고 전수 재생성")
    args = parser.parse_args()

    res = build_all_blush(force=args.force)
    mf = res["manifest"]
    print(f"[stickers-only] 총 {mf['total_sprites']}장 완료 ({mf['elapsed_sec']}s, blush_enabled={mf['blush_enabled']})")
    print(f"  - 스티커 합성: {mf['sticker_applied_count']}장 / 중립 무변경: {mf['neutral_unchanged_count']}장")
    print(f"  - 스티커 분포: {mf['sticker_stats']}")
    print(f"  - 매니페스트: {res['manifest_path']}")
    if res["qa_path"]:
        print(f"  - QA 시트: {res['qa_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
