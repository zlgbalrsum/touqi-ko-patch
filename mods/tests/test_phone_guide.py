"""「폰으로 하기」 안내 시험. 게임 폴더는 읽지도 쓰지도 않아요.

실행: `python -B tests/test_phone_guide.py`
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import re
import subprocess
import threading
import urllib.request
from pathlib import Path

MODS = Path(__file__).resolve().parent.parent
ROOT = MODS.parent
sys.path[:0] = [str(MODS), str(ROOT / "tools")]
GUIDE = MODS / "assets" / "phone" / "guide.html"
ART = ROOT / "docs" / "play-on-phone"


def test_guide_matches_source() -> None:
    subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "build_phone_guide.py"), "--check"], check=True)


def test_guide_opens_offline() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert not re.search(r"<(script|link|iframe)|@import|url\(", text), "바깥에서 불러오는 것이 있어요"
    srcs = re.findall(r'src="([^"]{0,30})', text)
    assert srcs and all(s.startswith("data:image/svg+xml;base64,") for s in srcs), srcs
    assert "](" not in text and "**" not in text and "`" not in text, "덜 바뀐 마크다운이 있어요"


def test_every_picture_has_svg_and_png() -> None:
    used = set(re.findall(r"\(play-on-phone/([\w-]+)\.png\)", (ROOT / "docs" / "play-on-phone.md").read_text(encoding="utf-8")))
    assert used == {p.stem for p in ART.glob("*.svg")} == {p.stem for p in ART.glob("*.png")}, used


def test_gui_button_opens_guide() -> None:
    import mod_gui

    server, _url = mod_gui.create_server(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        page = urllib.request.urlopen(base + "/", timeout=10).read().decode("utf-8")
        m = re.search(r'href="([^"]+)"[^>]*>폰으로 하기<', page)
        assert m, "모드 설정 화면에 「폰으로 하기」가 없어요"
        with urllib.request.urlopen(base + m[1], timeout=10) as res:
            assert res.headers["Content-Type"].startswith("text/html") and res.read() == GUIDE.read_bytes()
    finally:
        server.shutdown()
        server.server_close()


def test_launcher_works_from_outer_folder() -> None:
    import mods_link

    for prefix in ("mods\\", "updates\\v9.9.9\\mods\\"):
        text = mods_link.launchers(MODS, prefix)["폰으로-하기.bat"].decode("utf-8")
        assert text.count(f"%~dp0{prefix}assets\\phone\\guide.html") == 2, text


if __name__ == "__main__":
    tests = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for f in tests:
        f()
        print(f"[PASS] {f.__name__}")
    print(f"[ALL PASS] {len(tests)}개")
