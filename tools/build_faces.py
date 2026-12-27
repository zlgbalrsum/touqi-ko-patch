#!/usr/bin/env python3
"""게임이 글꼴 파일로 바로 그리는 글꼴 모음(`mods/assets/screen-fonts/faces/`)을 만들어요.

  python -B tools/bake_fonts.py --fetch                     # 공개 글꼴을 공식 저장소에서 받아요(지문을 대조해요)
  python -B tools/build_faces.py --game-dir <게임 폴더>      # 만들기(게임 폴더는 읽기만 해요)
  python -B tools/build_faces.py --check                    # 파일 · 표 · 사용권이 서로 맞고, 번역 글자가 다 있는지 보기

왜 한 파일인가요
  게임은 켤 때 `Asset/config.bin` 에 적힌 글꼴 파일만 읽어요. 앞 글꼴에 없는 글자는 뒤 글꼴로 그리는데,
  글꼴을 골라 달라고 할 방법은 없어요. 그래서 아홉 글꼴의 글자를 아무도 안 쓰는 자리에 나눠 담은 파일 하나를
  이(彝) 문자 글꼴(`msyi.ttf`) 자리에 두고, 게임 안 코드가 글자를 그 자리로 바꿔서 그려요(runtime/44-face.js).

약속
  - 다시 나눠 줘도 되는 글꼴(SIL OFL 1.1)만 담고, 저작권 줄과 전문을 LICENSE.txt 에 함께 둬요.
  - 원래 글꼴 이름(예약 이름 포함)은 파일 속 이름에 안 써요.
  - 글자마다 그 글꼴의 본래 폭이에요. 글꼴끼리는 한글의 높이와 가운데를 조선굴림에 맞춰요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import io
import json
import math
import statistics
import struct
import zipfile
from collections import Counter
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.varLib import instancer

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_fonts as bake  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "mods" / "assets" / "screen-fonts" / "faces"
CHOSUNGU = ROOT / "mods" / "assets" / "screen-fonts" / "chosungu" / "ChosunGu.TTF"
FAMILY = "Touqi Mod Faces"  # mods_link.py 가 이 이름으로 우리 파일인지 알아봐요
VERSION = 1
UPM = 1000
ASCENT, DESCENT = 860, -140  # 조선굴림과 같아야 글줄 높이가 안 움직여요
MIDDLE = 360  # 한글 잉크의 가운데
PROBE_WIDE = 1750  # 자리가 살아 있는지 재 보는 견본 글자의 폭
# 이름표 → (크기 배율, 굵기 축 값, 외곽선을 굵힐 양). 배율은 한글이 조선굴림과 같은 크기로 보이게, 굵힘은 가는 글꼴이 어두운 바탕에서 안 흐리게 해요
LOOK = {
    "notosans": (1.0, 450, 0), "presentation": (1.09, 450, 0), "notoserif": (0.96, 560, 0), "hahmlet": (1.0, 450, 0),
    "gowunbatang": (1.02, None, 16), "gowundodum": (1.04, None, 13), "jua": (1.08, None, 0), "gaegu": (1.14, None, 0), "gamjaflower": (1.15, None, 0),
}
SAMPLE = "가각간한글밤길복도없요를대부분구생유행이올린는을다에서로기사아지고나"
# 글자를 담을 자리. 앞에서부터 써요. 한자 자리는 게임에 나올 일이 드문 것부터예요
RANGES = ((0xE000, 0xF900), (0x3400, 0x4DC0), (0xA000, 0xA4D0), (0xA500, 0xA62C), (0x1200, 0x1380), (0x1400, 0x1680), (0xA6A0, 0xA6F0),
          (0x13A0, 0x1400), (0x3300, 0x3400), (0x2E80, 0x2FE0), (0x4E00, 0xA000))


def _covered(path: Path) -> set[int]:
    with TTFont(path, fontNumber=0, lazy=True) as f:
        return set(f.getBestCmap())


def _dot_letters(font_dir: Path) -> set[int]:
    raw = (font_dir / "Fusion Pixel monospaced$26.xfi").read_bytes()
    return {struct.unpack_from("<H", raw, 20 + 14 * i + 12)[0] for i in range((len(raw) - 20) // 14)}


def _free_slots(game_font: Path, dots: set[int]) -> list[int]:
    """게임의 다른 글꼴에도, 도트 글꼴에도 없는 자리."""
    taken = set(dots) | _covered(CHOSUNGU)
    for name in ("malgun.ttf", "arial.ttf", "segoeui.ttf", "SansSerifCollection.ttf"):  # 목록에서 msyi.ttf 보다 앞이거나 msyh.ttc 자리에 오는 것
        taken |= _covered(game_font / name)
    common = set()
    for a in range(0xB0, 0xF8):
        for b in range(0xA1, 0xFF):
            try:
                common.add(ord(bytes((a, b)).decode("gb2312")))
            except UnicodeDecodeError:
                pass
    free = [c for lo, hi in RANGES for c in range(lo, hi) if c not in taken]
    return [c for c in free if c not in common] + [c for c in free if c in common]


def used_letters() -> Counter:
    """번역 글과 게임 안 화면에 나오는 글자."""
    files = [p for p in (ROOT / "translations").rglob("*") if p.suffix in (".json", ".jsonl") and "input" not in p.parts]
    files += [*(ROOT / "mods" / "ingame" / "runtime").glob("*.js"), *(ROOT / "mods" / "ingame" / "options").glob("*.json")]
    found: Counter = Counter()
    for p in files:
        found.update(map(ord, p.read_text(encoding="utf-8")))
    return found


def _wanted(dots: set[int]) -> tuple[list[int], list[int]]:
    """(꼭 담을 글자, 자리가 남으면 담을 한글 — 흔해 보이는 것부터)."""
    used = used_letters()
    hangul = {c for c in used if 0xAC00 <= c <= 0xD7A3}
    marks = {c for c in used if c > 0x7F and c in dots and not 0xAC00 <= c <= 0xD7A3 and not 0x2E80 <= c <= 0x9FFF and not 0xF900 <= c <= 0xFAFF}
    marks |= set(map(ord, "【】。、·…“”‘’「」『』《》〈〉—–※★☆♥♡♪→←↑↓○●◎×÷°ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣ"))
    must = [*range(0x20, 0x7F), *sorted(marks - bake.BLANK_OK), *sorted(hangul)]
    part = [Counter(), Counter(), Counter()]
    for c, n in used.items():
        if 0xAC00 <= c <= 0xD7A3:
            i = c - 0xAC00
            for k, v in enumerate((i // 588, i // 28 % 21, i % 28)):
                part[k][v] += n
    rest = [c for c in bake.bf.get_ksx1001_hangul() if c not in hangul]
    rest.sort(key=lambda c: (-math.prod(part[k][v] + 1 for k, v in enumerate(((c - 0xAC00) // 588, (c - 0xAC00) // 28 % 21, (c - 0xAC00) % 28))), c))
    return must, rest


def _open(source_dir: Path, src: bake.Src, wght: int | None) -> TTFont:
    path = bake.source_path(source_dir, src.url)
    if not path.is_file():
        raise SystemExit(f"글꼴 파일이 없어요. 먼저 tools/bake_fonts.py --fetch 를 돌려 주세요: {path.name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != src.sha256:
        raise SystemExit(f"글꼴 파일의 지문이 달라요: {path.name}")
    if "#" in src.url:
        data = zipfile.ZipFile(io.BytesIO(data)).read(src.url.split("#", 1)[1])
    font = TTFont(io.BytesIO(data))
    return instancer.instantiateVariableFont(font, {"wght": wght}) if wght else font


def embolden(glyph, amount: float) -> None:
    """외곽선을 바깥으로 amount/2 씩 밀어요(FreeType 의 FT_Outline_Embolden 과 같은 셈)."""
    if glyph.numberOfContours <= 0 or not amount:
        return
    pts, half, out, start = list(glyph.coordinates), amount / 2, [], 0
    area = 0.0
    for end in glyph.endPtsOfContours:
        ring = pts[start:end + 1]
        area += sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
        start = end + 1
    side = 1 if area < 0 else -1  # 트루타입은 바깥 선이 시계 방향이에요
    start = 0
    for end in glyph.endPtsOfContours:
        ring = pts[start:end + 1]
        n = len(ring)
        for i, p in enumerate(ring):
            def step(way: int):
                for k in range(1, n):
                    q = ring[(i + way * k) % n]
                    dx, dy = ((q[0] - p[0]) * way, (q[1] - p[1]) * way)
                    if dx or dy:
                        long = math.hypot(dx, dy)
                        return dx / long, dy / long, long
                return None
            a, b = step(-1), step(1)
            if a is None or b is None:
                out.append(p)
                continue
            dot = a[0] * b[0] + a[1] * b[1] + 1
            if dot <= 0.0625:
                out.append(p)
                continue
            sx, sy = -(a[1] + b[1]) * side, (a[0] + b[0]) * side
            turn = (b[0] * a[1] - b[1] * a[0]) * side
            room = min(a[2], b[2])
            k = half / dot if half * turn <= room * dot else room / turn
            out.append((p[0] + sx * k, p[1] + sy * k))
        start = end + 1
    glyph.coordinates = GlyphCoordinates([(round(x), round(y)) for x, y in out])


def _license_text(source_dir: Path) -> str:
    body, heads = "", []
    for font in bake.FONTS:
        text = bake.source_path(source_dir, font.license_url).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        at = text.index("-----")
        line = next(x for x in text.splitlines() if x.lower().startswith("copyright"))
        heads.append(f"{font.label} ({font.id})\n  {line.strip()}\n  {font.regular.url.split('#')[0]}")
        body = body or text[at:]
    return (
        f"faces.ttf ({FAMILY})\n\n"
        "아래 아홉 글꼴에서 게임이 쓰는 글자만 골라, 비어 있는 유니코드 자리로 옮겨 담은 파일이에요(Modified Version).\n"
        "크기와 높이를 서로 맞췄고, 고운바탕 · 고운돋움은 획을 조금 굵혔어요. 원래 글꼴이 필요하면 아래 주소에서 받아 주세요.\n"
        "This Font Software is a Modified Version. It is licensed under the SIL Open Font License, Version 1.1.\n\n"
        + "\n\n".join(heads) + "\n\n" + body.rstrip() + "\n")


def make(source_dir: Path, game_font: Path, dot_dir: Path) -> dict[str, bytes]:
    dots = _dot_letters(dot_dir)
    slots = _free_slots(game_font, dots)
    must, rest = _wanted(dots)
    fonts = []
    for f in bake.FONTS:
        scale, wght, bolder = LOOK[f.id]
        font = _open(source_dir, f.regular, wght)
        fonts.append((f, font, font.getGlyphSet(), {c: g for c, g in font.getBestCmap().items() if chr(c) not in f.skip}, scale * UPM / font["head"].unitsPerEm, bolder))
    has = lambda cmap, c: c in cmap  # noqa: E731
    need = 1 + sum(has(cmap, c) for _f, _t, _g, cmap, _k, _b in fonts for c in must)
    if need > len(slots):
        raise SystemExit(f"글자를 담을 자리가 모자라요: {need} > {len(slots)}")
    extra = []
    for c in rest:
        need += sum(has(cmap, c) for _f, _t, _g, cmap, _k, _b in fonts)
        if need > len(slots):
            break
        extra.append(c)
    chars = must + extra

    order, glyphs, wide, cmap_out = [".notdef"], {".notdef": TTGlyphPen(None).glyph()}, {".notdef": 500}, {}
    free = iter(slots)

    def add(glyph, advance: int) -> str:
        code, name = next(free), f"g{len(order)}"
        order.append(name)
        glyphs[name], wide[name], cmap_out[code] = glyph, advance, name
        return chr(code)

    pen = TTGlyphPen(None)
    pen.moveTo((100, 0)), pen.lineTo((100, 700)), pen.lineTo((800, 700)), pen.lineTo((800, 0)), pen.closePath()
    probe = add(pen.glyph(), PROBE_WIDE)
    table, spaces, lacking = {}, {}, {}
    for f, _font, shapes, cmap, k, bolder in fonts:
        mids = []
        for ch in SAMPLE:
            bounds = BoundsPen(shapes)
            shapes[cmap[ord(ch)]].draw(bounds)
            mids.append((bounds.bounds[1] + bounds.bounds[3]) / 2 * k)
        lift = round(MIDDLE - statistics.median(mids))
        row = ""
        for c in chars:
            if c not in cmap:
                # 드문 한글과 기호는 Noto Sans KR 의 것을 같이 써요. 거기도 없으면 자리를 안 바꿔요(= 화면 글꼴로 적을 글자)
                row += table["notosans"][len(row)] if "notosans" in table else chr(c)
                continue
            source, record, pen = shapes[cmap[c]], DecomposingRecordingPen(shapes), TTGlyphPen(None)
            source.draw(record)
            record.replay(TransformPen(pen, (k, 0, 0, k, bolder / 2, lift)))
            glyph = pen.glyph()
            embolden(glyph, bolder)
            if c > 0x20 and glyph.numberOfContours == 0:
                raise SystemExit(f"빈 글자가 있어요: {f.id} U+{c:04X}")
            row += add(glyph, round(source.width * k) + (bolder if c > 0x20 else 0))
        table[f.id] = row
        spaces[f.id] = round(shapes[cmap[0x20]].width * k / UPM, 4)
        lacking[f.id] = [chr(c) for c in chars if c not in cmap and row[chars.index(c)] == chr(c)]

    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap_out)
    fb.setupGlyf(glyphs)
    glyf = fb.font["glyf"]
    fb.setupHorizontalMetrics({n: (wide[n], glyf[n].xMin if glyf[n].numberOfContours else 0) for n in order})
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT)
    fb.setupNameTable({"familyName": FAMILY, "styleName": "Regular", "version": f"Version {VERSION}.000",
                       "copyright": "See LICENSE.txt for the copyright notices of the nine source fonts.",
                       "licenseDescription": "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
                       "licenseInfoURL": "https://openfontlicense.org"}, mac=False)
    fb.setupOS2(sTypoAscender=ASCENT, sTypoDescender=DESCENT, usWinAscent=ASCENT, usWinDescent=-DESCENT, fsType=0)
    fb.setupPost(keepGlyphNames=False)
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3880000000  # 다시 만들어도 같은 파일이 되게 해요
    buf = io.BytesIO()
    fb.save(buf)
    data = buf.getvalue()
    info = {"version": VERSION, "sha256": hashlib.sha256(data).hexdigest(), "probe": [probe, PROBE_WIDE / UPM], "chars": "".join(map(chr, chars)),
            "space": spaces, "map": table}
    print(f"글꼴마다 {len(chars)}자(한글 {sum(0xAC00 <= c <= 0xD7A3 for c in chars)}) · 담은 글자 {len(order) - 1} · 남은 자리 {len(slots) - len(order) + 1} · {len(data) / 1e6:.2f}MB")
    for k, v in lacking.items():
        print(f"  {k}: 없는 글자 {len(v)}개 {''.join(v)[:60]}")
    return {"faces.ttf": data, "faces.json": (json.dumps(info, ensure_ascii=False, indent=1) + "\n").encode("utf-8"),
            "LICENSE.txt": _license_text(source_dir).encode("utf-8")}


def check() -> list[str]:
    """만들어 둔 셋이 서로 맞는지 봐요. 게임도 원본 글꼴도 필요 없어요."""
    wrong = []
    data = (OUT / "faces.ttf").read_bytes()
    info = json.loads((OUT / "faces.json").read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        wrong.append("faces.ttf 의 지문이 표와 달라요")
    font = TTFont(io.BytesIO(data))
    cmap, glyf, metrics = font.getBestCmap(), font["glyf"], font["hmtx"]
    if font["name"].getDebugName(1) != FAMILY:
        wrong.append("글꼴 이름이 달라요")
    if metrics[cmap[ord(info["probe"][0])]][0] / UPM != info["probe"][1]:
        wrong.append("견본 글자의 폭이 달라요")
    seen, base = [info["probe"][0]], _covered(CHOSUNGU)
    if set(info["map"]) != set(LOOK) or set(LOOK) != {f.id for f in bake.FONTS}:
        wrong.append("글꼴 목록이 달라요")
    for name, row in info["map"].items():
        if len(row) != len(info["chars"]):
            wrong.append(f"{name}: 표의 길이가 달라요")
        for ch, slot in zip(info["chars"], row):
            if ch == slot:
                if "가" <= ch <= "힣" or ch < "\x7f" and ord(ch) not in base:
                    wrong.append(f"{name}: {ch} 가 없어요")
                continue
            if slot not in info["map"]["notosans"] or name == "notosans":
                seen.append(slot)
            if ch != " " and glyf[cmap[ord(slot)]].numberOfContours == 0:
                wrong.append(f"{name}: {ch} 가 비었어요")
        if abs(metrics[cmap[ord(row[info["chars"].index(" ")])]][0] / UPM - info["space"][name]) > 0.001:
            wrong.append(f"{name}: 빈칸의 폭이 달라요")
    if len(set(seen)) != len(seen) or {ord(c) for c in seen} != set(cmap):
        wrong.append("겹치거나 안 쓰는 자리가 있어요")
    if set(cmap) & base:
        wrong.append("조선굴림에 있는 자리를 썼어요")
    lost = sorted(chr(c) for c in used_letters() if 0xAC00 <= c <= 0xD7A3 and chr(c) not in info["chars"])
    if lost:
        wrong.append(f"번역에 나오는데 안 담은 한글 {len(lost)}자: {''.join(lost)[:40]}")
    text = (OUT / "LICENSE.txt").read_text(encoding="utf-8")
    wrong += [f"사용권 글에 {f.label} 이 없어요" for f in bake.FONTS if f"({f.id})" not in text]
    if "SIL OPEN FONT LICENSE Version 1.1" not in text:
        wrong.append("사용권 전문이 없어요")
    return wrong


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description="게임이 글꼴 파일로 그리는 글꼴 모음 만들기")
    ap.add_argument("--game-dir", type=Path, help="게임 폴더(읽기만 해요)")
    ap.add_argument("--source-dir", type=Path, default=ROOT / "fonts" / "source")
    ap.add_argument("--dot-dir", type=Path, default=ROOT / "fonts" / "built-size24")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if not args.check:
        if not args.game_dir:
            ap.error("--game-dir 를 적어 주세요")
        made = make(args.source_dir, args.game_dir / "Asset" / "font", args.dot_dir)
        OUT.mkdir(parents=True, exist_ok=True)
        for name, data in made.items():
            (OUT / name).write_bytes(data)
    wrong = check()
    print("\n".join(wrong) if wrong else "[ALL PASS] 글꼴 모음이 표 · 사용권 · 번역 글자와 맞아요")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
