"""PC 연결 · 게임 보기 · 되묻기 · 결과 안내를 상태마다 게임 없이 그림으로 그려 봐요.

  python -B mods/tests/draw_dialogs.py --out 폴더 [--prefix after-] [--game 게임폴더] [--font 글꼴파일]

상태 목록은 dialog_states.js 에 있어요. --game 을 주면 향을 든 손처럼 게임 자신의 그림이 들어가는 자리도 그려요(읽기만 해요).
글자 폭은 --font 에서 재요. 처음 값은 게임에 넣는 화면 글꼴과 같은 맑은 고딕이에요. 글자의 위아래 자리는 게임과 조금 달라요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import io
import json
import os
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ingame import settings  # noqa: E402
from skins import build_skins, shapes  # noqa: E402
from tests.draw_window import paint  # noqa: E402
from tests.node_suite import run_node_suite  # noqa: E402

SCENE = "Graphics/Background/2/洸磨村村南林子2.jpg"  # 「게임 보기」 뒤에 비치는 장면


def main() -> int:
    ap = argparse.ArgumentParser(description="물음과 안내 그려 보기")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prefix", default="")
    ap.add_argument("--game", type=Path)
    ap.add_argument("--font", default="malgun.ttf")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    reader = build_skins.game_reader(HERE.parent.parent, a.game) if a.game else None
    raw = reader(SCENE) if reader else None
    scene = Image.open(io.BytesIO(raw)).convert("RGB").resize((960, 540)) if raw else None
    print("게임 그림:", "읽었어요" if raw else "없이 그려요")
    with tempfile.TemporaryDirectory(prefix="touqi_dialog_") as tmp:
        t = Path(tmp)
        made = shapes.build(t / "cache", game=reader)
        art = {n: Image.open(p).convert("RGBA") for m in made.values() for n, p in m.items()}
        probe = ImageFont.truetype(a.font, 200)
        letters = set(settings.load_runtime_js()) | set(map(chr, range(32, 127)))
        (t / "disk.json").write_text(json.dumps([f"Asset/mod/{n}" for n in art]), encoding="utf-8")
        (t / "widths.json").write_text(json.dumps({c: probe.getlength(c) / 200 for c in letters if c.isprintable()}), encoding="utf-8")
        os.environ.update(DIALOG_DISK=str(t / "disk.json"), DIALOG_WIDTHS=str(t / "widths.json"), DIALOG_OUT=str(t / "out.json"))
        run_node_suite(HERE / "dialog_states.js")
        pages = json.loads((t / "out.json").read_text(encoding="utf-8"))
    for name, nodes in pages.items():
        ground = scene if re.search(r"inspect", name) else None
        paint(nodes, art, ground, a.font).save(a.out / f"{a.prefix}{name}.png")
    print(f"{len(pages)}장을 그렸어요: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
