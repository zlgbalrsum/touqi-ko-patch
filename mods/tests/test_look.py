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
import xml.etree.ElementTree as ET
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
SCREENS = [MODS_DIR / p for p in ("gui/index.html", "gui/gui.js", "gui/gui.css", "gui/skins.json", "look/base.css", "look/look.js", "look/icons.json", "look/icons.css",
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


def test_tab_icon_is_the_lantern() -> None:
    """탭은 고른 색의 등롱이에요. 도장은 화면 안에서만 써요."""
    import io
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        for hue in look.source()["hues"]:
            state = Path(tmp) / hue["id"]
            look.save(state, {"hue": hue["id"]})
            page = look.render("<head><!--look--></head>", state)
            assert page.count('rel="icon"') == 1 and look.tab_icon(hue["id"]) in page
            name = f"/look/lantern-{hue['id']}.ico"
            assert name in page
            content, payload = look.asset(name)
            assert content == "image/x-icon"
            with Image.open(io.BytesIO(payload)) as icon:
                assert icon.format == "ICO" and icon.ico.sizes() == {(n, n) for n in (16, 24, 32, 48, 64)}
                for size in icon.ico.sizes():
                    assert icon.ico.getimage(size).getbbox() == (0, 0, *size)
    assert look.asset("/look/lantern-../look.py") is None
    assert look.asset("/favicon.ico") == look.asset("/look/lantern-jusa.ico")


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
    made = set(re.findall(r"--([\w-]+):", css + "".join(fp.read_text(encoding="utf-8") for fp in [*SCREENS, MODS_DIR / "mod_gui.py"]))) | {"c", "read", "header-h", "player-h", "w", "cp-vh"} | {"pb", "pl", "pd", "pt", "pn", "pnt"}   # 스크립트와 스킨 견본이 넣는 값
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
    used = {n for t in text.values() for n in re.findall(r'data-ic="(\w+)"|Look\.icon\("(\w+)"|\bicon: "(\w+)"|\["(?:bad|warn|info)", "(\w+)"', t) for n in n if n}
    assert used and used <= set(icons), used - set(icons)
    for fp, t in text.items():
        assert not EMOJI.search(t), (fp.name, EMOJI.search(t))
    assert not re.search(r"\b(confirm|alert)\(", text[MODS_DIR / "gui/gui.js"]), "브라우저 기본 창은 쓰지 않아요"


def test_every_icon_follows_the_house_rules() -> None:
    """그림마다: 읽히는 SVG · 정한 class 만 · 조각은 색 둘까지 · 움직임이 있고 정해 둔 이름 · 늦춤 140ms 까지."""
    css = (look.LOOK_DIR / "icons.css").read_text(encoding="utf-8")
    moves = set(re.findall(r"@keyframes ic-(\w+)", css)) - {"lit"}
    used = set()
    assert len(look.icons()) == 46
    for name, svg in look.icons().items():
        nodes = list(ET.fromstring(f"<svg>{svg}</svg>").iter())[1:]
        assert {n.tag for n in nodes} <= {"g", "path"}, name
        kinds = {n.get("class") for n in nodes if n.tag == "path"}
        assert kinds <= {"l", "f", "d", "dl", "g", "gl"} and kinds & {"l", "f"}, (name, kinds)
        mine = {n.get("data-m") for n in nodes} - {None}
        assert mine, f"{name}: 누르면 움직이는 부분이 있어야 해요"
        used |= mine
        for n in nodes:
            assert n.get("data-m") or not {"data-x", "data-t"} & set(n.attrib), name
            assert all(int(v) <= 140 for v in re.findall(r"--dl:(\d+)ms", n.get("style", ""))), name
        assert any("data-x" not in n.attrib for n in nodes if n.get("data-m")), f"{name}: 「적음」에서도 하나는 움직여야 해요"
    assert used == moves, used ^ moves
    assert [int(v) for v in re.findall(r"--ms:(\d+)ms", css)] == [760, 340], "늦춤 140 을 더해 많음 900 · 적음 480ms 안이에요"
    assert "prefers-reduced-motion:reduce" in (look.LOOK_DIR / "base.css").read_text(encoding="utf-8")


def test_embers_stay_red_and_visible() -> None:
    red = look.source()["ember"]
    for h in look.source()["hues"]:
        for t in ("day", "night"):
            c = look.colors(h["id"], t)
            assert c["ember"] == look.colors(red, t)["main-icon"], "불씨색은 어느 색을 골라도 같아요"
            for icon, faces in (("ember", ("paper", "soft", "sel", "desk", "field", "tint", "warn-face")), ("ember-gold", ("paper", "soft", "sel", "desk")),
                                ("strip-ember", ("strip",)), ("strip-ember-gold", ("strip",))):
                for face in faces:
                    assert contrast(c[icon], c[face]) >= 3, (h["id"], t, icon, face, round(contrast(c[icon], c[face]), 2))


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
                assert "/look/lantern-ikki.ico" in ask(port, "GET", "/")[1]
                for path in ("/favicon.ico", "/look/lantern-ikki.ico"):
                    con = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    try:
                        con.request("GET", path)
                        resp = con.getresponse()
                        assert resp.status == 200 and (resp.getheader("Content-Type"), resp.read()) == look.asset(path)
                    finally:
                        con.close()
                    assert ask(port, "GET", path, Host="evil.example")[0] == 403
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


def test_swaps_roll_back_to_the_very_first_file() -> None:
    """같은 파일을 두 번 바꿔도, 하드 링크가 안 되는 드라이브에서 막혀도 처음 그대로 돌아와요."""
    sys.path.insert(0, str(ROOT / "tools"))
    import restore

    with tempfile.TemporaryDirectory() as tmp:
        dst, a, b = (Path(tmp) / n for n in ("game.bin", "a", "b"))
        for fp, text in ((dst, "처음"), (a, "하나"), (b, "둘")):
            fp.write_text(text, encoding="utf-8")
        txn = restore.SwapTxn()
        txn.protect(dst)
        txn.swap_in(a, dst)
        txn.swap_in(b, dst)
        assert dst.read_text(encoding="utf-8") == "둘" and txn.rollback() == [] and dst.read_text(encoding="utf-8") == "처음"
        link, replace = restore.os.link, restore.os.replace

        def no(*_a: object, **_k: object) -> None:
            raise PermissionError("막힘")

        restore.os.link = restore.os.replace = no
        try:
            txn = restore.SwapTxn()
            try:
                txn.swap_in(a, dst)
                raise AssertionError("막혀야 해요")
            except PermissionError:
                assert txn.rollback() == [], "안 바뀐 파일을 못 되돌렸다고 하면 안 돼요"
        finally:
            restore.os.link, restore.os.replace = link, replace
        assert sorted(p.name for p in Path(tmp).iterdir()) == ["a", "b", "game.bin"] and dst.read_text(encoding="utf-8") == "처음"


def test_window_refuses_frames_and_work_during_a_job() -> None:
    gui, _url = mod_gui.create_server(port=0)
    port = serve(gui)
    started, seen = threading.Event(), []
    real_get, real_play = mod_manager.get_status, mod_gui._open_steam_game
    real_restore = mod_manager.restore_mods
    release = threading.Event()
    mod_manager.get_status = lambda **_k: seen.append(1) or {"game_found": True}
    mod_manager.restore_mods = lambda **_k: (started.set(), release.wait(10), {})[2]
    mod_gui._open_steam_game = lambda: None
    try:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        con.request("GET", "/")
        assert con.getresponse().getheader("X-Frame-Options") == "DENY"
        con.close()
        assert ask(port, "GET", "/api/status", Sec_Fetch_Site="cross-site")[0] == 403
        assert ask(port, "GET", "/api/status")[0] == 200
        ask(port, "POST", "/api/restore", {"target": "original"})
        assert started.wait(5)
        n = len(seen)
        assert ask(port, "GET", "/api/status?fresh=1")[0] == 200 and len(seen) == n, "하는 중에는 게임 파일을 열어 보지 않아요"
        assert ask(port, "POST", "/api/play", {})[0] == ask(port, "POST", "/api/companion", {})[0] == 409
        release.set()
    finally:
        release.set()
        mod_manager.get_status, mod_gui._open_steam_game, mod_manager.restore_mods = real_get, real_play, real_restore
        gui.shutdown()
        gui.server_close()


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
