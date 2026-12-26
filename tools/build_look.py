"""두칠 색 원본(`mods/look/look.json`)을 바꾼 뒤 한 번 돌려요. 파일로 굳혀 둔 두 곳을 새 색으로 다시 만들어요.

  python -B tools/build_look.py          # docs/head.svg(README 머리 그림) · mods/assets/phone/guide.html
  python -B tools/build_look.py --check  # 바꾸지 않고, 색 원본과 어긋났으면 실패

모드 창과 컴패니언은 켤 때마다 원본을 읽어서 따로 할 일이 없어요. 머리 그림의 글자는 어디서나 같게 보이도록 길(path)로 바꿔 넣어요(fonttools · brotli 필요).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path

import build_phone_guide
from mods_link import write_atomic
from restore import SwapTxn

ROOT = Path(__file__).resolve().parent.parent
HEAD = ROOT / "docs" / "head.svg"

from look import look  # noqa: E402  (build_phone_guide 가 mods 를 길에 넣어요)


def write_outputs(files: dict[Path, bytes]) -> None:
    """재료가 모두 갖춰진 뒤에만 쓰고, 하나라도 실패하면 이번 묶음을 되돌려요."""
    txn = SwapTxn()
    try:
        for fp, raw in files.items():
            previous = fp.with_name(fp.name + txn.SUFFIX)
            if fp.is_symlink() or previous.exists() or previous.is_symlink():
                raise ValueError(f"{fp.name}에 바로 가기나 이전 복구 사본이 있어요. 먼저 확인해 주세요.")
            fp.parent.mkdir(parents=True, exist_ok=True)
            txn.protect(fp)
            write_atomic(fp, raw)
    except BaseException:
        failed = txn.rollback()
        if failed:
            raise RuntimeError(f"복구하지 못한 파일이 있어요. 이전 사본을 확인해 주세요. {', '.join(failed)}")
        raise
    txn.commit()


def _text(words: str, x: float, y: float, size: float, bold: bool, color: str) -> tuple[str, float]:
    """글자를 길로. 자간은 화면과 같은 -.05em 이에요. (그림, 끝나는 x)"""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    font = TTFont(look.LOOK_DIR / f"font-{700 if bold else 400}.woff2")
    glyphs, cmap, k = font.getGlyphSet(), font.getBestCmap(), size / font["head"].unitsPerEm
    pen = SVGPathPen(glyphs, lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
    for ch in words:
        g = glyphs[cmap[ord(ch)]]
        g.draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
        x += g.width * k - size * .05
    return f'<path fill="{color}" d="{pen.getCommands()}"/>', x


def head_svg() -> str:
    c = look.colors(look.source()["default"]["hue"], "day")
    seal = look.SEAL[look.SEAL.index(">") + 1:look.SEAL.rindex("</svg>")]
    seal = seal.replace('class="b"', f'fill="{c["strip-icon"]}"').replace('class="c"', f'fill="none" stroke="{c["strip"]}" stroke-width="2.6" stroke-linejoin="miter"')
    parts = [f'<rect width="720" height="168" rx="11" fill="{c["strip"]}"/>', f'<g transform="translate(32 28) scale(2.9)">{seal}</g>',
             _text("두칠 한국어 패치", 120, 62, 36, True, c["strip-text"])[0],
             _text("Steam 게임 「두칠」을 한국어로 · 비공식", 120, 90, 18, False, c["strip-muted"])[0]]
    x = 32.0
    for words in ("본편 + DLC", "글 53,285줄", "그림 955장", "스킨 6 · 편의 · 컴패니언"):
        drawn, end = _text(words, x + 12, 137, 16, True, c["strip-text"])
        parts.append(f'<rect x="{x:.0f}" y="117" width="{end - x + 13:.0f}" height="30" rx="8" fill="{c["strip-text"]}" fill-opacity=".14"/>{drawn}')
        x = end + 13 + 8
    parts.append(f'<path d="M462 50h202M462 55h202" stroke="{c["strip-icon"]}" stroke-width="2"/><circle cx="680" cy="52.500" r="7" fill="{c["strip-icon"]}"/><path d="M677.500 50h5v5h-5z" fill="{c["strip"]}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 168" role="img" aria-label="두칠 한국어 패치">\n' + "\n".join(parts) + "\n</svg>\n").replace(".500", ".5")


def main() -> int:
    ap = argparse.ArgumentParser(description="색 원본에서 머리 그림과 폰 안내 다시 만들기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 색 원본과 같은지만 봐요")
    check = ap.parse_args().check
    try:
        files = {HEAD: head_svg().encode("utf-8"), build_phone_guide.OUT: build_phone_guide.render_html().encode("utf-8")}
        if not check:
            write_outputs(files)
        bad = False
        for fp, data in files.items():
            same = fp.is_file() and fp.read_bytes().replace(b"\r\n", b"\n") == data
            bad |= not same
            print(f"{'같아요' if same else '달라요 — python -B tools/build_look.py 를 돌려 주세요'}: {fp.relative_to(ROOT).as_posix()}")
        return int(bad)
    except (OSError, ValueError, KeyError, TypeError, ImportError, RuntimeError) as exc:
        print(f"머리 그림과 폰 안내를 확인하지 못했어요. 색 원본과 글꼴·그림을 확인해 주세요. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
