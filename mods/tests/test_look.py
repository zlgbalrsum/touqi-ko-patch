"""두칠 화면의 색 · 아이콘 · 새 단추 시험. `python -B mods/tests/test_look.py`"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import http.client
import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path

MODS_DIR = Path(__file__).resolve().parents[1]
ROOT = MODS_DIR.parent
sys.path.insert(0, str(MODS_DIR))
sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
import mod_gui  # noqa: E402
import mod_manager  # noqa: E402
from companion import server as companion  # noqa: E402
from look import look  # noqa: E402

EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
SCREENS = [MODS_DIR / p for p in ("gui/index.html", "gui/gui.js", "gui/gui.css", "gui/skins.json", "look/base.css", "look/look.js", "look/icons.json",
                                  "companion/web/index.html", "companion/web/app.js", "companion/web/style.css")]


def lum(c: str) -> float:
    c = c.lstrip("#")
    c = "".join(x * 2 for x in c) if len(c) == 3 else c
    v = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return sum(w * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) for w, x in zip((.2126, .7152, .0722), v))


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def ask(port: int, method: str, path: str, body: object = None, **head: str) -> tuple[int, str]:
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    raw = None if body is None else json.dumps(body).encode()
    con.request(method, path, raw, ({"Content-Type": "application/json"} if raw else {}) | {k.replace("_", "-"): v for k, v in head.items()})
    r = con.getresponse()
    out = r.status, r.read().decode("utf-8", "replace")
    con.close()
    return out


def serve(server) -> int:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return int(server.server_address[1])


def test_colors_have_one_source() -> None:
    src = look.source()
    assert src["default"]["hue"] == "jusa" and [h["name"] for h in src["hues"]] == ["주사", "지전 금빛", "이끼 초록"]
    keys = {frozenset(h[t]) for h in src["hues"] for t in ("day", "night")}
    assert len(keys) == 1, "색마다 이름이 모두 같아야 해요"
    css = look.css()
    for h in src["hues"]:
        for t in ("day", "night"):
            assert h[t]["main"] in css
    for fp in SCREENS:
        if fp.name != "skins.json":   # 스킨 카드는 게임 색을 보여 주는 견본이에요
            found = re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?=[;\s,)])|rgba?\(\d", fp.read_text(encoding="utf-8"))
            assert not [c for c in found if c not in ("#000", "rgba(0")], (fp.name, found[:5])
    used = {v for fp in SCREENS for v in re.findall(r"var\(--([\w-]+)[,)]", fp.read_text(encoding="utf-8")) if not v.startswith("sk-")}
    made = set(re.findall(r"--([\w-]+):", css + "".join(fp.read_text(encoding="utf-8") for fp in [*SCREENS, MODS_DIR / "mod_gui.py"]))) | {"c", "read", "header-h", "player-h", "w"} | {"pb", "pl", "pd", "pt", "pn", "pnt"}   # 스크립트와 스킨 견본이 넣는 값
    assert used <= made, used - made


def test_every_color_is_readable() -> None:
    pairs = [("text", "paper"), ("text", "soft"), ("text", "sel"), ("text", "desk"), ("muted", "paper"), ("muted", "soft"), ("title", "paper"), ("title", "sel"),
             ("main-text", "paper"), ("on-main", "main"), ("strip-text", "strip"), ("strip-muted", "strip")]
    for h in look.source()["hues"]:
        for t in ("day", "night"):
            c = look.colors(h["id"], t)
            for a, b in pairs:
                assert contrast(c[a], c[b]) >= 4.5, (h["id"], t, a, b, round(contrast(c[a], c[b]), 2))
            for icon in ("icon", "main-icon"):
                assert contrast(c[icon], c["paper"]) >= 3, (h["id"], t, icon)


def test_own_icons_and_no_emoji() -> None:
    icons = look.icons()
    text = {fp: fp.read_text(encoding="utf-8") for fp in SCREENS}
    used = {n for t in text.values() for n in re.findall(r'data-ic="(\w+)"|Look\.icon\("(\w+)"|\bicon: "(\w+)"', t) for n in n if n}
    assert used and used <= set(icons), used - set(icons)
    for fp, t in text.items():
        assert not EMOJI.search(t), (fp.name, EMOJI.search(t))
    assert not re.search(r"\b(confirm|alert)\(", text[MODS_DIR / "gui/gui.js"]), "브라우저 기본 창은 쓰지 않아요"


def test_files_made_from_the_colors_are_fresh() -> None:
    r = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "build_look.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def test_both_screens_share_the_pick() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        state, real = Path(tmp), companion.ko_patch.mod_state_dir
        real_dir = mod_manager.MOD_BACKUPS_DIR
        assert real_dir == real(mod_manager.TOUQI_DIR), "두 화면이 같은 자리에 적어야 해요"
        companion.ko_patch.mod_state_dir = lambda *_a: state
        mod_manager.MOD_BACKUPS_DIR = state
        gui, _url = mod_gui.create_server(port=0)
        comp = companion.create_server(port=0)
        try:
            g, c = serve(gui), serve(comp)
            for port in (g, c):
                assert ask(port, "POST", "/api/look", {"hue": "ikki", "tone": "night"}, Origin="http://evil.example")[0] == 403
                assert ask(port, "POST", "/api/look", {"hue": "ikki"}, Host="evil.example")[0] == 403
            assert ask(c, "POST", "/api/look", {"hue": "없는색", "tone": 3})[0] == 200
            assert json.loads(ask(c, "GET", "/api/look")[1])["hue"] == "jusa"
            assert ask(c, "POST", "/api/look", {"hue": "ikki", "tone": "night"})[0] == 200
            assert 'data-hue="ikki"' in ask(c, "GET", "/")[1]
            assert ask(c, "GET", "/look/../server.py")[0] in (400, 403, 404)
            assert json.loads(ask(g, "GET", "/api/look")[1])["hue"] == "ikki", "모드 창과 컴패니언은 같은 값을 읽어요"
            for port in (g, c):
                assert ask(port, "GET", "/look.css")[0] == ask(port, "GET", "/look.js")[0] == ask(port, "GET", "/look/font-700.woff2")[0] == 200
        finally:
            companion.ko_patch.mod_state_dir, mod_manager.MOD_BACKUPS_DIR = real, real_dir
            for s in (gui, comp):
                s.shutdown()
                s.server_close()


def test_color_picked_before_install_is_kept() -> None:
    """패치를 깔기 전에 고른 색은 백업 폴더가 생기면 적히고, 그 뒤에 다른 창에서 바꾼 색이 이겨요."""
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "backup" / "mods"
        look.save(state, {"hue": "ikki"})
        assert look.read(state)["hue"] == "ikki" and not state.exists()
        state.parent.mkdir()
        assert look.read(state)["hue"] == "ikki" and json.loads((state / "look.json").read_text(encoding="utf-8"))["hue"] == "ikki"
        (state / "look.json").write_text('{"hue": "jijeon"}', encoding="utf-8")
        assert look.read(state)["hue"] == "jijeon"


def test_companion_from_the_window_makes_its_data_first() -> None:
    """막 깐 분은 컴패니언 자료가 아직 없어요. 창에서 열어도 자료부터 만들어야 빈 화면이 안 나와요."""
    src = (MODS_DIR / "mod_gui.py").read_text(encoding="utf-8")
    body = src[src.index("class _Companion"):src.index("def make_handler")]
    assert 0 < body.index("ensure_companion_data(") < body.index("create_server(")


def main() -> int:
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print(f"[PASS] {name}")
            except Exception as exc:
                bad += 1
                print(f"[FAIL] {name}: {type(exc).__name__} {exc}")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
