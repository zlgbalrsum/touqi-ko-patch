#!/usr/bin/env python3
"""두칠괴담(頭七) 비트맵 폰트(.xfi + RGBA PNG 아틀라스) 빌더.

원작 `Asset/data/filemap.bin` + `Map.bin` + `dataXX.bin`에서 기존
`Fusion Pixel monospaced$18/$26` 비트맵 폰트의 글자 목록과 폭만 읽기 전용으로 참조하고,
지정한 TTF(예: `fusion-pixel-12px-monospaced-ko.ttf`)로 한글이 포함된
호환 `.xfi` 및 PNG 아틀라스를 생성·검증한다. 원작 글꼴 그림은 결과에 옮기지 않는다 —
TTF 에 없는 글자는 `pixel_fill.py` 가 공개 글꼴로 구워 채운다.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

FONT_BASE_NAME = "Fusion Pixel monospaced"
SHARERES_PREFIX = "https://dlcdn1.cgyouxi.com/shareres/"
KO_EXTRA_PUNCT = list("·—…「」『』‘’“”~？！：，。")
KSX_HANGUL_COUNT = 2350


@dataclass(frozen=True)
class FileMapEntry:
    url: str
    ext: str
    pack: int
    offset: int
    size: int
    flag: int


@dataclass(frozen=True)
class XfiRecord:
    idx: int
    w: int
    h: int
    codepoint: int


@dataclass
class XfiAtlas:
    cols: int
    rows: int
    cell_w: int
    cell_h: int
    records: List[XfiRecord]
    pages: List[np.ndarray]  # list of (H, W, 4) uint8

    @property
    def per_page(self) -> int:
        return self.cols * self.rows

    def get_cell(self, idx: int) -> np.ndarray:
        p = idx // self.per_page
        rem = idx % self.per_page
        r = rem // self.cols
        c = rem % self.cols
        y0 = r * self.cell_h
        x0 = c * self.cell_w
        return self.pages[p][y0 : y0 + self.cell_h, x0 : x0 + self.cell_w]


def parse_filemap(filemap_path: str) -> List[FileMapEntry]:
    with open(filemap_path, "rb") as f:
        raw = f.read()
    entries: List[FileMapEntry] = []
    pos = 0
    total = len(raw)
    while pos < total:
        (ulen,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        url = raw[pos : pos + ulen].decode("utf-8")
        pos += ulen
        (elen,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        ext = raw[pos : pos + elen].decode("utf-8")
        pos += elen
        pack, offset, size, flag = struct.unpack_from("<HIIB", raw, pos)
        pos += 11
        entries.append(FileMapEntry(url, ext, pack, offset, size, flag))
    if pos != total:
        raise ValueError(f"filemap.bin trailing bytes: {pos}/{total}")
    return entries


def read_pack_slice(data_dir: str, entry: FileMapEntry) -> bytes:
    pack_path = os.path.join(data_dir, f"data{entry.pack:02d}.bin")
    with open(pack_path, "rb") as f:
        f.seek(entry.offset)
        buf = f.read(entry.size)
    if len(buf) != entry.size:
        raise IOError(f"short read on {pack_path}: {len(buf)}/{entry.size}")
    return buf


def parse_map_bin(raw: bytes) -> Dict[str, Tuple[int, str]]:
    (count,) = struct.unpack_from("<I", raw, 0)
    pos = 4
    mapping: Dict[str, Tuple[int, str]] = {}
    for _ in range(count):
        (plen,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        path = raw[pos : pos + plen].decode("utf-8")
        pos += plen
        (size,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        (hlen,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        md5 = raw[pos : pos + hlen].decode("utf-8")
        pos += hlen
        mapping[path] = (size, md5)
    if pos != len(raw):
        raise ValueError(f"Map.bin trailing bytes: {pos}/{len(raw)}")
    return mapping


def parse_xfi_bytes(raw: bytes) -> Tuple[int, int, int, int, List[XfiRecord]]:
    if len(raw) < 20:
        raise ValueError(f".xfi too short: {len(raw)} bytes")
    cols, rows, cell_w, cell_h, count = struct.unpack_from("<5I", raw, 0)
    expected = 20 + 14 * count
    if len(raw) != expected:
        raise ValueError(f".xfi size mismatch: actual={len(raw)}, expected={expected}")
    records: List[XfiRecord] = []
    for i in range(count):
        idx, w, h, cp = struct.unpack_from("<IIIH", raw, 20 + i * 14)
        records.append(XfiRecord(idx, w, h, cp))
    return cols, rows, cell_w, cell_h, records


def serialize_xfi(
    cols: int, rows: int, cell_w: int, cell_h: int, records: Sequence[XfiRecord]
) -> bytes:
    buf = bytearray(20 + 14 * len(records))
    struct.pack_into("<5I", buf, 0, cols, rows, cell_w, cell_h, len(records))
    for i, rec in enumerate(records):
        struct.pack_into("<IIIH", buf, 20 + i * 14, rec.idx, rec.w, rec.h, rec.codepoint)
    return bytes(buf)


def load_original_atlas(game_dir: str, size_tag: int) -> XfiAtlas:
    """게임 폴더(Asset/data)에서 원작 .xfi와 연결 PNG 페이지를 읽기 전용으로 로드."""
    return load_atlas_from_packs(os.path.join(game_dir, "Asset", "data"), size_tag)


def load_atlas_from_packs(data_dir: str, size_tag: int) -> XfiAtlas:
    """`filemap.bin` 과 `dataXX.bin` 이 있는 폴더(게임의 Asset/data 또는 원본 백업)에서 원작 글꼴을 읽어요."""
    entries = parse_filemap(os.path.join(data_dir, "filemap.bin"))
    by_hash = {
        e.url.rsplit("/", 1)[-1]: e
        for e in entries
        if e.url.startswith(SHARERES_PREFIX)
    }
    map_entries = [e for e in entries if e.url.endswith("/Map.bin")]
    if not map_entries:
        raise FileNotFoundError("filemap.bin에서 최상위 /Map.bin을 찾지 못했습니다.")
    vmap = parse_map_bin(read_pack_slice(data_dir, map_entries[0]))

    xfi_vpath = f"Font/{FONT_BASE_NAME}${size_tag}.xfi"
    if xfi_vpath not in vmap:
        raise FileNotFoundError(f"Map.bin에서 {xfi_vpath}를 찾지 못했습니다.")
    xfi_raw = read_pack_slice(data_dir, by_hash[vmap[xfi_vpath][1]])
    cols, rows, cell_w, cell_h, records = parse_xfi_bytes(xfi_raw)

    per_page = cols * rows
    page_count = max(1, math.ceil(len(records) / per_page))
    pages: List[np.ndarray] = []
    for p in range(1, page_count + 1):
        png_vpath = f"Font/{FONT_BASE_NAME}${size_tag}${p}.png"
        if png_vpath not in vmap:
            raise FileNotFoundError(f"Map.bin에서 {png_vpath}를 찾지 못했습니다.")
        png_raw = read_pack_slice(data_dir, by_hash[vmap[png_vpath][1]])
        with Image.open(io.BytesIO(png_raw)) as im:
            pages.append(np.array(im.convert("RGBA"), dtype=np.uint8))
    return XfiAtlas(cols, rows, cell_w, cell_h, records, pages)


def load_built_atlas(atlas_dir: str, size_tag: int) -> XfiAtlas:
    """디스크에 출력된 .xfi와 연결 PNG 페이지를 로드."""
    xfi_path = os.path.join(atlas_dir, f"{FONT_BASE_NAME}${size_tag}.xfi")
    with open(xfi_path, "rb") as f:
        cols, rows, cell_w, cell_h, records = parse_xfi_bytes(f.read())
    per_page = cols * rows
    page_count = max(1, math.ceil(len(records) / per_page))
    pages: List[np.ndarray] = []
    for p in range(1, page_count + 1):
        png_path = os.path.join(atlas_dir, f"{FONT_BASE_NAME}${size_tag}${p}.png")
        with Image.open(png_path) as im:
            if im.mode != "RGBA":
                raise ValueError(f"{png_path}: mode={im.mode}, expected RGBA")
            pages.append(np.array(im, dtype=np.uint8))
    return XfiAtlas(cols, rows, cell_w, cell_h, records, pages)


def get_ksx1001_hangul() -> List[int]:
    cps: List[int] = []
    for lead in range(0xB0, 0xC9):
        for trail in range(0xA1, 0xFF):
            try:
                ch = bytes([lead, trail]).decode("euc-kr")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1 and 0xAC00 <= ord(ch) <= 0xD7A3:
                cps.append(ord(ch))
    assert len(cps) == KSX_HANGUL_COUNT, len(cps)
    return cps


def get_compat_jamo() -> List[int]:
    return list(range(0x3131, 0x3164))  # 51자 (ㄱ..ㅣ)


def is_cjk_unified(cp: int) -> bool:
    return 0x4E00 <= cp <= 0x9FFF


def is_valid_xfi_cp(cp: int) -> bool:
    return 0x20 <= cp <= 0xFFFF and not (0xD800 <= cp <= 0xDFFF)


def load_chars_file(path: Optional[str]) -> Tuple[List[int], int]:
    if not path:
        return [], 0
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    seen = set()
    cps: List[int] = []
    skipped = 0
    for ch in text:
        cp = ord(ch)
        if cp in seen:
            continue
        seen.add(cp)
        if is_valid_xfi_cp(cp):
            cps.append(cp)
        elif ch not in ("\r", "\n", "\t"):
            skipped += 1
    return cps, skipped


def dedup_merge(groups: Sequence[Iterable[int]], limit: int) -> Tuple[List[int], List[int]]:
    seen = set()
    chosen: List[int] = []
    overflow: List[int] = []
    for grp in groups:
        for cp in grp:
            if not is_valid_xfi_cp(cp) or cp in seen:
                continue
            seen.add(cp)
            if len(chosen) < limit:
                chosen.append(cp)
            else:
                overflow.append(cp)
    return chosen, overflow


def select_codepoints_18(
    orig: XfiAtlas, extra_chars: Sequence[int], limit: int
) -> Tuple[List[int], int]:
    orig_cps = [r.codepoint for r in orig.records]
    ascii_cps = list(range(32, 127))
    ksx_cps = get_ksx1001_hangul()
    jamo_cps = get_compat_jamo()
    punct_cps = [ord(c) for c in KO_EXTRA_PUNCT]
    chosen, _ = dedup_merge(
        [orig_cps, extra_chars, ascii_cps, ksx_cps, jamo_cps, punct_cps],
        limit=limit,
    )
    chosen_set = set(chosen)
    dropped_extra = sum(1 for cp in set(extra_chars) if cp not in chosen_set)
    return chosen, dropped_extra


def select_codepoints_26(
    orig: XfiAtlas, extra_chars: Sequence[int], limit: int, preset: str
) -> Tuple[List[int], int]:
    if preset != "poc":
        raise ValueError(f"지원하지 않는 프리셋: {preset}")
    orig_non_cjk = [r.codepoint for r in orig.records if not is_cjk_unified(r.codepoint)]
    orig_cjk = [r.codepoint for r in orig.records if is_cjk_unified(r.codepoint)]
    ascii_cps = list(range(32, 127))
    ksx_cps = get_ksx1001_hangul()
    jamo_cps = get_compat_jamo()
    punct_cps = [ord(c) for c in KO_EXTRA_PUNCT]
    # --chars-file이 지정되면 비-CJK 기본 세트 다음 최우선 배치
    chosen, _ = dedup_merge(
        [orig_non_cjk, ascii_cps, extra_chars, ksx_cps, jamo_cps, punct_cps, orig_cjk],
        limit=limit,
    )
    chosen_set = set(chosen)
    dropped_extra = sum(1 for cp in set(extra_chars) if cp not in chosen_set)
    return chosen, dropped_extra


def render_glyph_alpha(
    pil_font: ImageFont.FreeTypeFont,
    ch: str,
    cell_w: int,
    cell_h: int,
    dx: int,
    dy: int,
    pad: int = 8,
) -> Tuple[np.ndarray, bool]:
    """격리된 버퍼에 글리프를 렌더링하고 셀 밖으로 넘치는 경우에만 최소 시프트 보정."""
    canvas = Image.new("L", (cell_w + pad * 2, cell_h + pad * 2), 0)
    ImageDraw.Draw(canvas).text((pad + dx, pad + dy), ch, font=pil_font, fill=255)
    arr = np.array(canvas, dtype=np.uint8)
    ys, xs = np.where(arr > 0)
    shifted = False
    sx, sy = pad, pad
    if len(xs) > 0:
        x0, x1 = int(xs.min()) - pad, int(xs.max()) - pad
        y0, y1 = int(ys.min()) - pad, int(ys.max()) - pad
        if x1 >= cell_w:
            sx += x1 - (cell_w - 1)
            shifted = True
        elif x0 < 0:
            sx += x0
            shifted = True
        if y1 >= cell_h:
            sy += y1 - (cell_h - 1)
            shifted = True
        elif y0 < 0:
            sy += y0
            shifted = True
        sx = max(0, min(sx, pad * 2))
        sy = max(0, min(sy, pad * 2))
    return arr[sy : sy + cell_h, sx : sx + cell_w], shifted


def build_atlas(
    *,
    orig: XfiAtlas,
    codepoints: Sequence[int],
    ttf_path: str,
    render_px: int,
    dx: int,
    dy: int,
    keep_orig_amp_width: bool = False,
) -> Tuple[XfiAtlas, Dict[str, int]]:
    tt = TTFont(ttf_path)
    cmap = tt.getBestCmap() or {}
    hmtx = tt["hmtx"]
    upm = int(tt["head"].unitsPerEm)
    half_upm = upm // 2

    pil_font = ImageFont.truetype(ttf_path, render_px)
    orig_by_cp: Dict[int, XfiRecord] = {r.codepoint: r for r in orig.records}

    cols, rows, cw, ch = orig.cols, orig.rows, orig.cell_w, orig.cell_h
    per_page = cols * rows
    total = len(codepoints)
    page_count = max(1, math.ceil(total / per_page))

    pages: List[np.ndarray] = []
    for p in range(page_count):
        if p < page_count - 1:
            used_rows = rows
        else:
            rem = total - p * per_page
            used_rows = max(1, math.ceil(rem / cols))
        pages.append(np.zeros((used_rows * ch, cols * cw, 4), dtype=np.uint8))

    records: List[XfiRecord] = []
    stats = {
        "total": total,
        "rendered_ttf": 0,
        "to_fill": 0,
        "shifted_for_clip": 0,
    }
    mae_sum = 0.0
    mae_cnt = 0

    for idx, cp in enumerate(codepoints):
        p = idx // per_page
        rem = idx % per_page
        r = rem // cols
        c = rem % cols
        y0, x0 = r * ch, c * cw
        orig_rec = orig_by_cp.get(cp)

        if cp in cmap:
            glyph_name = cmap[cp]
            raw_adv = hmtx[glyph_name][0]
            if raw_adv <= 0:
                adv_w = orig_rec.w if orig_rec is not None else cw // 2
            elif raw_adv <= half_upm:
                adv_w = cw // 2
            else:
                adv_w = cw
            if keep_orig_amp_width and cp == ord("&") and orig_rec is not None:
                adv_w = orig_rec.w
            alpha, shifted = render_glyph_alpha(pil_font, chr(cp), cw, ch, dx, dy)
            stats["rendered_ttf"] += 1
            if shifted:
                stats["shifted_for_clip"] += 1
            if orig_rec is not None:
                orig_alpha = orig.get_cell(orig_rec.idx)[:, :, 3]
                mae_sum += float(np.abs(alpha.astype(np.int16) - orig_alpha.astype(np.int16)).mean())
                mae_cnt += 1
        else:  # 자리와 폭만 잡아 둬요. 그림은 pixel_fill.py 가 채워요
            alpha = np.zeros((ch, cw), dtype=np.uint8)
            adv_w = orig_rec.w if orig_rec is not None else cw // 2 if cp < 128 else cw
            stats["to_fill"] += 1

        # RGB는 원작과 동일하게 (0, 0, 0) 고정, 알파 채널만 기록
        pages[p][y0 : y0 + ch, x0 : x0 + cw, 0:3] = 0
        pages[p][y0 : y0 + ch, x0 : x0 + cw, 3] = alpha
        records.append(XfiRecord(idx=idx, w=adv_w, h=ch, codepoint=cp))

    tt.close()
    if mae_cnt > 0:
        stats["orig_alpha_mae_x100"] = int(round((mae_sum / mae_cnt) * 100))
        stats["orig_alpha_compared"] = mae_cnt
    return XfiAtlas(cols, rows, cw, ch, records, pages), stats


def save_atlas(atlas: XfiAtlas, out_dir: str, size_tag: int) -> List[Tuple[str, int]]:
    os.makedirs(out_dir, exist_ok=True)
    written: List[Tuple[str, int]] = []
    xfi_name = f"{FONT_BASE_NAME}${size_tag}.xfi"
    xfi_path = os.path.join(out_dir, xfi_name)
    xfi_bytes = serialize_xfi(
        atlas.cols, atlas.rows, atlas.cell_w, atlas.cell_h, atlas.records
    )
    with open(xfi_path, "wb") as f:
        f.write(xfi_bytes)
    written.append((xfi_name, len(xfi_bytes)))

    for i, page in enumerate(atlas.pages, start=1):
        png_name = f"{FONT_BASE_NAME}${size_tag}${i}.png"
        png_path = os.path.join(out_dir, png_name)
        Image.fromarray(page, mode="RGBA").save(png_path, format="PNG", compress_level=9)
        written.append((png_name, os.path.getsize(png_path)))
    return written


def verify_atlas(
    out_dir: str, size_tag: int, expect_cols: int, expect_rows: int, expect_cw: int, expect_ch: int, require_ksx: bool = True
) -> Dict[str, object]:
    """디스크에 저장된 .xfi + PNG를 재파싱해 규격·RGB·KS X 1001 픽셀을 전수 검증."""
    atlas = load_built_atlas(out_dir, size_tag)
    errors: List[str] = []

    if (atlas.cols, atlas.rows, atlas.cell_w, atlas.cell_h) != (
        expect_cols,
        expect_rows,
        expect_cw,
        expect_ch,
    ):
        errors.append(
            f"헤더 불일치: {(atlas.cols, atlas.rows, atlas.cell_w, atlas.cell_h)} != {(expect_cols, expect_rows, expect_cw, expect_ch)}"
        )

    count = len(atlas.records)
    xfi_path = os.path.join(out_dir, f"{FONT_BASE_NAME}${size_tag}.xfi")
    xfi_size = os.path.getsize(xfi_path)
    if xfi_size != 20 + 14 * count:
        errors.append(f".xfi 크기 불일치: {xfi_size} != {20 + 14 * count}")

    seen_cp = set()
    dup_cnt = 0
    surrogate_cnt = 0
    bad_idx = 0
    bad_dim = 0
    by_cp: Dict[int, XfiRecord] = {}
    for expected_idx, rec in enumerate(atlas.records):
        if rec.idx != expected_idx:
            bad_idx += 1
        if rec.h != expect_ch or rec.w <= 0 or rec.w > expect_cw:
            bad_dim += 1
        if 0xD800 <= rec.codepoint <= 0xDFFF:
            surrogate_cnt += 1
        if rec.codepoint in seen_cp:
            dup_cnt += 1
        seen_cp.add(rec.codepoint)
        by_cp[rec.codepoint] = rec

    if bad_idx:
        errors.append(f"idx 비연속: {bad_idx}건")
    if bad_dim:
        errors.append(f"레코드 w/h 범위 오류: {bad_dim}건")
    if dup_cnt:
        errors.append(f"중복 코드포인트: {dup_cnt}건")
    if surrogate_cnt:
        errors.append(f"서로게이트 코드포인트: {surrogate_cnt}건")

    per_page = expect_cols * expect_rows
    expect_pages = max(1, math.ceil(count / per_page))
    if len(atlas.pages) != expect_pages:
        errors.append(f"페이지 수 불일치: {len(atlas.pages)} != {expect_pages}")

    page_dims: List[str] = []
    non_black_rgb = 0
    alpha_levels = set()
    for p_idx, page in enumerate(atlas.pages):
        ph, pw, pc = page.shape
        page_dims.append(f"{pw}x{ph}")
        if pc != 4:
            errors.append(f"page {p_idx+1} 채널 수 != 4")
        if pw != expect_cols * expect_cw:
            errors.append(f"page {p_idx+1} 너비 불일치: {pw}")
        if p_idx < expect_pages - 1:
            exp_h = expect_rows * expect_ch
        else:
            rem = count - p_idx * per_page
            exp_h = max(1, math.ceil(rem / expect_cols)) * expect_ch
        if ph != exp_h:
            errors.append(f"page {p_idx+1} 높이 불일치: {ph} != {exp_h}")
        if np.any(page[:, :, 0:3] != 0):
            non_black_rgb += int(np.any(page[:, :, 0:3] != 0, axis=2).sum())
        alpha_levels.update(int(v) for v in np.unique(page[:, :, 3]))

    if non_black_rgb:
        errors.append(f"RGB != (0,0,0) 픽셀 존재: {non_black_rgb}개")

    ksx = get_ksx1001_hangul()
    ksx_present = 0
    ksx_nonempty = 0
    ksx_empty_samples: List[str] = []
    for cp in ksx:
        rec = by_cp.get(cp)
        if rec is None:
            continue
        ksx_present += 1
        cell = atlas.get_cell(rec.idx)
        if int((cell[:, :, 3] > 0).sum()) > 0:
            ksx_nonempty += 1
        elif len(ksx_empty_samples) < 10:
            ksx_empty_samples.append(chr(cp))

    if require_ksx and (ksx_present != KSX_HANGUL_COUNT or ksx_nonempty != KSX_HANGUL_COUNT):
        errors.append(
            f"KS X 1001 누락/빈 글리프: present={ksx_present}/{KSX_HANGUL_COUNT}, nonempty={ksx_nonempty}/{KSX_HANGUL_COUNT}, empty={ksx_empty_samples}"
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "count": count,
        "pages": page_dims,
        "xfi_bytes": xfi_size,
        "unique_alpha_count": len(alpha_levels),
        "ksx_present": ksx_present,
        "ksx_nonempty": ksx_nonempty,
    }


def render_text_with_atlas(
    atlas: XfiAtlas,
    text: str,
    color: Tuple[int, int, int, int] = (255, 255, 255, 255),
    line_gap: int = 6,
    char_gap: int = 0,
    shadow: Optional[Tuple[int, int, Tuple[int, int, int, int]]] = None,
) -> Image.Image:
    """엔진 `bitmap.cmgl` 규칙(RGB=baseColor.rgb, A=baseColor.a*tex.a)으로 텍스트 렌더."""
    by_cp = {r.codepoint: r for r in atlas.records}
    lines = text.split("\n")
    line_widths: List[int] = []
    for line in lines:
        w = 0
        for ch in line:
            rec = by_cp.get(ord(ch))
            w += (rec.w if rec else atlas.cell_w // 2) + char_gap
        if line and char_gap:
            w -= char_gap
        line_widths.append(w)

    pad_r = max(atlas.cell_w, 0) + (abs(shadow[0]) if shadow else 0)
    pad_b = abs(shadow[1]) if shadow else 0
    out_w = max(1, max(line_widths, default=0) + pad_r)
    out_h = max(1, len(lines) * atlas.cell_h + max(0, len(lines) - 1) * line_gap + pad_b)
    out = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))

    def blit_pass(ox: int, oy: int, rgba: Tuple[int, int, int, int]) -> None:
        cr, cg, cb, ca = rgba
        y = oy
        for line in lines:
            x = ox
            for ch in line:
                rec = by_cp.get(ord(ch))
                if rec is None:
                    # 미등록 글자는 반각 빈 사각형으로 표시
                    draw = ImageDraw.Draw(out)
                    draw.rectangle(
                        [x + 1, y + 2, x + atlas.cell_w // 2 - 2, y + atlas.cell_h - 3],
                        outline=rgba,
                        width=1,
                    )
                    x += atlas.cell_w // 2 + char_gap
                    continue
                alpha = atlas.get_cell(rec.idx)[:, :, 3]
                if np.any(alpha):
                    if ca < 255:
                        alpha_u8 = ((alpha.astype(np.uint16) * ca + 127) // 255).astype(np.uint8)
                    else:
                        alpha_u8 = alpha
                    glyph_rgba = np.empty((atlas.cell_h, atlas.cell_w, 4), dtype=np.uint8)
                    glyph_rgba[:, :, 0] = cr
                    glyph_rgba[:, :, 1] = cg
                    glyph_rgba[:, :, 2] = cb
                    glyph_rgba[:, :, 3] = alpha_u8
                    out.alpha_composite(Image.fromarray(glyph_rgba, mode="RGBA"), (x, y))
                x += rec.w + char_gap
            y += atlas.cell_h + line_gap

    if shadow is not None:
        blit_pass(shadow[0], shadow[1], shadow[2])
    blit_pass(0, 0, color)
    return out


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="頭七 비트맵 폰트(.xfi + PNG) 빌더")
    ap.add_argument("--game-dir", required=True, help="원작 게임 루트 폴더 (Asset/data 포함, 읽기 전용)")
    ap.add_argument("--ttf", required=True, help="렌더링에 사용할 TTF 경로 (예: fusion-pixel-12px-monospaced-ko.ttf)")
    ap.add_argument("--out-dir", required=True, help="생성된 .xfi/PNG 출력 폴더")
    ap.add_argument("--size26-px", type=int, choices=(24, 26), default=24, help="$26 렌더링 픽셀 크기 (기본 24)")
    ap.add_argument("--dx26", type=int, default=None, help="$26 수평 오프셋 재정의 (기본 1)")
    ap.add_argument("--dy26", type=int, default=None, help="$26 수직 오프셋 재정의 (기본: 24px=1, 26px=-1)")
    ap.add_argument("--chars-file", default=None, help="우선 포함할 고유 문자 파일 (UTF-8 텍스트)")
    ap.add_argument("--preset", choices=("poc",), default="poc", help="문자 집합 프리셋 (기본 poc)")
    ap.add_argument("--max-pages-26", type=int, default=3, help="$26 최대 PNG 페이지 수 (기본 3, Map.bin 호환)")
    ap.add_argument("--source-dir", default=None, help="채움 글꼴 폴더 (기본: fonts/source)")
    ap.add_argument("--report", default=None, help="빌드/검증 요약 JSON 저장 경로 (선택)")
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if not os.path.isfile(args.ttf):
        print(f"[오류] TTF 파일을 찾을 수 없습니다: {args.ttf}", file=sys.stderr)
        return 2

    extra_chars, skipped_extra = load_chars_file(args.chars_file)
    orig_18 = load_original_atlas(args.game_dir, 18)
    orig_26 = load_original_atlas(args.game_dir, 26)

    limit_18 = orig_18.per_page  # 1장 고정 (3,136)
    limit_26 = orig_26.per_page * args.max_pages_26  # 기본 3장 (4,563)

    cps_18, dropped_18 = select_codepoints_18(orig_18, extra_chars, limit_18)
    cps_26, dropped_26 = select_codepoints_26(orig_26, extra_chars, limit_26, args.preset)

    dx26 = 1 if args.dx26 is None else args.dx26
    dy26 = (1 if args.size26_px == 24 else -1) if args.dy26 is None else args.dy26

    built_18, stats_18 = build_atlas(
        orig=orig_18,
        codepoints=cps_18,
        ttf_path=args.ttf,
        render_px=18,
        dx=1,
        dy=-1,
    )
    built_26, stats_26 = build_atlas(
        orig=orig_26,
        codepoints=cps_26,
        ttf_path=args.ttf,
        render_px=args.size26_px,
        dx=dx26,
        dy=dy26,
    )

    files_18 = save_atlas(built_18, args.out_dir, 18)
    files_26 = save_atlas(built_26, args.out_dir, 26)

    import pixel_fill  # 저장소에서만 써요(배포본에는 없어요)

    pixel_fill.fill_dir(Path(args.out_dir), Path(args.source_dir) if args.source_dir else pixel_fill.ROOT / "fonts" / "source", Path(args.ttf))
    files_18, files_26 = ([(n, os.path.getsize(os.path.join(args.out_dir, n))) for n, _ in f] for f in (files_18, files_26))

    ver_18 = verify_atlas(args.out_dir, 18, orig_18.cols, orig_18.rows, orig_18.cell_w, orig_18.cell_h)
    ver_26 = verify_atlas(args.out_dir, 26, orig_26.cols, orig_26.rows, orig_26.cell_w, orig_26.cell_h)

    # 원작 한자 보존 수 및 전체 크기 집계
    cjk_26 = sum(1 for cp in cps_26 if is_cjk_unified(cp))
    summary = {
        "preset": args.preset,
        "size26_px": args.size26_px,
        "offset26": [dx26, dy26],
        "extra_chars_input": len(extra_chars),
        "extra_chars_skipped_non_bmp_or_ctrl": skipped_extra,
        "font18": {
            "limit": limit_18,
            "dropped_extra": dropped_18,
            "stats": stats_18,
            "files": [{"name": n, "bytes": b} for n, b in files_18],
            "total_bytes": sum(b for _, b in files_18),
            "verify": ver_18,
        },
        "font26": {
            "limit": limit_26,
            "dropped_extra": dropped_26,
            "cjk_count": cjk_26,
            "stats": stats_26,
            "files": [{"name": n, "bytes": b} for n, b in files_26],
            "total_bytes": sum(b for _, b in files_26),
            "verify": ver_26,
        },
        "all_total_bytes": sum(b for _, b in files_18) + sum(b for _, b in files_26),
    }

    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not (ver_18["ok"] and ver_26["ok"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
