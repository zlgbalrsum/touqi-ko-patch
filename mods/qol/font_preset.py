"""《두칠(頭七)》 비트맵 폰트 프리셋 빌더 및 캐시 관리자.

지원 프리셋:
  - `"pixel"`: 기존 한패(`touqi/fonts/built-size24/`) 도트 픽셀 폰트 그대로 사용
  - `"gothic"`: 시스템 고딕(맑은 고딕 `malgun.ttf` 또는 `NotoSansKR`) 기반 로컬 빌드
  - `"serif"`: 시스템 명조(함초롬바탕 `HANBatang.ttf` 또는 `NotoSerifKR`) 기반 공주풍 명조체 빌드
  - `"phone"`: 원격 플레이로 작은 화면에서 볼 때 쓰는 굵고 큰 고딕(미리 구워 둔 Noto Sans KR · 칸을 가득 채움)

미리 구운 글꼴(`mods/assets/fonts/`)은 `tools/bake_fonts.py`가 만들어요. `"phone"`은 언제나 그것을 쓰고,
`"gothic"` · `"serif"`는 PC에 맞는 글꼴이 하나도 없을 때만 써요.

핵심 해결 사항:
  - 비고정폭 한글 폰트를 `$26`/`$18` 비트맵 아틀라스로 구울 때,
    ASCII(`<= 0x7F`)와 `apply_translations.py`의 반각 특수문자(`·×‘’“”′‵`)의
    advance width를 반드시 `cw // 2` 반각(`$26`: 13px, `$18`: 9px)으로 고정해
    게임 내 줄바꿈 폭 계산과 100% 일치시킵니다.
  - 넓은 반각 ASCII 글자(`W`, `M`, `%`, `@` 등)는 가로 폭만 부드럽게 반각 셀 안으로
    맞춰 인접 글자 겹침을 방지합니다.
  - 기본 TTF에 없는 카오모지/기호는 한패 픽셀 TTF → 원작 아틀라스 순으로 폴백해
    번역문/KS X 1001 누락 글리프 0자를 보장합니다.
  - 결과는 `mods/cache/fonts/<preset>/`에 캐시합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import io
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ko_patch  # noqa: E402

FONT_PRESETS: tuple[str, ...] = ("pixel", "gothic", "serif", "phone")

# 프리셋별 글자 크기(px) — ($18 칸, $26 칸). 칸 크기와 줄바꿈 폭은 그대로 두고 칸 안의 글자만 키워요.
RENDER_PX: dict[str, tuple[int, int]] = {"gothic": (15, 22), "serif": (15, 22), "phone": (17, 25)}
BUILDER_VERSION = 1

# 프리셋 → 미리 구운 글꼴 (글꼴 폴더, 굵기 · 크기, 함께 쓰는 셋째 장의 쪽)
BAKED_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
BAKED: dict[str, tuple[str, str, str]] = {
    "phone": ("notosans", "bold-large", "sans"),
    "gothic": ("notosans", "regular", "sans"),
    "serif": ("notoserif", "regular", "serif"),
}

FONT_BASE_NAME = "Fusion Pixel monospaced"
BITMAP_FONT_FILES: tuple[str, ...] = (
    "Fusion Pixel monospaced$18.xfi",
    "Fusion Pixel monospaced$18$1.png",
    "Fusion Pixel monospaced$26.xfi",
    "Fusion Pixel monospaced$26$1.png",
    "Fusion Pixel monospaced$26$2.png",
    "Fusion Pixel monospaced$26$3.png",
)

# apply_translations.py의 _OP100_HALF_EXTRA와 동일 (13px 반각으로 취급되는 비ASCII 문자)
HALF_WIDTH_EXTRA_CHARS: frozenset[str] = frozenset("·×‘’“”′‵")

# 빈 칸(화이트스페이스/제어용 보이지 않는 문자)은 알파 0이 정상
BLANK_ALLOWED_CPS: frozenset[int] = frozenset({0x0020, 0x00A0, 0x3000, 0xFE0E, 0xFE0F})

_GOTHIC_FONT_CANDIDATES: tuple[str, ...] = (
    "malgun.ttf",
    "NotoSansKR-Regular.ttf",
    "NotoSansKR-Medium.ttf",
    "NotoSansKR-VF.ttf",
    "Hancom Gothic Regular.ttf",
    "HANDotum.ttf",
    "NanumGothic.ttf",
)

_PHONE_FONT_CANDIDATES: tuple[str, ...] = (
    "malgunbd.ttf",
    "NotoSansKR-Bold.ttf",
    "NanumGothicBold.ttf",
) + _GOTHIC_FONT_CANDIDATES

_SERIF_FONT_CANDIDATES: tuple[str, ...] = (
    "HANBatang.ttf",
    "NotoSerifKR-Regular.ttf",
    "NotoSerifKR-Medium.ttf",
    "NotoSerifKR-VF.ttf",
    "NanumMyeongjo.ttf",
    "batang.ttc",
)


_ensure_touqi_tools = ko_patch.ensure_tools_on_path


def _font_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    win_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    dirs.append(win_dir / "Fonts")
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(Path(local_app) / "Microsoft" / "Windows" / "Fonts")
    return [d for d in dirs if d.is_dir()]


def detect_system_font(preset: str, custom_ttf: Path | None = None) -> Path:
    """프리셋(`gothic` | `serif` | `phone`)에 적합한 로컬 시스템 폰트 경로를 자동 탐지합니다."""
    if custom_ttf is not None:
        if not custom_ttf.is_file():
            raise FileNotFoundError(f"지정한 폰트 파일이 없습니다: {custom_ttf}")
        return custom_ttf

    if preset == "gothic":
        candidates = _GOTHIC_FONT_CANDIDATES
    elif preset == "serif":
        candidates = _SERIF_FONT_CANDIDATES
    elif preset == "phone":
        candidates = _PHONE_FONT_CANDIDATES
    else:
        raise ValueError(f"시스템 폰트 탐지 대상이 아닌 프리셋입니다: {preset!r}")

    search_dirs = _font_search_dirs()
    for name in candidates:
        for base in search_dirs:
            cand = base / name
            if cand.is_file():
                return cand
    raise FileNotFoundError(
        f"'{preset}' 프리셋용 시스템 폰트를 찾지 못했습니다(탐색 후보: {', '.join(candidates)})."
    )


def _load_original_atlas_from_data_dir(data_dir: Path, size_tag: int, bf: Any) -> Any:
    """`filemap.bin` + `dataXX.bin` 폴더(touqi/backups/original 또는 Asset/data)에서 원본 아틀라스 로드."""
    fm_path = data_dir / "filemap.bin"
    if not fm_path.is_file():
        raise FileNotFoundError(f"filemap.bin을 찾을 수 없습니다: {fm_path}")
    entries = bf.parse_filemap(str(fm_path))
    by_hash = {
        e.url.rsplit("/", 1)[-1]: e
        for e in entries
        if e.url.startswith(bf.SHARERES_PREFIX)
    }
    map_entries = [e for e in entries if e.url.endswith("/Map.bin")]
    if not map_entries:
        raise FileNotFoundError("filemap.bin에서 최상위 /Map.bin을 찾지 못했습니다.")
    vmap = bf.parse_map_bin(bf.read_pack_slice(str(data_dir), map_entries[0]))

    xfi_vpath = f"Font/{FONT_BASE_NAME}${size_tag}.xfi"
    if xfi_vpath not in vmap:
        raise FileNotFoundError(f"Map.bin에서 {xfi_vpath}를 찾지 못했습니다.")
    xfi_raw = bf.read_pack_slice(str(data_dir), by_hash[vmap[xfi_vpath][1]])
    cols, rows, cell_w, cell_h, records = bf.parse_xfi_bytes(xfi_raw)

    per_page = cols * rows
    page_count = max(1, math.ceil(len(records) / per_page))
    pages: list[np.ndarray] = []
    for p in range(1, page_count + 1):
        png_vpath = f"Font/{FONT_BASE_NAME}${size_tag}${p}.png"
        if png_vpath not in vmap:
            raise FileNotFoundError(f"Map.bin에서 {png_vpath}를 찾지 못했습니다.")
        png_raw = bf.read_pack_slice(str(data_dir), by_hash[vmap[png_vpath][1]])
        with Image.open(io.BytesIO(png_raw)) as im:
            pages.append(np.array(im.convert("RGBA"), dtype=np.uint8))
    return bf.XfiAtlas(cols, rows, cell_w, cell_h, records, pages)


def _open_ttfont(ttf_path: Path) -> TTFont:
    if ttf_path.suffix.lower() == ".ttc":
        return TTFont(str(ttf_path), fontNumber=0)
    return TTFont(str(ttf_path))


def _load_pil_font(ttf_path: Path, px: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(ttf_path), px, index=0)
    # Variable Font(VF)인 경우 굵기를 Regular(400)로 명시 설정해 가독성 유지
    try:
        axes = font.get_variation_axes()
        if axes:
            vals = []
            for ax in axes:
                name = str(ax.get("name") or "").lower()
                if "weight" in name or ax.get("tag") == b"wght":
                    vals.append(max(ax["minimum"], min(ax["maximum"], 450)))
                else:
                    vals.append(ax["default"])
            font.set_variation_by_axes(vals)
    except Exception:
        pass
    return font


def _calibrate_hangul_offsets(
    pil_font: ImageFont.FreeTypeFont,
    cell_w: int,
    cell_h: int,
) -> tuple[int, int]:
    """대표 한글 글자('한','가','국','명')의 실제 잉크 경계를 측정해 수직·수평 중앙 기준 오프셋을 구합니다."""
    pad = 12
    ys_min: list[int] = []
    ys_max: list[int] = []
    xs_min: list[int] = []
    xs_max: list[int] = []
    for sample in ("한", "가", "국", "명"):
        canvas = Image.new("L", (cell_w + pad * 2, cell_h + pad * 2), 0)
        ImageDraw.Draw(canvas).text((pad, pad), sample, font=pil_font, fill=255)
        arr = np.array(canvas, dtype=np.uint8)
        ys, xs = np.where(arr > 16)
        if len(xs) > 0:
            xs_min.append(int(xs.min()) - pad)
            xs_max.append(int(xs.max()) - pad)
            ys_min.append(int(ys.min()) - pad)
            ys_max.append(int(ys.max()) - pad)
    if not xs_min:
        return 1, 0
    avg_cx = (sum(xs_min) + sum(xs_max)) / (2.0 * len(xs_min))
    avg_cy = (sum(ys_min) + sum(ys_max)) / (2.0 * len(ys_min))
    dx = int(round((cell_w - 1) / 2.0 - avg_cx))
    dy = int(round((cell_h - 1) / 2.0 - avg_cy))
    return dx, dy


def _render_proportional_glyph(
    pil_font: ImageFont.FreeTypeFont,
    ch: str,
    cell_w: int,
    cell_h: int,
    adv_w: int,
    dx_full: int,
    dy: int,
    is_half: bool,
    pad: int = 20,
) -> tuple[np.ndarray, bool]:
    """비고정폭 TTF 글리프를 셀 크기 안에 겹침·잘림 없이 깔끔하게 렌더링합니다.

    - 반각(ASCII 및 반각 기호): `adv_w == cell_w // 2` 폭 안에 맞춰 수평 정렬.
      `W`/`M`/`%` 등 폭이 `adv_w - 1`보다 넓은 글자는 가로만 부드럽게 압축해 인접 글자와 겹치지 않게 함.
    - 전각(한글/한자 등): `bitmap.cmgl` 1px 외곽선이 잘리지 않도록 셀 경계 안쪽(1px 여백)으로 보정.
    """
    canvas = Image.new("L", (cell_w + pad * 2, cell_h + pad * 2), 0)
    base_x = pad if is_half else (pad + dx_full)
    ImageDraw.Draw(canvas).text((base_x, pad + dy), ch, font=pil_font, fill=255)
    arr = np.array(canvas, dtype=np.uint8)
    ys, xs = np.where(arr > 0)
    if len(xs) == 0:
        return np.zeros((cell_h, cell_w), dtype=np.uint8), False

    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    ink_w = x1 - x0 + 1
    ink_h = y1 - y0 + 1
    shifted = False

    # 수직 위치는 공통 베이스라인 유지, 단 셀 범위를 벗어날 때만 최소 보정(외곽선 1px 여백 고려)
    margin_y = 1 if cell_h >= 24 else 0
    rel_y0 = y0 - pad
    rel_y1 = y1 - pad
    crop = arr[y0 : y1 + 1, x0 : x1 + 1]
    max_h = cell_h - margin_y * 2
    if ink_h > max_h:
        crop_im = Image.fromarray(crop, mode="L").resize(
            (ink_w, max_h), Image.Resampling.LANCZOS
        )
        crop = np.array(crop_im, dtype=np.uint8)
        ink_h = max_h
        rel_y0 = margin_y
        shifted = True
    else:
        if rel_y0 < margin_y:
            rel_y0 = margin_y
            shifted = True
        elif rel_y1 > cell_h - 1 - margin_y:
            rel_y0 = cell_h - margin_y - ink_h
            shifted = True

    if is_half:
        # 반각 글자: [0 .. adv_w) 안에 수평 배치 (최대 ink_w = adv_w - 1)
        max_w = max(2, adv_w - 1)
        if ink_w > max_w:
            crop_im = Image.fromarray(crop, mode="L").resize(
                (max_w, ink_h), Image.Resampling.LANCZOS
            )
            crop = np.array(crop_im, dtype=np.uint8)
            ink_w = max_w
            shifted = True
        target_x0 = max(0, (adv_w - ink_w) // 2)
    else:
        margin_x = 1 if cell_w >= 24 else 0
        max_w = cell_w - margin_x * 2
        if ink_w > max_w:
            crop_im = Image.fromarray(crop, mode="L").resize(
                (max_w, ink_h), Image.Resampling.LANCZOS
            )
            crop = np.array(crop_im, dtype=np.uint8)
            ink_w = max_w
            shifted = True
        rel_x0 = x0 - pad
        if rel_x0 < margin_x or rel_x0 + ink_w > cell_w - margin_x:
            target_x0 = max(margin_x, (cell_w - ink_w) // 2)
            shifted = True
        else:
            target_x0 = rel_x0

    out = np.zeros((cell_h, cell_w), dtype=np.uint8)
    y_end = min(cell_h, rel_y0 + ink_h)
    x_end = min(cell_w, target_x0 + ink_w)
    out[rel_y0:y_end, target_x0:x_end] = crop[: y_end - rel_y0, : x_end - target_x0]
    return out, shifted


def _is_fullwidth_script(cp: int) -> bool:
    return (
        (0xAC00 <= cp <= 0xD7A3)  # 한글 완성형
        or (0x3131 <= cp <= 0x318E)  # 한글 호환 자모
        or (0x4E00 <= cp <= 0x9FFF)  # CJK 통합 한자
        or (0x3400 <= cp <= 0x4DBF)
        or (0xF900 <= cp <= 0xFAFF)
        or (0x3000 <= cp <= 0x30FF)  # CJK 구두점/가나
        or (0xFF00 <= cp <= 0xFFEF)  # 전각 기호
    )


def _compute_adv_width(
    cp: int,
    cw: int,
    raw_adv: int | None,
    upm: int,
    orig_rec: Any | None,
) -> tuple[int, bool]:
    """`apply_translations.py` 줄바꿈 폭 계산과 100% 맞물리는 advance width와 반각 여부를 반환합니다."""
    if cp <= 0x7F:
        return cw // 2, True
    if chr(cp) in HALF_WIDTH_EXTRA_CHARS:
        return cw // 2, True
    if _is_fullwidth_script(cp):
        return cw, False
    if orig_rec is not None:
        w = max(1, min(cw, int(orig_rec.w)))
        return w, w <= cw // 2
    if raw_adv is not None and raw_adv > 0:
        if raw_adv <= upm // 2:
            return cw // 2, True
        return cw, False
    return cw, False


def _collect_required_extra_chars(touqi_dir: Path, bf: Any) -> list[int]:
    """`used-chars.txt` + 번역/독음 델타 + QoL 경고 문구의 모든 BMP 문자를 수집합니다."""
    seen: set[int] = set()
    ordered: list[int] = []

    def add_cp(cp: int) -> None:
        if bf.is_valid_xfi_cp(cp) and cp not in seen:
            seen.add(cp)
            ordered.append(cp)

    used_chars_path = touqi_dir / "build" / "used-chars.txt"
    if used_chars_path.is_file():
        cps, _ = bf.load_chars_file(str(used_chars_path))
        for cp in cps:
            add_cp(cp)

    # QoL 경고 표식·타이틀 필수 문자 선반영
    for text in ("두칠", " [신중]", " [주의! 누르지 마세요]"):
        for ch in text:
            add_cp(ord(ch))

    # 한자 독음 델타 / 화자 맵(및 release patch-data)에 추가로 등장하는 문자도 안전하게 포함
    tr_dir = ko_patch.translations_dir(touqi_dir)
    extra_files = ["translations-hanja-delta.json", "glossary-hanja.json"]
    if not used_chars_path.is_file():
        extra_files.insert(0, "translations.json")
    for fn in extra_files:
        fp = tr_dir / fn
        if not fp.is_file():
            continue
        try:
            obj = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        mapping = obj.get("items") or obj.get("speakers") or {}
        if isinstance(mapping, dict):
            for val in mapping.values():
                if isinstance(val, str):
                    for ch in val:
                        add_cp(ord(ch))
    names_path = tr_dir / "story-names.json"  # 저장 칸의 장소 이름
    if names_path.is_file():
        for row in json.loads(names_path.read_text(encoding="utf-8"))["names"]:
            for ch in row["ko"] + row.get("ko_hanja", ""):
                add_cp(ord(ch))
    return ordered


def _collect_fallback_ttfs(primary_ttf: Path, touqi_dir: Path) -> list[Path]:
    """기본 TTF에 없는 특수 기호·카오모지를 메꿀 보조 TTF 목록을 반환합니다."""
    cands: list[Path] = []
    seen: set[str] = {os.path.normcase(os.path.realpath(primary_ttf))}

    def add_if_exists(p: Path) -> None:
        if not p.is_file():
            return
        rp = os.path.normcase(os.path.realpath(p))
        if rp not in seen:
            seen.add(rp)
            cands.append(p)

    # 1) 시스템 광범위 유니코드 폰트 (함초롬바탕/맑은고딕/Segoe UI/Arial)
    for base in _font_search_dirs():
        for name in ("HANBatang.ttf", "malgun.ttf", "segoeui.ttf", "arial.ttf"):
            add_if_exists(base / name)
    # 2) 한패 내장 픽셀 TTF
    add_if_exists(touqi_dir / "fonts" / "source" / "fusion-pixel-12px-monospaced-ko.ttf")
    return cands


def _build_proportional_atlas(
    *,
    bf: Any,
    orig: Any,
    orig_fallback_26: Any | None,
    codepoints: Sequence[int],
    primary_ttf: Path,
    fallback_ttfs: Sequence[Path],
    render_px: int,
) -> tuple[Any, dict[str, int]]:
    tt_primary = _open_ttfont(primary_ttf)
    cmap_primary = tt_primary.getBestCmap() or {}
    hmtx_primary = tt_primary["hmtx"]
    upm_primary = int(tt_primary["head"].unitsPerEm)
    pil_primary = _load_pil_font(primary_ttf, render_px)

    cols, rows, cw, ch = orig.cols, orig.rows, orig.cell_w, orig.cell_h
    dx_primary, dy_primary = _calibrate_hangul_offsets(pil_primary, cw, ch)

    fb_entries: list[tuple[TTFont, dict[int, str], Any, int, ImageFont.FreeTypeFont, int, int]] = []
    for fpath in fallback_ttfs:
        try:
            tt_f = _open_ttfont(fpath)
            cm_f = tt_f.getBestCmap() or {}
            hm_f = tt_f["hmtx"]
            upm_f = int(tt_f["head"].unitsPerEm)
            pf_f = _load_pil_font(fpath, render_px)
            dxf, dyf = _calibrate_hangul_offsets(pf_f, cw, ch)
            fb_entries.append((tt_f, cm_f, hm_f, upm_f, pf_f, dxf, dyf))
        except Exception:
            continue

    orig_by_cp = {r.codepoint: r for r in orig.records}
    orig26_by_cp = (
        {r.codepoint: r for r in orig_fallback_26.records}
        if orig_fallback_26 is not None
        else {}
    )

    per_page = cols * rows
    total = len(codepoints)
    page_count = max(1, math.ceil(total / per_page))
    pages: list[np.ndarray] = []
    for p in range(page_count):
        if p < page_count - 1:
            used_rows = rows
        else:
            rem = total - p * per_page
            used_rows = max(1, math.ceil(rem / cols))
        pages.append(np.zeros((used_rows * ch, cols * cw, 4), dtype=np.uint8))

    records = []
    stats = {
        "total": total,
        "rendered_primary": 0,
        "rendered_fallback_ttf": 0,
        "copied_orig": 0,
        "scaled_from_orig26": 0,
        "missing_all": 0,
        "shifted_or_fitted": 0,
    }

    try:
        for idx, cp in enumerate(codepoints):
            p = idx // per_page
            rem = idx % per_page
            r = rem // cols
            c = rem % cols
            y0, x0 = r * ch, c * cw
            orig_rec = orig_by_cp.get(cp)
            orig26_rec = orig26_by_cp.get(cp)

            alpha: np.ndarray | None = None
            adv_w: int = cw // 2 if cp <= 0x7F else cw

            if cp in cmap_primary:
                gname = cmap_primary[cp]
                raw_adv = hmtx_primary[gname][0]
                adv_w, is_half = _compute_adv_width(cp, cw, raw_adv, upm_primary, orig_rec)
                cand_alpha, fitted = _render_proportional_glyph(
                    pil_primary,
                    chr(cp),
                    cw,
                    ch,
                    adv_w,
                    dx_primary,
                    dy_primary,
                    is_half=is_half,
                )
                if cp in BLANK_ALLOWED_CPS or np.any(cand_alpha > 0):
                    alpha = cand_alpha
                    stats["rendered_primary"] += 1
                    if fitted:
                        stats["shifted_or_fitted"] += 1

            if alpha is None:
                for _tt_f, cm_f, hm_f, upm_f, pf_f, dxf, dyf in fb_entries:
                    if cp not in cm_f:
                        continue
                    gname = cm_f[cp]
                    raw_adv = hm_f[gname][0]
                    adv_w, is_half = _compute_adv_width(cp, cw, raw_adv, upm_f, orig_rec)
                    cand_alpha, fitted = _render_proportional_glyph(
                        pf_f,
                        chr(cp),
                        cw,
                        ch,
                        adv_w,
                        dxf,
                        dyf,
                        is_half=is_half,
                    )
                    if cp in BLANK_ALLOWED_CPS or np.any(cand_alpha > 0):
                        alpha = cand_alpha
                        stats["rendered_fallback_ttf"] += 1
                        if fitted:
                            stats["shifted_or_fitted"] += 1
                        break

            if alpha is None and orig_rec is not None:
                orig_alpha = orig.get_cell(orig_rec.idx)[:, :, 3]
                if cp in BLANK_ALLOWED_CPS or np.any(orig_alpha > 0):
                    alpha = orig_alpha
                    adv_w, _ = _compute_adv_width(cp, cw, None, upm_primary, orig_rec)
                    stats["copied_orig"] += 1

            if alpha is None and orig26_rec is not None and orig_fallback_26 is not None:
                src26 = orig_fallback_26.get_cell(orig26_rec.idx)[:, :, 3]
                if cp in BLANK_ALLOWED_CPS or np.any(src26 > 0):
                    scaled_im = Image.fromarray(src26, mode="L").resize(
                        (cw, ch), Image.Resampling.LANCZOS
                    )
                    alpha = np.array(scaled_im, dtype=np.uint8)
                    adv_w = max(1, min(cw, int(round(orig26_rec.w * cw / orig_fallback_26.cell_w))))
                    if cp <= 0x7F:
                        adv_w = cw // 2
                    stats["scaled_from_orig26"] += 1

            if alpha is None:
                alpha = np.zeros((ch, cw), dtype=np.uint8)
                adv_w = cw // 2 if cp <= 0x7F else cw
                if cp not in BLANK_ALLOWED_CPS:
                    stats["missing_all"] += 1

            pages[p][y0 : y0 + ch, x0 : x0 + cw, 0:3] = 0
            pages[p][y0 : y0 + ch, x0 : x0 + cw, 3] = alpha
            records.append(bf.XfiRecord(idx=idx, w=adv_w, h=ch, codepoint=cp))
    finally:
        tt_primary.close()
        for tt_f, *_ in fb_entries:
            tt_f.close()

    return bf.XfiAtlas(cols, rows, cw, ch, records, pages), stats


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _invalidate_cache_meta(cache_dir: Path) -> None:
    """다시 굽기 전에 옛 `meta.json`의 「검증됨」 표시를 내립니다.

    아틀라스 파일을 덮어쓰는 도중 빌드가 끊기면 옛 meta(verified=true)와 새·옛 파일이 섞인 채 남아
    다음 실행이 깨진 캐시를 「유효」로 재사용하게 돼요.
    """
    meta_path = cache_dir / "meta.json"
    if not meta_path.is_file():
        return
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    meta["verified"] = False
    _atomic_write_json(meta_path, meta)


def _verify_preset_dir(
    out_dir: Path,
    bf: Any,
    extra_chars: Sequence[int],
) -> dict[str, Any]:
    ver_18 = bf.verify_atlas(str(out_dir), 18, 56, 56, 18, 18, require_ksx=True)
    ver_26 = bf.verify_atlas(str(out_dir), 26, 39, 39, 26, 26, require_ksx=True)
    if not ver_18["ok"] or not ver_26["ok"]:
        raise RuntimeError(
            f"비트맵 폰트 검증 실패: $18={ver_18['errors']}, $26={ver_26['errors']}"
        )

    atlas_18 = bf.load_built_atlas(str(out_dir), 18)
    atlas_26 = bf.load_built_atlas(str(out_dir), 26)

    # ASCII(<=0x7F) advance width == cw // 2 강제 검증
    bad_ascii_18 = [r.codepoint for r in atlas_18.records if r.codepoint <= 0x7F and r.w != 9]
    bad_ascii_26 = [r.codepoint for r in atlas_26.records if r.codepoint <= 0x7F and r.w != 13]
    if bad_ascii_18 or bad_ascii_26:
        raise AssertionError(
            f"ASCII 반각 폭 고정 위반: $18={len(bad_ascii_18)}건, $26={len(bad_ascii_26)}건"
        )

    # $26 PNG 페이지 너비 1014 & 높이 26 배수 (bitmap.cmgl 외곽선 조건) 검증
    for pi, page in enumerate(atlas_26.pages, start=1):
        ph, pw, _ = page.shape
        if pw != 1014 or ph < 26 or (ph % 26) != 0:
            raise AssertionError(f"$26 페이지 {pi} 크기 규격 위반: {pw}x{ph}")

    # 번역문 사용 문자 누락 0자 검증
    by_cp_18 = {r.codepoint: r for r in atlas_18.records}
    by_cp_26 = {r.codepoint: r for r in atlas_26.records}
    missing_18 = [cp for cp in extra_chars if cp not in by_cp_18]
    missing_26 = [cp for cp in extra_chars if cp not in by_cp_26]
    empty_26 = [
        cp
        for cp in extra_chars
        if cp not in BLANK_ALLOWED_CPS
        and cp in by_cp_26
        and not np.any(atlas_26.get_cell(by_cp_26[cp].idx)[:, :, 3] > 0)
    ]
    if missing_18 or missing_26 or empty_26:
        raise AssertionError(
            f"필수 글리프 누락/빈 셀 감지: miss18={len(missing_18)}, miss26={len(missing_26)}, empty26={len(empty_26)}"
        )

    return {
        "verify_18": ver_18,
        "verify_26": ver_26,
        "missing_used_18": len(missing_18),
        "missing_used_26": len(missing_26),
        "empty_used_26": len(empty_26),
        "ascii_count_18": sum(1 for r in atlas_18.records if r.codepoint <= 0x7F),
        "ascii_count_26": sum(1 for r in atlas_26.records if r.codepoint <= 0x7F),
    }


def _baked_files(preset: str) -> dict[str, Path]:
    """미리 구운 한 벌을 게임이 읽는 파일 이름에 맞춰 돌려줘요. 하나라도 없으면 빈 dict."""
    font, variant, fill = BAKED[preset]
    root = BAKED_DIR / font
    found = {
        BITMAP_FONT_FILES[0]: root / "18.xfi",
        BITMAP_FONT_FILES[1]: root / variant / "18-1.png",
        BITMAP_FONT_FILES[2]: root / "26.xfi",
        BITMAP_FONT_FILES[3]: root / variant / "26-1.png",
        BITMAP_FONT_FILES[4]: root / variant / "26-2.png",
        BITMAP_FONT_FILES[5]: BAKED_DIR / "shared" / fill / variant / "26-3.png",
    }
    return found if all(p.is_file() for p in found.values()) else {}


def _cached_files_match(cache_dir: Path, meta: dict[str, Any]) -> bool:
    if not isinstance(meta, dict) or not isinstance(meta.get("files"), list):
        return False
    rows = meta["files"]
    if len(rows) != len(BITMAP_FONT_FILES) or (cache_dir / "meta.json").is_symlink():
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            return False
        name = row["name"]
        if name not in BITMAP_FONT_FILES or name in seen:
            return False
        seen.add(name)
        path = cache_dir / name
        if path.is_symlink() or not path.is_file() or type(row.get("bytes")) is not int:
            return False
        if row["bytes"] <= 0 or row["bytes"] != path.stat().st_size:
            return False
        if row.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest():
            return False
    return True


def _use_baked(preset: str, files: dict[str, Path], out_dir: Path, touqi_dir: Path, force: bool) -> dict[str, Any]:
    """미리 구운 글꼴을 캐시 폴더에 놓고 검사해요. 번역문의 글자가 하나라도 없으면 AssertionError."""
    data = {name: path.read_bytes() for name, path in files.items()}
    digest = hashlib.sha256(b"".join(data[name] for name in BITMAP_FONT_FILES)).hexdigest()
    try:
        meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
        same = meta["verified"] and meta["baked_sha256"] == digest and bool(meta.get("files")) and _cached_files_match(out_dir, meta)
    except Exception:
        same = False
    if same and not force:
        return meta | {"cached": True}

    _ensure_touqi_tools(touqi_dir)
    import build_font as bf  # type: ignore

    out_dir.mkdir(parents=True, exist_ok=True)
    _invalidate_cache_meta(out_dir)
    for name, raw in data.items():
        if name.endswith(".png"):  # 데이터 팩 안의 글꼴 그림은 원작과 같은 RGBA 로 맞춰요
            buf = io.BytesIO()
            Image.open(io.BytesIO(raw)).convert("RGBA").save(buf, "PNG", optimize=True)
            raw = data[name] = buf.getvalue()
        (out_dir / name).write_bytes(raw)
    verify = _verify_preset_dir(out_dir, bf, _collect_required_extra_chars(touqi_dir, bf))
    baked = json.loads((BAKED_DIR / "fonts.json").read_text(encoding="utf-8"))
    entry = next(e for e in baked["fonts"] if e["id"] == BAKED[preset][0])
    numbers = entry["variants"][BAKED[preset][1]]

    def stats(cell: str) -> dict[str, int]:
        n = numbers[cell]
        return {"total": n["glyphs"], "rendered_primary": n["own"], "rendered_fallback_ttf": n["filled"],
                "copied_orig": 0, "scaled_from_orig26": 0, "missing_all": 0, "shifted_or_fitted": n["squeezed_hangul"]}

    meta = {
        "builder_version": BUILDER_VERSION,
        "preset": preset,
        "cached": False,
        "verified": True,
        "ttf_name": f"{entry['label']} ({BAKED[preset][1]})",
        "ttf_size": 0,
        "baked_sha256": digest,
        "render_px_18": numbers["18"]["px"],
        "render_px_26": numbers["26"]["px"],
        "stats_18": stats("18"),
        "stats_26": stats("26"),
        "files": [{"name": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in data.items()],
        "verify": verify,
    }
    _atomic_write_json(out_dir / "meta.json", meta)
    return meta


def _is_cache_valid(cache_dir: Path, preset: str, ttf_path: Path) -> bool:
    meta_path = cache_dir / "meta.json"
    if not meta_path.is_file():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if not _cached_files_match(cache_dir, meta):
            return False
        st = ttf_path.stat()
        return (
            meta.get("builder_version") == BUILDER_VERSION
            and meta.get("preset") == preset
            and meta.get("ttf_name") == ttf_path.name
            and meta.get("ttf_size") == st.st_size
            and bool(meta.get("verified"))
        )
    except Exception:
        return False


def build_font_preset(
    preset: str,
    touqi_dir: Path,
    cache_root: Path | None = None,
    *,
    steam_dir: Path | None = None,
    custom_ttf: Path | None = None,
    force_rebuild: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """지정 프리셋(`pixel` | `gothic` | `serif` | `phone`) 비트맵 폰트 폴더와 메타 정보를 반환합니다."""
    preset = str(preset or "pixel").strip().lower()
    if preset not in FONT_PRESETS:
        raise ValueError(f"지원하지 않는 폰트 프리셋입니다: {preset!r} (허용: {', '.join(FONT_PRESETS)})")

    if preset == "pixel":
        pixel_dir = ko_patch.pixel_font_dir(touqi_dir)
        for fn in BITMAP_FONT_FILES:
            if not (pixel_dir / fn).is_file():
                raise FileNotFoundError(f"기본 픽셀 폰트 파일이 없습니다: {pixel_dir / fn}")
        return pixel_dir, {
            "preset": "pixel",
            "cached": True,
            "source_dir": str(pixel_dir),
            "ttf_name": "fusion-pixel-12px-monospaced-ko.ttf",
        }

    mods_root = Path(__file__).resolve().parent.parent
    out_dir = (cache_root or (mods_root / "cache" / "fonts")) / preset
    baked = {} if custom_ttf is not None else _baked_files(preset)
    try:
        ttf_path = detect_system_font(preset, custom_ttf=custom_ttf)
    except FileNotFoundError:
        if not baked:
            raise
        ttf_path = None
    if baked and (preset == "phone" or ttf_path is None):
        try:
            return out_dir, _use_baked(preset, baked, out_dir, touqi_dir, force_rebuild)
        except (AssertionError, RuntimeError):
            if ttf_path is None:
                raise
            # 번역이 바뀌어 새 글자가 생겼는데 글꼴을 아직 다시 안 구운 때예요. PC 글꼴로 구워요

    if not force_rebuild and _is_cache_valid(out_dir, preset, ttf_path):
        meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
        meta["cached"] = True
        return out_dir, meta

    _ensure_touqi_tools(touqi_dir)
    import build_font as bf  # type: ignore

    # 원작 아틀라스는 반드시 한패 원본 백업을 먼저 써요
    orig_data_dir = ko_patch.original_dir(touqi_dir)
    if not (orig_data_dir / "filemap.bin").is_file() or not (orig_data_dir / "data05.bin").is_file():
        if steam_dir is not None and (steam_dir / "Asset" / "data" / "filemap.bin").is_file():
            orig_data_dir = steam_dir / "Asset" / "data"
        else:
            raise FileNotFoundError(f"원본 폰트 아틀라스 소스를 찾을 수 없습니다: {orig_data_dir}")

    orig_18 = _load_original_atlas_from_data_dir(orig_data_dir, 18, bf)
    orig_26 = _load_original_atlas_from_data_dir(orig_data_dir, 26, bf)

    extra_chars = _collect_required_extra_chars(touqi_dir, bf)
    limit_18 = orig_18.per_page  # 3,136 (1장 고정)
    limit_26 = orig_26.per_page * 3  # 4,563 (3장, Map.bin 호환)

    cps_18, dropped_18 = bf.select_codepoints_18(orig_18, extra_chars, limit_18)
    cps_26, dropped_26 = bf.select_codepoints_26(orig_26, extra_chars, limit_26, "poc")
    if dropped_18 or dropped_26:
        raise RuntimeError(
            f"폰트 슬롯 한도 초과로 필수 문자가 탈락했습니다: dropped_18={dropped_18}, dropped_26={dropped_26}"
        )

    fallback_ttfs = _collect_fallback_ttfs(ttf_path, touqi_dir)

    # 셀 내부에 1px 외곽선 여유를 두고 선명하게 채우는 렌더링 픽셀 크기
    render_px_18, render_px_26 = RENDER_PX[preset]

    built_18, stats_18 = _build_proportional_atlas(
        bf=bf,
        orig=orig_18,
        orig_fallback_26=orig_26,
        codepoints=cps_18,
        primary_ttf=ttf_path,
        fallback_ttfs=fallback_ttfs,
        render_px=render_px_18,
    )
    built_26, stats_26 = _build_proportional_atlas(
        bf=bf,
        orig=orig_26,
        orig_fallback_26=None,
        codepoints=cps_26,
        primary_ttf=ttf_path,
        fallback_ttfs=fallback_ttfs,
        render_px=render_px_26,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    _invalidate_cache_meta(out_dir)
    files_18 = bf.save_atlas(built_18, str(out_dir), 18)
    files_26 = bf.save_atlas(built_26, str(out_dir), 26)
    verify = _verify_preset_dir(out_dir, bf, extra_chars)

    st = ttf_path.stat()
    meta: dict[str, Any] = {
        "builder_version": BUILDER_VERSION,
        "preset": preset,
        "cached": False,
        "verified": True,
        "ttf_name": ttf_path.name,
        "ttf_size": st.st_size,
        "render_px_18": render_px_18,
        "render_px_26": render_px_26,
        "stats_18": stats_18,
        "stats_26": stats_26,
        "files": [{"name": n, "bytes": b, "sha256": hashlib.sha256((out_dir / n).read_bytes()).hexdigest()} for n, b in (files_18 + files_26)],
        "verify": verify,
    }
    _atomic_write_json(out_dir / "meta.json", meta)
    return out_dir, meta


def get_font_overrides(
    preset: str,
    touqi_dir: Path,
    cache_root: Path | None = None,
    *,
    steam_dir: Path | None = None,
    force_rebuild: bool = False,
) -> tuple[dict[str, bytes], dict[str, Any]]:
    """`repack_entries`에 바로 넘길 `Font/<파일명> -> bytes` 딕셔너리와 메타 정보를 반환합니다."""
    font_dir, meta = build_font_preset(
        preset=preset,
        touqi_dir=touqi_dir,
        cache_root=cache_root,
        steam_dir=steam_dir,
        force_rebuild=force_rebuild,
    )
    overrides: dict[str, bytes] = {}
    for fn in BITMAP_FONT_FILES:
        fp = font_dir / fn
        if not fp.is_file():
            raise FileNotFoundError(f"빌드된 폰트 파일이 누락되었습니다: {fp}")
        overrides[f"Font/{fn}"] = fp.read_bytes()
    return overrides, meta
