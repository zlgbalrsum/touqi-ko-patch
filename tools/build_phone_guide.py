"""「폰으로 하기」 오프라인 안내를 만들어요. 고칠 곳은 `docs/play-on-phone.md` 와 `docs/play-on-phone/*.svg` 둘뿐이에요.

  python -B tools/build_phone_guide.py          # mods/assets/phone/guide.html 만들기
  python -B tools/build_phone_guide.py --check  # 바꾸지 않고, 오프라인 안내가 원고와 다르면 실패

그림까지 파일 하나에 담아서 인터넷 없이 열려요. `docs/play-on-phone/*.png` 는 GitHub 에서 보이는 그림이에요.
SVG 를 고치면 브라우저에서 1.5배로 찍어 같은 이름의 PNG 도 바꿔 주세요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import base64
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "play-on-phone.md"
ART = ROOT / "docs" / "play-on-phone"
OUT = ROOT / "mods" / "assets" / "phone" / "guide.html"

STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: #2b2230; font: 400 17px/1.7 "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; word-break: keep-all; overflow-wrap: anywhere; }
main { max-width: 680px; margin: 0 auto; padding: 24px 16px 64px; }
h1 { font-size: 28px; line-height: 1.35; margin: 0 0 12px; }
h2 { font-size: 22px; line-height: 1.4; margin: 44px 0 10px; padding-top: 20px; border-top: 1px solid #e3dae1; }
h3 { font-size: 18px; line-height: 1.45; margin: 30px 0 8px; }
p, ul, ol { margin: 10px 0; }
ul, ol { padding-left: 1.5em; }
li { margin: 5px 0; }
a { color: #a83f6f; text-underline-offset: 3px; }
code { font: inherit; font-weight: 600; background: #f6f2f5; border-radius: 5px; padding: 1px 5px; }
blockquote { margin: 16px 0; padding: 10px 14px; background: #f6f2f5; border-radius: 8px; color: #665a66; font-size: 15px; }
blockquote p { margin: 0; }
img { display: block; width: 100%; max-width: 520px; height: auto; margin: 14px auto; }
table { width: 100%; border-collapse: collapse; margin: 14px 0; }
th, td { text-align: left; vertical-align: top; padding: 10px 8px; border-bottom: 1px solid #e3dae1; }
th { font-size: 15px; color: #665a66; }
""".strip()


def _inline(text: str) -> str:
    out = html.escape(text, quote=True)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return re.sub(r"\[([^\[\]]+)\]\((https://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', out)


def _image(alt: str, src: str) -> str:
    raw = (ART / f"{Path(src).stem}.svg").read_bytes().replace(b"\r\n", b"\n")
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
    blocks = [b.strip("\n") for b in re.split(r"\n{2,}", SOURCE.read_text(encoding="utf-8").strip())]
    body = "\n".join(_block(b) for b in blocks)
    return (
        '<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(blocks[0].removeprefix('# '))}</title>\n<style>\n{STYLE}\n</style>\n</head>\n<body>\n<main>\n{body}\n</main>\n</body>\n</html>\n"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="「폰으로 하기」 오프라인 안내 만들기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 원고와 같은지만 봐요")
    args = ap.parse_args()
    text = render_html()
    if args.check:
        same = OUT.is_file() and OUT.read_bytes().replace(b"\r\n", b"\n") == text.encode("utf-8")
        print("같아요" if same else "달라요. python -B tools/build_phone_guide.py 를 다시 돌려 주세요.")
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(text.encode("utf-8"))
    print(f"만들었어요: {OUT.relative_to(ROOT).as_posix()} ({OUT.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
