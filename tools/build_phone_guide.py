"""「폰으로 하기」 오프라인 안내를 만들어요. 고칠 곳은 `docs/play-on-phone.md` 와 `docs/play-on-phone/*.svg` 둘뿐이에요.

  python -B tools/build_phone_guide.py          # mods/assets/phone/guide.html 만들기
  python -B tools/build_phone_guide.py --check  # 바꾸지 않고, 오프라인 안내가 원고와 다르면 실패

색은 `mods/look/look.json`(두칠 색 원본)의 기본 색에서 받아요. 그림 속 색도 아래 `ART_COLORS` 로 그때그때 바꿔 넣어요.
그림까지 파일 하나에 담아서 인터넷 없이 열려요. `docs/play-on-phone/*.png` 는 GitHub 에서 보이는 그림이에요.
SVG 나 색을 고치면 `picture()` 가 돌려주는 그림을 브라우저에서 1.5배로 찍어 같은 이름의 PNG 도 바꿔 주세요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import base64
import html
import re
from pathlib import Path
from xml.etree import ElementTree

from mods_link import write_atomic

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "play-on-phone.md"
ART = ROOT / "docs" / "play-on-phone"
OUT = ROOT / "mods" / "assets" / "phone" / "guide.html"

sys.path.insert(0, str(ROOT / "mods"))
from look import look  # noqa: E402

# 그림 원고(SVG)에 적힌 자리 색 → 두칠 색 원본의 이름
ART_COLORS = {"#A83F6F": "main", "#2B2230": "text", "#665A66": "muted", "#CFC3CC": "line2", "#CDBFC9": "line2", "#35303A": "strip",
              "#F6F2F5": "soft", "#F1EBEF": "soft", "#F6E3EC": "sel", "#E6DEE4": "line", "#E9E1E7": "line", "#FFFFFF": "paper"}


def _root(tone: str) -> str:
    c = look.colors(look.source()["default"]["hue"], tone)
    return ":root { color-scheme: %s; %s }" % ("dark" if tone == "night" else "light", " ".join(
        f"--{k}: {c[k]};" for k in ("paper", "text", "title", "muted", "soft", "line", "main-text")))


def style() -> str:
    return _root("day") + "\n@media (prefers-color-scheme: dark) { " + _root("night") + " }\n" + STYLE


STYLE = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--text); font: 400 17px/1.7 "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; word-break: keep-all; overflow-wrap: anywhere; }
main { max-width: 680px; margin: 0 auto; padding: 24px 16px 64px; }
h1, h2, h3 { color: var(--title); }
h1 { font-size: 28px; line-height: 1.35; margin: 0 0 12px; }
h2 { font-size: 22px; line-height: 1.4; margin: 44px 0 10px; padding-top: 20px; border-top: 1px solid var(--line); }
h3 { font-size: 18px; line-height: 1.45; margin: 30px 0 8px; }
p, ul, ol { margin: 10px 0; }
ul, ol { padding-left: 1.5em; }
li { margin: 5px 0; }
a { color: var(--main-text); text-underline-offset: 3px; }
code { font: inherit; font-weight: 600; background: var(--soft); border-radius: 5px; padding: 1px 5px; }
blockquote { margin: 16px 0; padding: 10px 14px; background: var(--soft); border-radius: 8px; color: var(--muted); font-size: 15px; }
blockquote p { margin: 0; }
img { display: block; width: 100%; max-width: 520px; height: auto; margin: 14px auto; border-radius: 10px; }
table { width: 100%; border-collapse: collapse; margin: 14px 0; }
th, td { text-align: left; vertical-align: top; padding: 10px 8px; border-bottom: 1px solid var(--line); }
th { font-size: 15px; color: var(--muted); }
""".strip()


def _inline(text: str) -> str:
    out = html.escape(text, quote=True)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return re.sub(r"\[([^\[\]]+)\]\((https://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', out)


def picture(name: str) -> bytes:
    """그림 원고 한 장을 두칠 색으로. QR 은 찍혀야 하니 그대로 둬요."""
    text = (ART / f"{name}.svg").read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    try:
        if ElementTree.fromstring(text).tag.rsplit("}", 1)[-1] != "svg":
            raise ValueError(f"{name}.svg가 그림 문서가 아니에요.")
    except ElementTree.ParseError as exc:
        raise ValueError(f"{name}.svg가 손상됐어요.") from exc
    if name == "qr":
        return text.encode("utf-8")
    c = look.colors(look.source()["default"]["hue"], "day")
    return re.sub(r"#[0-9A-Fa-f]{6}\b", lambda m: c[ART_COLORS[m[0].upper()]] if m[0].upper() in ART_COLORS else m[0], text).encode("utf-8")


def _image(alt: str, src: str) -> str:
    raw = picture(Path(src).stem)
    return f'<img alt="{html.escape(alt)}" src="data:image/svg+xml;base64,{base64.b64encode(raw).decode("ascii")}">'


def _block(block: str) -> str:
    """이 원고에서 쓰는 마크다운만 알아요: 제목 · 문단 · 목록 · 표 · 인용 · 그림."""
    lines = block.splitlines()
    first = lines[0]
    if m := re.fullmatch(r"(#{1,3}) (.+)", block):
        return f"<h{len(m[1])}>{_inline(m[2])}</h{len(m[1])}>"
    if m := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", block):
        return _image(m[1], m[2])
    if all(line.startswith("> ") for line in lines):
        return "<blockquote><p>" + _inline(" ".join(line[2:] for line in lines)) + "</p></blockquote>"
    if first.startswith("|"):
        rows = [[_inline(c.strip()) for c in line.strip("|").split("|")] for line in lines]
        head = "".join(f'<th scope="col">{c}</th>' for c in rows[0])
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>\n" for row in rows[2:])
        return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}</tbody>\n</table>"
    for pat, tag in ((r"- (.+)", "ul"), (r"\d+\. (.+)", "ol")):
        found = [re.fullmatch(pat, line) for line in lines]
        if all(found):
            return f"<{tag}>\n" + "".join(f"<li>{_inline(m[1])}</li>\n" for m in found if m) + f"</{tag}>"
    if re.match(r"[-#>|!]|\d+\. ", first):
        raise ValueError(f"안내 원고에서 모르는 꼴이에요: {first}")
    return f"<p>{_inline(' '.join(lines))}</p>"


def render_html() -> str:
    blocks = [b for b in re.split(r"\n{2,}", SOURCE.read_text(encoding="utf-8-sig").strip()) if b.strip()]
    if not blocks:
        raise ValueError("폰 안내 원고가 비었어요.")
    body = "\n".join(_block(b) for b in blocks)
    return (
        '<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(blocks[0].removeprefix('# '))}</title>\n<style>\n{style()}\n</style>\n</head>\n<body>\n<main>\n{body}\n</main>\n</body>\n</html>\n"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="「폰으로 하기」 오프라인 안내 만들기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 원고와 같은지만 봐요")
    args = ap.parse_args()
    try:
        text = render_html()
        if args.check:
            same = OUT.is_file() and OUT.read_bytes().replace(b"\r\n", b"\n") == text.encode("utf-8")
            print("같아요" if same else "달라요. python -B tools/build_phone_guide.py 를 다시 돌려 주세요.")
            return 0 if same else 1
        OUT.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(OUT, text.encode("utf-8"))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"폰 안내를 만들지 못했어요. 원고와 그림 파일을 확인해 주세요. {exc}", file=sys.stderr)
        return 1
    print(f"만들었어요: {OUT.relative_to(ROOT).as_posix()} ({OUT.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
