#!/usr/bin/env python3
"""게임 안 [모드 설정] 에서 고르는 글꼴 묶음을 미리 구워요 (`mods/assets/fonts/<이름표>/`).

  python -B tools/bake_fonts.py --fetch            # 공개 글꼴을 공식 저장소에서 받아 fonts/source/ 에 둬요
  python -B tools/bake_fonts.py                    # 전부 굽기
  python -B tools/bake_fonts.py --only jua gaegu   # 몇 벌만
  python -B tools/bake_fonts.py --check            # 구운 것이 지금 한패의 글자 목록 · 폭과 맞는지 보기

약속
  - 글자 목록과 글자 폭은 한패 도트 글꼴(`fonts/built-size24`)과 똑같아요. 그래서 줄바꿈이 안 바뀌어요.
  - 다시 나눠 줘도 되는 글꼴(SIL OFL 1.1)만 써요. 없는 글자는 다른 공개 글꼴로 메우고, 원작 글꼴 그림은 열지 않아요.
  - 빈 글자가 하나라도 있으면 멈춰요. 검사를 다 통과한 뒤에만 옛 묶음을 갈아 끼워요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import io
import json
import math
import os
import shutil
import struct
import tempfile
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_font as bf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "mods" / "assets" / "fonts"
PREVIEW_DIR = ROOT / "mods" / "assets" / "preview"
LICENSE_DIR = ROOT / "fonts" / "licenses"
MANIFEST = FONTS_DIR / "fonts.json"
BAKE_VERSION = 1

GF = "https://raw.githubusercontent.com/google/fonts/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl"
FREESENTATION = "https://raw.githubusercontent.com/Freesentation/freesentation/98f6b841fca55a23fbb0f9eb91acda0e16a676ea"

SIZES = ("normal", "large")
WEIGHTS = ("regular", "bold")
# 한글 자모가 차지할 넓이(칸 안 px). 큰 글자는 26칸에서 외곽선 1px 만 남기고 가득 채워요
INK_BOX = {(26, "normal"): 21.0, (26, "large"): 24.0, (18, "normal"): 14.5, (18, "large"): 16.5}
MARGIN = {26: 1, 18: 0}
SHARED = "shared"  # 여러 글꼴이 같이 쓰는 장을 두는 폴더
SHARED_PAGE = 2  # 26칸의 셋째 장(0부터 세요)
SUPER = 4  # 획을 굵게 하거나 폭을 줄일 때는 4배로 그려서 줄여요
BLANK_OK = frozenset({0x20, 0xA0, 0x3000, 0xFE0E, 0xFE0F})
SAMPLE = "어두운 밤길 12시!"
# 이모티콘 얼굴에 쓰는 기호예요. 공개 글꼴에는 아주 작거나 가늘게 들어 있어서, 원작처럼 보이는 크기의 닮은 글자로 그려요
LOOKALIKE = {0x02C2: ord("<"), 0x02C3: ord(">"), 0x02C5: ord("v"), 0x22C6: ord("★"), 0x2299: ord("◉")}
LOOKALIKE_SIZE = {0x22C6: 12}  # 작은 별은 폭이 넓은 자리에서도 ★ 의 12/20 크기예요. 나머지는 20(그대로)


@dataclass(frozen=True)
class Src:
    """글꼴 파일 하나. `url` 끝에 `#안쪽 이름` 이 있으면 ZIP 에서 꺼내요."""

    url: str
    sha256: str
    wght: int | None = None
    bolder: float = 0.0  # 굵은 판이 없는 글꼴을 양옆으로 이만큼(px) 굵혀요
    fit_pct: int = 95  # 한글 가운데 이만큼이 칸에 다 들어가게 크기를 골라요. 나머지는 조금 눌러요


@dataclass(frozen=True)
class Font:
    id: str
    label: str
    group: str
    regular: Src
    bold: Src
    license_url: str
    fill: str = "sans"  # 빠진 한자 · 기호를 메울 때 어울리는 쪽
    skip: str = ""  # 글자 모양이 뜻과 달라서 메움 글꼴에서 가져올 글자


def _gf(path: str) -> str:
    return f"{GF}/{path.replace('[', '%5B').replace(']', '%5D').replace(',', '%2C')}"


SHA = json.loads((Path(__file__).with_name("bake_fonts.sha256.json")).read_text(encoding="utf-8")) if Path(
    __file__).with_name("bake_fonts.sha256.json").is_file() else {}


def _src(url: str, **k) -> Src:
    return Src(url, SHA.get(url, ""), **k)


_NSK = _gf("notosanskr/NotoSansKR[wght].ttf")
_NSR = _gf("notoserifkr/NotoSerifKR[wght].ttf")
_FREE = f"{FREESENTATION}/FreesentationVF-2.001.zip#FreesentationVF.ttf"
_DODUM = _gf("gowundodum/GowunDodum-Regular.ttf")
_JUA = _gf("jua/Jua-Regular.ttf")
_GAMJA = _gf("gamjaflower/GamjaFlower-Regular.ttf")

FONTS: tuple[Font, ...] = (
    Font("notosans", "Noto Sans KR", "고딕", _src(_NSK, wght=450), _src(_NSK, wght=700), _gf("notosanskr/OFL.txt")),
    Font("presentation", "프리젠테이션", "고딕", _src(_FREE, wght=450), _src(_FREE, wght=700), f"{FREESENTATION}/OFL%20license.txt"),
    Font("notoserif", "Noto Serif KR", "명조", _src(_NSR, wght=500), _src(_NSR, wght=800), _gf("notoserifkr/OFL.txt"), "serif"),
    Font("gowunbatang", "고운바탕", "명조", _src(_gf("gowunbatang/GowunBatang-Regular.ttf")),
         _src(_gf("gowunbatang/GowunBatang-Bold.ttf")), _gf("gowunbatang/OFL.txt"), "serif"),
    Font("gowundodum", "고운돋움", "둥근", _src(_DODUM), _src(_DODUM, bolder=0.35), _gf("gowundodum/OFL.txt")),
    Font("jua", "주아", "둥근", _src(_JUA), _src(_JUA, bolder=0.25), _gf("jua/OFL.txt"), skip="“”"),
    Font("gaegu", "개구", "손글씨", _src(_gf("gaegu/Gaegu-Regular.ttf"), bolder=0.2, fit_pct=70), _src(_gf("gaegu/Gaegu-Bold.ttf"), fit_pct=70), _gf("gaegu/OFL.txt")),
    Font("gamjaflower", "감자꽃", "손글씨", _src(_GAMJA, fit_pct=70), _src(_GAMJA, bolder=0.35, fit_pct=70), _gf("gamjaflower/OFL.txt")),
)

# 메움 글꼴. 앞에서부터 찾아요. {kr} 은 고딕/명조에 맞는 한국어 본문 글꼴이에요
_FILL_KR = {"sans": (_NSK, _gf("notosanssc/NotoSansSC[wght].ttf")), "serif": (_NSR, _gf("notoserifsc/NotoSerifSC[wght].ttf"))}
_FILL_REST = tuple(_gf(p) for p in (
    "notosans/NotoSans[wdth,wght].ttf",
    "notosansmath/NotoSansMath-Regular.ttf",
    "notosanssymbols/NotoSansSymbols[wght].ttf",
    "notosanssymbols2/NotoSansSymbols2-Regular.ttf",
    "notosansarmenian/NotoSansArmenian[wdth,wght].ttf",
    "notosansarabic/NotoSansArabic[wdth,wght].ttf",
    "notosansbengali/NotoSansBengali[wdth,wght].ttf",
    "notosansgurmukhi/NotoSansGurmukhi[wdth,wght].ttf",
    "notosansoriya/NotoSansOriya[wdth,wght].ttf",
    "notosanstelugu/NotoSansTelugu[wdth,wght].ttf",
    "notosansthai/NotoSansThai[wdth,wght].ttf",
    "notosanslao/NotoSansLao[wdth,wght].ttf",
    "notoseriftibetan/NotoSerifTibetan[wght].ttf",
    "notosanscanadianaboriginal/NotoSansCanadianAboriginal[wght].ttf",
    "notosansyi/NotoSansYi-Regular.ttf",
))


def _all_urls() -> list[str]:
    urls: list[str] = []
    for f in FONTS:
        urls += [f.regular.url, f.bold.url, f.license_url]
    for pair in _FILL_KR.values():
        for u in pair:
            urls += [u, u.rsplit("/", 1)[0] + "/OFL.txt"]
    for u in _FILL_REST:
        urls += [u, u.rsplit("/", 1)[0] + "/OFL.txt"]
    return list(dict.fromkeys(urls))


def source_path(source_dir: Path, url: str) -> Path:
    base = url.split("#", 1)[0]
    name = base.rsplit("/", 1)[-1].replace("%5B", "-").replace("%5D", "").replace("%2C", "-").replace("%20", "-")
    return source_dir / "bake" / f"{hashlib.sha256(base.encode()).hexdigest()[:10]}-{name}"


def fetch(source_dir: Path, pin: bool = False) -> None:
    pins = dict(SHA)
    for url in _all_urls():
        base, dst = url.split("#", 1)[0], source_path(source_dir, url)
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(base, headers={"User-Agent": "font-bake"}), timeout=180) as r:
                data = r.read()
            tmp = dst.with_suffix(".part")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
            print(f"  받음 {len(data) / 1e6:6.2f}MB {dst.name}")
        got = hashlib.sha256(dst.read_bytes()).hexdigest()
        if pin:
            pins[url] = got
        elif pins.get(url) != got:
            raise SystemExit(f"받은 파일의 지문이 달라요: {dst.name}")
    if pin:
        Path(__file__).with_name("bake_fonts.sha256.json").write_text(
            json.dumps({u: pins[u] for u in _all_urls()}, indent=1) + "\n", encoding="utf-8", newline="\n")


class Face:
    """한 글꼴 · 한 굵기. 크기는 한글이 칸 안에서 차지할 넓이에 맞춰 스스로 골라요."""

    def __init__(self, source_dir: Path, src: Src, skip: str = ""):
        path = source_path(source_dir, src.url)
        if not path.is_file():
            raise SystemExit(f"글꼴 파일이 없어요. 먼저 --fetch 를 돌려 주세요: {path.name}")
        data = path.read_bytes()
        if src.sha256 and hashlib.sha256(data).hexdigest() != src.sha256:
            raise SystemExit(f"글꼴 파일의 지문이 달라요: {path.name}")
        if "#" in src.url:
            data = zipfile.ZipFile(io.BytesIO(data)).read(src.url.split("#", 1)[1])
        self.data, self.src, self.name = data, src, path.name
        with TTFont(io.BytesIO(data), lazy=True) as tt:
            self.cmap = frozenset(tt.getBestCmap() or {}) - frozenset(map(ord, skip))
        self.cjk = 0xAC00 in self.cmap or 0x56FD in self.cmap
        self.like: Face = self  # 한글도 한자도 없는 글꼴은 함께 쓰는 본문 글꼴의 크기와 밑선을 따라요

    @lru_cache(maxsize=None)
    def pil(self, px: float) -> ImageFont.FreeTypeFont:
        font = ImageFont.truetype(io.BytesIO(self.data), px, layout_engine=ImageFont.Layout.BASIC)
        if self.src.wght:
            axes = font.get_variation_axes()
            names = [str(a.get("name", b"")).lower() for a in axes]
            font.set_variation_by_axes([
                min(max(self.src.wght, a["minimum"]), a["maximum"]) if "weight" in n else a["default"]
                for a, n in zip(axes, names)])
        return font

    def draw(self, ch: str, px: float, scale: int = 1) -> tuple[np.ndarray, int, int] | None:
        """글자 하나를 그려 (잉크만 남긴 그림, 왼쪽, 위) 를 돌려줘요. 원점은 글줄 밑선의 왼쪽이에요."""
        font = self.pil(px * scale)
        stroke = self.src.bolder * scale
        pad = int(px * scale * 2) + 8
        im = Image.new("L", (pad * 2, pad * 2), 0)
        ImageDraw.Draw(im).text((pad, pad), ch, font=font, fill=255, stroke_width=stroke, anchor="ls")
        box = im.getbbox()
        return (np.asarray(im.crop(box)), box[0] - pad, box[1] - pad) if box else None

    @lru_cache(maxsize=None)
    def fit(self, target: float) -> tuple[float, float, float]:
        """한글 백 자 가운데 fit_pct 번째로 큰 글자가 target 에 들어가는 크기와, 그때 잉크의 가운데를 돌려줘요."""
        if not self.cjk:
            return self.like.fit(target)
        probe = [chr(c) for c in bf.get_ksx1001_hangul()[::23]] if 0xAC00 in self.cmap else list("国中永东圆")
        boxes = np.array([(d[1], d[2], d[1] + d[0].shape[1], d[2] + d[0].shape[0])
                          for d in (self.draw(c, 20.0, SUPER) for c in probe) if d], dtype=float) / SUPER
        size = max(np.percentile(boxes[:, 2] - boxes[:, 0], self.src.fit_pct), np.percentile(boxes[:, 3] - boxes[:, 1], self.src.fit_pct))
        px = math.floor(20.0 * target / size * 4) / 4
        k = px / 20.0
        mid = lambda a, b: float((np.percentile(boxes[:, a], 5) + np.percentile(boxes[:, b], 95)) / 2 * k)  # noqa: E731
        return px, mid(0, 2), mid(1, 3)


def _place(face: Face, cp: int, cell: int, adv: int, fit: tuple[float, float, float]) -> tuple[np.ndarray, bool]:
    """글자 하나를 칸에 놓아요. 넘치면 넘친 쪽만 줄여요(잘라 내지 않아요)."""
    px, mid_x, mid_y = fit
    ch, m = chr(cp), MARGIN[cell]
    out = np.zeros((cell, cell), dtype=np.uint8)
    got = face.draw(ch, px, SUPER if face.src.bolder else 1)
    if got is None:
        return out, False
    ink, x, y = got
    if face.src.bolder:
        # 4배로 그린 것을 칸 눈금에 맞춰 줄여요
        x0, y0 = math.floor(x / SUPER), math.floor(y / SUPER)
        w, h = math.ceil((x + ink.shape[1]) / SUPER) - x0, math.ceil((y + ink.shape[0]) / SUPER) - y0
        big = np.zeros((h * SUPER, w * SUPER), dtype=np.uint8)
        big[y - y0 * SUPER:y - y0 * SUPER + ink.shape[0], x - x0 * SUPER:x - x0 * SUPER + ink.shape[1]] = ink
        ink, x, y = np.asarray(Image.fromarray(big).resize((w, h), Image.Resampling.BOX)), x0, y0
    full = adv >= cell
    max_w, max_h = (cell - 2 * m) if full else max(2, adv - 1), cell - 2 * m
    h, w = ink.shape
    squeezed = w > max_w or h > max_h
    if squeezed:
        big = face.draw(ch, px, SUPER)
        w, h = min(w, max_w), min(h, max_h)
        ink = np.asarray(Image.fromarray(big[0]).resize((w, h), Image.Resampling.BOX if min(big[0].shape) >= SUPER else Image.Resampling.LANCZOS))
    left = round((cell - 1) / 2 + 0.5 - mid_x) + x if full and face.cjk else (adv - w) // 2
    top = round((cell - 1) / 2 + 0.5 - mid_y) + y
    left = min(max(left, m if full else 0), (cell - m if full else adv) - w)
    top = min(max(top, m), cell - m - h)
    out[top:top + h, left:left + w] = ink
    # 16단계로 줄이면 눈에는 같고 파일은 절반이 돼요. 0 과 255 는 그대로예요
    return (np.rint(out / 17).astype(np.uint8) * 17), squeezed


def place_whole(face: Face, cp: int, cell: int, adv: int, fit: tuple[float, float, float], size: int = 20) -> np.ndarray:
    """폭이 좁은 자리에서도 한쪽으로 누르지 않고 모양 그대로 작게 그려요."""
    for k in range(size, 6, -1):
        glyph, squeezed = _place(face, cp, cell, adv, tuple(v * k / 20 for v in fit))
        if not squeezed:
            break
    return glyph


def png_bytes(alpha: np.ndarray) -> bytes:
    """검정 + 투명도 16단계짜리 색표 PNG. 원작 그림 천여 장이 쓰는 꼴이고, RGBA 로 풀면 원작 글꼴 그림과 같아요."""
    h, w = alpha.shape
    body = np.insert(alpha // 17, 0, 0, axis=1).astype(np.uint8).tobytes()
    packer = zlib.compressobj(9, zlib.DEFLATED, 15, 9, zlib.Z_FILTERED)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", bytes(48)) + chunk(b"tRNS", bytes(i * 17 for i in range(16)))
            + chunk(b"IDAT", packer.compress(body) + packer.flush()) + chunk(b"IEND", b""))


@dataclass
class Baked:
    files: dict[str, bytes] = field(default_factory=dict)
    alphas: dict[int, np.ndarray] = field(default_factory=dict)
    stats: dict = field(default_factory=dict)


def variant_dir(weight: str, size: str) -> str:
    return weight if size == "normal" else f"{weight}-large"


def layout(source_dir: Path, base: dict[int, bf.XfiAtlas]) -> dict[int, bf.XfiAtlas]:
    """글자 자리. 26칸의 셋째 장은 글꼴마다 어차피 메우는 한자 · 기호로 채워서 여러 글꼴이 같이 써요."""
    covers = [Face(source_dir, getattr(f, "regular"), f.skip).cmap for f in FONTS]
    out = {}
    for cell, atlas in base.items():
        recs = list(atlas.records)
        if cell == 26:
            first = recs[0].codepoint  # 엔진이 첫 글자를 견본으로 써서 맨 앞은 그대로 둬요
            hangul = set(bf.get_ksx1001_hangul())
            recs.sort(key=lambda r: (r.codepoint != first, r.codepoint not in hangul and r.codepoint > 0x7F,
                                     -sum(r.codepoint in c for c in covers), r.codepoint))
        out[cell] = bf.XfiAtlas(atlas.cols, atlas.rows, cell, cell,
                                [bf.XfiRecord(i, r.w, r.h, r.codepoint) for i, r in enumerate(recs)], atlas.pages)
    return out


def bake_variant(faces: list[Face], base: dict[int, bf.XfiAtlas], size: str) -> Baked:
    """한 벌(굵기 하나 · 크기 하나)을 구워요. 셋째 장(함께 쓰는 장)은 첫 글꼴을 빼고 메움 글꼴로만 그려요."""
    out = Baked()
    for cell, atlas in base.items():
        per_page = atlas.per_page
        pages = [np.zeros((p.shape[0], p.shape[1]), dtype=np.uint8) for p in atlas.pages]
        target = INK_BOX[(cell, size)]
        own = squeezed = 0
        filled: dict[str, int] = {}
        empty: list[str] = []
        for r in atlas.records:
            page, rest = divmod(r.idx, per_page)
            glyph = None
            for face in faces[1:] if page == SHARED_PAGE else faces:
                like = LOOKALIKE.get(r.codepoint)
                if (like or r.codepoint) not in face.cmap:
                    continue
                if like:
                    glyph, tight = place_whole(face, like, cell, r.w, face.fit(target), LOOKALIKE_SIZE.get(r.codepoint, 20)), False
                else:
                    glyph, tight = _place(face, r.codepoint, cell, r.w, face.fit(target))
                if glyph.any() or r.codepoint in BLANK_OK:  # 이름만 있고 빈 글자를 주는 글꼴이 있어요
                    break
            if glyph is None or not glyph.any():
                if r.codepoint not in BLANK_OK:
                    empty.append(f"U+{r.codepoint:04X}")
                continue
            if face is faces[0]:
                own += 1
                squeezed += tight and 0xAC00 <= r.codepoint <= 0xD7A3
            else:
                filled[face.name] = filled.get(face.name, 0) + 1
            y, x = rest // atlas.cols * cell, rest % atlas.cols * cell
            pages[page][y:y + cell, x:x + cell] = glyph
        if empty:
            raise SystemExit(f"빈 글자가 {len(empty)}개라 멈췄어요: {' '.join(empty[:20])}")
        for i, page in enumerate(pages, 1):
            out.files[f"{cell}-{i}.png"] = png_bytes(page)
        out.alphas[cell] = np.vstack(pages)
        out.stats[str(cell)] = {
            "px": faces[0].fit(target)[0], "glyphs": len(atlas.records), "own": own, "filled": sum(filled.values()),
            "filled_from": dict(sorted(filled.items(), key=lambda kv: -kv[1])), "squeezed_hangul": squeezed,
        }
    return out


def text_image(alpha: np.ndarray, atlas: bf.XfiAtlas, text: str, spacing: int = 0) -> np.ndarray:
    by_cp = {r.codepoint: r for r in atlas.records}
    recs = [by_cp[ord(c)] for c in text]
    cell = atlas.cell_w
    out = np.zeros((cell, sum(r.w + spacing for r in recs) + cell), dtype=np.uint8)
    x = 0
    for r in recs:
        y0, x0 = r.idx // atlas.cols * cell, r.idx % atlas.cols * cell
        out[:, x:x + cell] = np.maximum(out[:, x:x + cell], alpha[y0:y0 + cell, x0:x0 + cell])
        x += r.w + spacing
    return out[:, :x]


def preview_png(alpha: np.ndarray, atlas: bf.XfiAtlas) -> bytes:
    a = text_image(alpha, atlas, SAMPLE)
    rgba = np.zeros((*a.shape, 4), dtype=np.uint8)
    rgba[:, :, :3] = (232, 226, 220)
    rgba[:, :, 3] = a
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def load_base(base_dir: Path) -> dict[int, bf.XfiAtlas]:
    return {cell: bf.load_built_atlas(str(base_dir), cell) for cell in (26, 18)}


def _license_text(source_dir: Path, license_url: str, fill_urls: list[str]) -> str:
    def read(url: str) -> str:
        return source_path(source_dir, url).read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()

    own = read(license_url)
    if "SIL OPEN FONT LICENSE" not in own.upper():
        raise SystemExit(f"허가 글이 OFL 이 아니에요: {license_url}")
    heads = []
    for url in fill_urls:
        text = read(url.rsplit("/", 1)[0] + "/OFL.txt")
        head = " ".join(line.strip() for line in text.split("This Font Software")[0].splitlines() if line.strip())
        heads.append(f"- {url.rsplit('/', 1)[-1].replace('%5B', '[').replace('%5D', ']').replace('%2C', ',')}: {head}")
    return (own + "\n\n" + "-" * 59 + "\nThis bitmap font is a Modified Version: glyphs were rasterized into fixed cells, and characters missing\n"
            "from the font above were filled in from the fonts below. All of them are licensed under the\n"
            "SIL Open Font License, Version 1.1 (full text above).\n\n" + "\n".join(heads) + "\n")


def _replace_dir(stage: Path, dst: Path) -> None:
    if dst.is_symlink() or (hasattr(dst, "is_junction") and dst.is_junction()) or not any(stage.iterdir()):
        raise ValueError("빈 글꼴이나 바로 가기로 기존 글꼴을 바꾸지 않아요.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    # 복사가 다 끝날 때까지 현재 글꼴을 건드리지 않아요. 복구까지 막히면 이전 사본을 남겨요.
    folder = Path(tempfile.mkdtemp(prefix=f".{dst.name}.", dir=dst.parent))
    new, old = folder / "new", folder / "old"
    committed = False
    try:
        shutil.copytree(stage, new)
        try:
            if dst.exists():
                dst.rename(old)
            new.rename(dst)
            committed = True
        except BaseException:
            if old.exists() and not dst.exists():
                old.rename(dst)
            raise
    finally:
        if committed or not old.exists():
            shutil.rmtree(folder, ignore_errors=True)
        else:
            print(f"이전 글꼴 사본을 보관했어요. {old}", file=sys.stderr)


def bake(source_dir: Path, base_dir: Path, only: list[str] | None) -> dict:
    pixel = load_base(base_dir)
    base = layout(source_dir, pixel)
    xfis = {f"{c}.xfi": bf.serialize_xfi(a.cols, a.rows, c, c, a.records) for c, a in base.items()}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.is_file() else {}
    entries = {e["id"]: e for e in manifest.get("fonts", [])}
    if only:
        for name, raw in xfis.items():
            common = FONTS_DIR / SHARED / name
            if not common.is_file() or common.read_bytes() != raw:
                raise SystemExit("공통 글자 순서나 폭이 달라요. --only 없이 전체 글꼴을 다시 구워 주세요.")
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    (PREVIEW_DIR / "font-pixel.png").write_bytes(preview_png(np.vstack([p[:, :, 3] for p in pixel[26].pages]), pixel[26]))

    shared: dict[str, bytes] = {}  # 함께 쓰는 장. 글꼴마다 똑같이 나와야 해요
    shared_used: set[str] = set()

    def store(font_id: str, label: str, group: str, source: str, files: dict[str, bytes], text: str, variants: dict) -> None:
        with tempfile.TemporaryDirectory(prefix="bake_", dir=source_dir) as tmp:
            for name, data in {**xfis, **files, "LICENSE.txt": text.encode("utf-8")}.items():
                fp = Path(tmp) / font_id / name
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)
            _replace_dir(Path(tmp) / font_id, FONTS_DIR / font_id)
        hashes = {n: hashlib.sha256(d).hexdigest() for n, d in sorted({**xfis, **files}.items())}
        total = sum(len(d) for d in (*xfis.values(), *files.values()))
        entries[font_id] = {"id": font_id, "label": label, "group": group, "license": "OFL-1.1", "source": source,
                            "bytes": total, "variants": variants, "sha256": hashes}
        print(f"  {label}: {total / 1e6:.2f}MB")

    for font in FONTS:
        if only and font.id not in only:
            continue
        kr = _FILL_KR[font.fill]
        used: set[str] = set()
        files: dict[str, bytes] = {}
        variants, previews = {}, {}
        for weight in WEIGHTS:
            fills = [_src(u, wght=(700 if weight == "bold" else 450) if "wght" in u else None) for u in (*kr, *_FILL_REST)]
            faces = [Face(source_dir, getattr(font, weight), font.skip), *(Face(source_dir, s) for s in fills)]
            for face in faces[1:]:
                face.like = faces[1]
            for size in SIZES:
                baked = bake_variant(faces, base, size)
                name = variant_dir(weight, size)
                page = f"26-{SHARED_PAGE + 1}.png"
                common = f"{font.fill}/{name}/{page}"
                if shared.setdefault(common, baked.files[page]) != baked.files[page]:
                    raise SystemExit(f"함께 쓰는 장이 글꼴마다 달라요: {font.id} {common}")
                files.update({f"{name}/{fn}": d for fn, d in baked.files.items() if fn != page})
                previews[f"font-{font.id}-{name}.png"] = preview_png(baked.alphas[26], base[26])
                variants[name] = baked.stats
                names = set(baked.stats["26"]["filled_from"]) | set(baked.stats["18"]["filled_from"])
                used |= {src.url for src, f in zip(fills, faces[1:]) if f.name in names}
        shared_used |= used
        text = _license_text(source_dir, font.license_url, [u for u in (*kr, *_FILL_REST) if u in used])
        store(font.id, font.label, font.group, font.regular.url, files, text, variants)
        for name, data in previews.items():
            (PREVIEW_DIR / name).write_bytes(data)
        (LICENSE_DIR / font.id).mkdir(parents=True, exist_ok=True)
        (LICENSE_DIR / font.id / "OFL.txt").write_text(text, encoding="utf-8", newline="\n")
    if not only:
        order = [*_FILL_KR["sans"], *_FILL_KR["serif"], *_FILL_REST]
        text = _license_text(source_dir, _gf("notosanskr/OFL.txt"), [u for u in order if u in shared_used])
        store(SHARED, "함께 쓰는 한자 · 기호", "공용", _NSK, shared, text, {})
    manifest = {"bake_version": BAKE_VERSION, "fonts": [entries[i] for i in (*(f.id for f in FONTS), SHARED) if i in entries]}
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest


def check(base_dir: Path) -> list[str]:
    """배포 전에 봐요. 한패의 글자 목록이 늘었는데 글꼴을 다시 안 구웠으면 여기서 걸려요."""
    if not MANIFEST.is_file():
        return ["구운 글꼴이 없어요"]
    problems = []
    want = {c: {r.codepoint: r.w for r in a.records} for c, a in load_base(base_dir).items()}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if [e["id"] for e in manifest["fonts"]] != [*(f.id for f in FONTS), SHARED]:
        problems.append("안 구운 글꼴이 있어요")
    for e in manifest["fonts"]:
        root = FONTS_DIR / e["id"]
        have = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        if "LICENSE.txt" not in have:
            problems.append(f"{e['id']}: 허가 글이 없어요")
        if have - {"LICENSE.txt"} != set(e["sha256"]):
            problems.append(f"{e['id']}: 파일이 모자라거나 남아요")
            continue
        problems += [f"{e['id']}/{n}: 지문이 달라요" for n, h in e["sha256"].items()
                     if hashlib.sha256((root / n).read_bytes()).hexdigest() != h]
        for cell, glyphs in want.items():
            recs = bf.parse_xfi_bytes((root / f"{cell}.xfi").read_bytes())[4]
            if {r.codepoint: r.w for r in recs} != glyphs:
                problems.append(f"{e['id']}: 한패의 글자 목록이나 폭이 바뀌었어요({cell}칸). 글꼴을 다시 구워 주세요")
    return problems


SHEET_LINES = ("늦은 밤, 복도 끝에서 발소리가 들렸어요.", "“거기 누구세요?” 12시 34분… 뺄쐐 A·b")
SHEET_SMALL = "저장 03 · 오늘 밤 11:58 뺄쐐"


def load_alpha(font_id: str, variant: str, fill: str, cell: int, count: int) -> np.ndarray:
    def page(i: int) -> Path:
        if cell == 26 and i == SHARED_PAGE + 1:
            return FONTS_DIR / SHARED / fill / variant / f"26-{i}.png"
        return FONTS_DIR / font_id / variant / f"{cell}-{i}.png"
    return np.vstack([np.asarray(Image.open(page(i)).convert("RGBA"))[:, :, 3] for i in range(1, count + 1)])


def _on_dialog(alpha: np.ndarray, outline: bool) -> Image.Image:
    """게임의 글자 셰이더(표준 외곽선)를 흉내 내 대사 창 색 위에 얹어요."""
    a = np.pad(alpha, 2).astype(float) / 255
    edge = np.max([np.roll(a, (dy, dx), (0, 1)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)], axis=0) if outline else a
    cover = a + (1 - a) * edge * 0.88 * outline
    ink = np.divide(a, cover, out=np.ones_like(a), where=cover > 0)[..., None] * np.array([232, 226, 220.0])
    rgb = np.array([0x3a, 0x0a, 0x0c]) * (1 - cover[..., None]) + ink * cover[..., None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))


def sheet(base_dir: Path, out: Path) -> None:
    """글꼴 견본표. 저장소에 넣은 파일을 그대로 읽어 그려요(구운 결과의 눈 검사)."""
    pixel = load_base(base_dir)
    rows: list[tuple[str, dict[int, bf.XfiAtlas], dict[int, np.ndarray]]] = [
        ("도트(처음 값)", pixel, {c: np.vstack([p[:, :, 3] for p in a.pages]) for c, a in pixel.items()})]
    for f in FONTS:
        atlas = {c: bf.XfiAtlas(*bf.parse_xfi_bytes((FONTS_DIR / f.id / f"{c}.xfi").read_bytes()), []) for c in (26, 18)}
        for size in SIZES:
            for weight in WEIGHTS:
                v = variant_dir(weight, size)
                text = f"{f.label} · {'굵게' if weight == 'bold' else '보통'} · {'크게' if size == 'large' else '보통 크기'}"
                rows.append((text, atlas, {26: load_alpha(f.id, v, f.fill, 26, 3), 18: load_alpha(f.id, v, f.fill, 18, 1)}))
    label = Face(ROOT / "fonts" / "source", _src(_NSK, wght=500)).pil(15)
    w, h = 660, 112
    cols = 2
    im = Image.new("RGB", (w * cols, h * math.ceil((len(rows) + 1) / cols)), (0x3a, 0x0a, 0x0c))
    draw = ImageDraw.Draw(im)
    for i, (text, atlas, alpha) in enumerate(rows):
        i += i > 0  # 첫 줄은 도트만
        x, y = i % cols * w + 14, i // cols * h + 6
        draw.text((x, y), text, font=label, fill=(240, 138, 128))
        for k, line in enumerate(SHEET_LINES):
            im.paste(_on_dialog(text_image(alpha[26], atlas[26], line), True), (x, y + 20 + k * 32))
        im.paste(_on_dialog(text_image(alpha[18], atlas[18], SHEET_SMALL), False), (x + 380, y - 2))
    im.save(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="게임 안에서 고르는 글꼴 묶음 굽기")
    ap.add_argument("--fetch", action="store_true", help="공개 글꼴을 받아 두기만")
    ap.add_argument("--pin", action="store_true", help="받은 파일의 지문을 새로 적기(글꼴 판을 올릴 때만)")
    ap.add_argument("--check", action="store_true", help="굽지 않고 검사만")
    ap.add_argument("--only", nargs="+", choices=[f.id for f in FONTS])
    ap.add_argument("--source-dir", type=Path, default=ROOT / "fonts" / "source")
    ap.add_argument("--base-dir", type=Path, default=ROOT / "fonts" / "built-size24", help="글자 목록 · 폭을 따올 한패 글꼴")
    ap.add_argument("--sheet", type=Path, help="굽지 않고 견본표 그림만 그리기")
    a = ap.parse_args(argv)
    if a.sheet:
        sheet(a.base_dir, a.sheet)
        return 0
    if a.fetch or a.pin:
        fetch(a.source_dir, a.pin)
        return 0
    if not a.check:
        bake(a.source_dir, a.base_dir, a.only)
    problems = check(a.base_dir)
    print("\n".join(problems) or "[OK] 글꼴 묶음이 한패의 글자 목록 · 폭과 맞아요")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
