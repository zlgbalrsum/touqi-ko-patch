"""덮어 깔아도 모드가 켜진 채로 적히는지, 모드 창에서 고른 값이 말없이 지워지지 않는지 시험해요. 게임 폴더는 건드리지 않아요.

    python -B mods/tests/test_keep_mods.py

창 시험은 Playwright 와 Chrome(또는 Edge)이 있을 때만 숨긴 창으로 돌고, 없으면 건너뛰어요.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(MODS_DIR / "tests"), str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import mod_gui  # noqa: E402
import mods_link  # noqa: E402

OPTIONS = {"theme": "meok", "replace_eyes": True, "horror_calm": "off", "timeout_mult": 2.0, "caution_hints": True, "puzzle_moves": True,
           "font_preset": "pixel", "name_mode": "hanja", "text_outline": "standard", "cute_audio": "mute_horror", "ingame_menu": True}


def _state(root: Path, **over: object) -> Path:
    state = {"mode": "modded", "ingame_menu": True, "options": dict(OPTIONS)} | over
    (root / "active-mods.json").write_text(json.dumps(state), encoding="utf-8")
    raw = b"engine"  # 백업 목록이 비면 「이어질 모드」로 보지 않아요
    (root / "engine.cg").write_bytes(raw)
    entry = {"game_rel_path": "Asset/script/engine.cg", "backup_rel_path": "engine.cg", "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    (root / "manifest.json").write_text(json.dumps({"files": [entry]}), encoding="utf-8")
    (root / "Asset" / "mod").mkdir(parents=True, exist_ok=True)
    return root


def test_reinstall_keeps_mods_on() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_keep_") as tmp:
        root = Path(tmp)
        assert mods_link.mods_alive(_state(root), root)
        assert mods_link.keep_modded(root, "pinyin") == "", "글꼴을 안 바꾼 사람에게 「글꼴이 빠졌다」고 하면 안 돼요"
        now = json.loads((root / "active-mods.json").read_text(encoding="utf-8"))
        assert mods_link.is_modded(root) and now["options"] == OPTIONS | {"name_mode": "pinyin"}

        read = lambda: json.loads((root / "active-mods.json").read_text(encoding="utf-8"))  # noqa: E731
        _state(root, options=OPTIONS | {"font_preset": "gothic", "screen_font": "chosungu"}, screen_font_sha256="old")
        assert mods_link.keep_modded(root, "hanja", body="gothic", body_mark="six", screen="chosungu", screen_sha="new") == "", "그대로 살린 글꼴을 빠졌다고 하면 안 돼요"
        now = read()
        assert (now["options"]["font_preset"], now["options"]["screen_font"], now["screen_font_sha256"], now["body_font_sha256"]) == ("gothic", "chosungu", "new", "six")
        assert not now["dropped_font"] and not now["dropped_screen_font"]

        # 정말 못 살린 글꼴만 빠졌다고 적고, 적용을 안 누르고 두 번 덮어 깔아도 기억해요
        for _ in range(2):
            assert mods_link.keep_modded(root, "hanja") == "gothic"
            now = read()
            assert (now["options"]["font_preset"], now["dropped_font"]) == ("pixel", "gothic")
            assert (now["options"]["screen_font"], now["dropped_screen_font"]) == ("malgun", "chosungu")
            assert mods_link.picked_fonts(root) == ("gothic", "chosungu"), "다음 갱신에서 다시 살려 볼 글꼴이에요"
        # 1.5.7 이 빼 버린 글꼴도 다음 갱신에서 돌아와요
        assert mods_link.keep_modded(root, "hanja", body="gothic", body_mark="six", screen="chosungu", screen_sha="new") == ""
        assert read()["options"]["font_preset"] == "gothic" and not read()["dropped_font"]


def test_body_font_comes_back_from_what_is_left() -> None:
    """본문 글꼴은 전에 구운 것 → 배포본에 구워 둔 것 차례로 살려요. 새 글자가 없거나 깨진 것은 안 써요."""
    import shutil

    from materials import material

    repo = MODS_DIR.parent
    pixel = {f"Font/{n}": (material("fonts/built-size24") / n).read_bytes() for n in mods_link.BODY_FONT_FILES}
    need = set("가나다 힣abc!…")
    with tempfile.TemporaryDirectory(prefix="touqi_body_") as tmp:
        root, game = Path(tmp) / "ko", Path(tmp) / "game"
        (root / "backup" / "mods").mkdir(parents=True)
        (game / "Asset" / "data").mkdir(parents=True)
        found = lambda preset="gothic", letters=need, kit=repo: mods_link.body_font(  # noqa: E731
            preset, backup_root=root / "backup", patch_root=kit, game_dir=game, pixel=pixel, need=letters)
        get = lambda *a, **k: (found(*a, **k) or (None,))[0]  # noqa: E731
        kit = Path(tmp) / "kit"
        shutil.copytree(repo / "mods/assets/fonts", kit / "mods/assets/fonts")
        for preset in ("phone", "gothic", "serif"):
            got = get(preset, kit=kit)
            assert got and set(got) == set(pixel) and all(got[k] != pixel[k] for k in got if k.endswith(".png")), preset
            # 설치기가 바꾼 RGBA 는 그림 도구로 연 것과 점 하나까지 같아요
            from io import BytesIO

            from PIL import Image

            font, look, _ = mods_link.BAKED_BODY[preset]
            for name, page in (("18$1", "18-1"), ("26$1", "26-1"), ("26$2", "26-2")):
                made = Image.open(BytesIO(got[f"Font/Fusion Pixel monospaced${name}.png"]))
                want = Image.open(kit / "mods/assets/fonts" / font / look / f"{page}.png").convert("RGBA")
                assert made.mode == "RGBA" and made.tobytes() == want.tobytes(), (preset, name)
        baked = get(kit=kit)
        assert not found(kit=kit)[1] and found("phone", kit=kit)[1], "배포본의 글꼴로 바꿔 넣었으면 그렇다고 말해요"
        dots = pixel["Font/Fusion Pixel monospaced$26$1.png"]
        assert mods_link._is_dots(dots) and not mods_link._is_dots(baked["Font/Fusion Pixel monospaced$26$1.png"])
        for torn in (dots[:-20], dots[:5000] + b"\0" + dots[5001:], dots[: len(dots) // 2]):
            try:
                mods_link._rgba_png(torn)
            except (ValueError, KeyError, __import__("zlib").error):
                continue
            raise AssertionError("깨진 그림을 받았어요")
        assert get("pixel", kit=kit) is None and get("jua", kit=kit) is None
        # 앞 판의 모드 창이 구워 둔 글꼴이 있으면 그것이 먼저예요
        cache = root / "updates" / "v1.5.7" / "mods" / "cache" / "fonts" / "gothic"
        cache.mkdir(parents=True)
        mine = {k: v for k, v in get("serif", kit=kit).items()}
        rows = [{"name": Path(k).name, "sha256": hashlib.sha256(v).hexdigest()} for k, v in mine.items()]
        for k, v in mine.items():
            (cache / Path(k).name).write_bytes(v)
        (cache / "meta.json").write_text(json.dumps({"preset": "gothic", "verified": True, "files": rows}), encoding="utf-8")
        assert found(kit=kit) == (mine, True)
        record = root / "backup" / "mods" / "active-mods.json"
        record.write_text(json.dumps({"body_font_sha256": "other"}), encoding="utf-8")
        assert found(kit=kit) == (mine, False), "적용했던 것과 다른 캐시면 그대로라고 하지 않아요"
        record.write_text(json.dumps({"body_font_sha256": mods_link.font_mark(mine)}), encoding="utf-8")
        assert found(kit=kit) == (mine, True)
        record.unlink()
        beside = root.parent / "touqi-ko-patch-new"  # 새 폴더에 푼 판도 옆 폴더의 캐시를 써요
        (beside / "backup" / "mods").mkdir(parents=True)
        root.rename(root.parent / "touqi-old")
        (root.parent / "touqi-old" / "patch-data").mkdir()
        assert mods_link.body_font("gothic", backup_root=beside / "backup", patch_root=kit, game_dir=game, pixel=pixel, need=need) == (mine, True)
        (root.parent / "touqi-old").rename(root)
        (cache / "Fusion Pixel monospaced$26.xfi").write_bytes(b"torn")
        assert get(kit=kit) == baked, "깨진 캐시는 건너뛰어요"
        # 끊긴 설치가 챙겨 둔 것은 그 설치를 다시 할 때만 봐요
        mods_link.save_body_font(root / "backup", "gothic", mine)
        assert get(kit=kit) == baked
        mods_link.begin(root / "backup", "install")
        assert get(kit=kit) == mine
        mods_link.finish(root / "backup")
        mods_link.drop_kept_fonts(root / "backup")
        assert not mods_link.kept_font_dir(root / "backup").exists()
        # 도트 글꼴에는 있는데 고른 글꼴에 없는 글자가 있으면 못 살려요
        raw = pixel["Font/Fusion Pixel monospaced$26.xfi"]
        pixel["Font/Fusion Pixel monospaced$26.xfi"] = raw[:-2] + "\u0e5b".encode("utf-16-le")
        assert get(letters=need | {"\u0e5b"}, kit=kit) is None
        shutil.rmtree(kit / "mods/assets/fonts/notosans")
        pixel["Font/Fusion Pixel monospaced$26.xfi"] = raw
        assert get(kit=kit) is None, "파일이 아무 데도 없으면 못 살려요"


def test_update_reuses_active_menu_defaults_without_game_storage() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_defaults_") as tmp:
        state = Path(tmp)
        old = {"theme": "meok", "shape": "maedan", "qteMult": 2, "puzzleMoves": True}
        _state(state, default_cfg=old)
        (state / "ingame").mkdir()
        ui = state / "ingame" / "install-state.json"
        # 1.5.3의 자동 갱신이 메뉴 처음 값만 원작으로 덮었던 경우예요.
        ui.write_text(json.dumps({"default_cfg": {"theme": "original"}}), encoding="utf8")
        assert mods_link.menu_defaults(state) == old
        _state(state, default_cfg={})
        assert mods_link.menu_defaults(state) == {"theme": "original"}
        _state(state, default_cfg=["bad"])
        ui.write_text("broken", encoding="utf8")
        assert mods_link.menu_defaults(state) is None
        assert not (state / "Asset" / "save").exists()


def test_update_without_skin_art_is_noticed() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_art_") as tmp:
        root = Path(tmp)
        mod = _state(root) / "Asset" / "mod"
        (mod / "mod-index.json").write_text('{"v": 2}', encoding="utf-8")
        assert mods_link.lacks_skin_art(root, root)
        assert not mods_link.lacks_skin_art(_state(root, options=OPTIONS | {"theme": "original"}), root)
        (mod / "skin_meok").mkdir()
        assert not mods_link.lacks_skin_art(_state(root), root)


def test_only_living_mods_are_kept() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_keep_") as tmp:
        root = Path(tmp)
        assert mods_link.mods_alive(_state(root, mode="ko_vanilla"), root), "예전 설치기가 「뺐다」고 잘못 적은 것"
        assert not mods_link.mods_alive(_state(root, mode="ko_vanilla", last_options=OPTIONS, removed_mod_assets=3), root), "진짜로 뺀 것"
        assert not mods_link.mods_alive(_state(root, mode="original"), root)
        assert not mods_link.mods_alive(_state(root, ingame_menu=False), root), "팩에 굽는 옛 방식"
        mods_link.mark_state(_state(root), "ko_vanilla", gone=True)
        assert not mods_link.mods_alive(root, root), "설정 화면 없이 깔아 빠진 모드가 다음 설치 때 되살아나면 안 돼요"
        (_state(root) / "Asset" / "mod").rmdir()
        assert not mods_link.mods_alive(root, root), "Steam 이 게임을 새로 받아 그림이 없어진 것"
        (_state(root) / "manifest.json").unlink()
        assert not mods_link.mods_alive(root, root)


def test_screen_font_is_the_one_that_was_applied() -> None:
    """내 글꼴은 적용할 때 적은 지문과 같은 파일만 다시 넣어요. 게임에만 남아 있으면 덮기 전에 챙겨요."""
    with tempfile.TemporaryDirectory(prefix="touqi_screen_") as tmp:
        backup, game = Path(tmp) / "backup", Path(tmp) / "game"
        slot, own = game / "Asset/font/msyh.ttc", backup / "mods/own-font/own.ttf"
        for fp, raw in ((slot, b"A" * 50), (own, b"B" * 50)):
            fp.parent.mkdir(parents=True)
            fp.write_bytes(raw)
        sha = lambda raw: hashlib.sha256(raw).hexdigest()  # noqa: E731
        (backup / "mods/active-mods.json").write_text(json.dumps({"options": {"screen_font": "own"}, "screen_font_sha256": sha(b"A" * 50)}), encoding="utf-8")
        got = mods_link.screen_font_file(backup, game, "own", own)
        assert got != own and got.read_bytes() == b"A" * 50, "새로 넣기만 하고 적용하지 않은 글꼴(B)을 쓰던 글꼴이라고 하면 안 돼요"
        slot.write_bytes(b"malgun")  # 덮은 직후 꺼져도 챙겨 둔 것이 있어요
        assert mods_link.screen_font_file(backup, game, "own", None) == got
        mods_link.drop_kept_fonts(backup)
        assert mods_link.screen_font_file(backup, game, "own", own) is None and not mods_link.kept_font_dir(backup).exists()
        own.write_bytes(b"A" * 50)
        assert mods_link.screen_font_file(backup, game, "own", own) == own
        assert mods_link.screen_font_file(backup, game, "chosungu", own) == own


# ── 모드 창 ──
def _browser(play):  # noqa: ANN001, ANN202
    for channel in ("chrome", "msedge"):
        try:
            return play.chromium.launch(channel=channel, headless=True)
        except Exception:  # noqa: BLE001 - 그 브라우저가 없는 PC
            continue
    return None


READ = """() => {
  const seg = k => document.querySelector(`[data-seg="${k}"] [aria-pressed=true]`)?.dataset.val;
  return {theme: document.querySelector('[data-theme][aria-checked=true]')?.dataset.theme, horror_calm: seg('horror_calm'), cute_audio: seg('cute_audio'),
    font_preset: document.querySelector('[data-font][aria-pressed=true]')?.dataset.font,
    locked: [...document.querySelectorAll('[data-theme],[data-font],[data-val],.switch[data-key],#btn-phone-set')].every(b => b.disabled),
    apply: !document.querySelector('#btn-apply').disabled, say: document.querySelector('#chg-n').textContent, more: document.querySelector('#chg-t').textContent,
    top: document.querySelector('#tq-state').textContent};
}"""
PICK = "() => { for (const s of ['[data-theme=original]', '[data-seg=horror_calm] [data-val=soft]', '[data-seg=cute_audio] [data-val=off]']) document.querySelector(s).click(); }"


def test_picks_are_never_lost_in_the_window() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[SKIP] Playwright 가 없어 창 시험은 건너뛰었어요")
        return
    ready, done, applied = threading.Event(), threading.Event(), []
    status = {"game_found": True, "touqi_backup_ok": True, "steam_build_ok": True, "default_name_mode": "hanja",
              "active_mods": {"mode": "modded", "ingame_menu": True, "options": dict(OPTIONS)}}

    def get_status(**_kw: object) -> dict:
        ready.wait(20)
        return json.loads(json.dumps(status))

    def apply_mods(**kw: object) -> dict:
        applied.append(kw)
        done.wait(20)
        status["active_mods"] = {"mode": "modded", "ingame_menu": True, "options": {k: kw[k] for k in OPTIONS if k in kw}}
        return {}

    keep = mod_gui.mod_manager.get_status, mod_gui.mod_manager.apply_mods, mod_gui.STATUS_CACHE_SEC
    mod_gui.mod_manager.get_status, mod_gui.mod_manager.apply_mods, mod_gui.STATUS_CACHE_SEC = get_status, apply_mods, 0
    server, _url = mod_gui.create_server(port=0)
    url = f"http://127.0.0.1:{server.server_address[1]}/#mods"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as play:
            browser = _browser(play)
            if browser is None:
                print("[SKIP] Chrome · Edge 가 없어 창 시험은 건너뛰었어요")
                return
            page = browser.new_page()

            def wait(expr: str) -> dict:
                page.wait_for_function(expr, timeout=15000)
                return page.evaluate(READ)

            page.goto(url)
            page.wait_for_selector("#btn-apply", state="attached")
            early = page.evaluate(READ)
            page.evaluate(PICK)
            picked = page.evaluate(READ)
            ready.set()
            now = wait("() => document.querySelector('#tq-state').textContent.includes('깔려 있어요')")
            lost = [k for k in ("theme", "horror_calm", "cute_audio") if picked[k] != early[k] and picked[k] != now[k]]
            assert not lost, f"읽는 동안 고른 값이 말없이 지워졌어요: {lost}"
            assert early["locked"] and "읽고 있어요" in early["say"] and not early["apply"], early
            assert (now["theme"], now["horror_calm"], now["cute_audio"]) == ("meok", "off", "mute_horror") and not now["locked"], now
            assert "두칠 테마" in now["top"] and not now["apply"], now

            # 적용: 화면 값 그대로 들어가고, 하는 동안과 끝나고 다시 읽는 동안에는 못 골라요
            page.evaluate(PICK)
            shown = page.evaluate(READ)
            assert shown["theme"] == "original" and shown["say"] == "바꾼 것 3가지" and shown["apply"], shown
            page.click("#btn-apply")
            wait("() => document.querySelector('#chg-n').textContent.includes('하는 중')")
            assert page.evaluate(READ)["locked"]
            ready.clear()
            done.set()
            again = wait("() => document.querySelector('#chg-n').textContent.includes('읽고 있어요')")
            assert again["locked"] and not again["apply"], again
            ready.set()
            after = wait("() => document.querySelector('#chg-n').textContent.includes('바꾼 것이 없어요')")
            for key in ("theme", "horror_calm", "cute_audio", "font_preset"):
                assert shown[key] == applied[-1][key] == after[key], (key, shown[key], applied[-1][key], after[key])

            # 덮어 깔면서 글꼴이 빠졌거나 스킨 그림이 옛 판이면, 다른 것을 안 바꿔도 [적용]이 눌려요
            status["active_mods"] = {"mode": "modded", "ingame_menu": True, "options": dict(OPTIONS), "dropped_font": "serif"}
            page.goto("about:blank")
            page.goto(url)
            now = wait("() => document.querySelector('#chg-n').textContent.includes('1가지')")
            assert now["font_preset"] == "serif" and now["apply"], now
            page.evaluate("() => document.querySelector('[data-font=pixel]').click()")
            now = page.evaluate(READ)
            assert now["apply"] and "빠졌어요" in now["say"], f"원래 글꼴로 정해도 [적용]이 눌려야 알림이 없어져요: {now}"

            status["active_mods"] = {"mode": "modded", "ingame_menu": True, "options": OPTIONS | {"screen_font": "malgun"}, "dropped_screen_font": "chosungu"}
            page.goto("about:blank")
            page.goto(url)
            now = wait("() => document.querySelector('#chg-n').textContent.includes('1가지')")
            assert now["apply"] and page.evaluate("() => state.screen_font") == "chosungu", now
            status["active_mods"] = {"mode": "modded", "ingame_menu": True, "options": dict(OPTIONS), "dropped_font": "serif"}
            page.goto("about:blank")
            page.goto(url)
            wait("() => document.querySelector('#chg-n').textContent.includes('1가지')")

            # 고르던 것이 있는데 [설치]를 눌러도 안 지워져요
            page.evaluate("() => { document.querySelector('[data-theme=original]').click(); status.active_mods.dropped_font = ''; }")
            page.evaluate("""async () => {
              const real = fetch;
              window.fetch = (u, o) => u === "/api/job" ? Promise.resolve(new Response(JSON.stringify({kind: "설치", code: "install", status: "done", logs: []}))) : real(u, o);
              await pollJob();
              window.fetch = real;
            }""")
            assert page.evaluate(READ)["theme"] == "original"
            status["active_mods"].pop("dropped_font")
            status["old_skin_art"] = True
            page.goto("about:blank")
            page.goto(url)
            now = wait("() => document.querySelector('#chg-n').textContent.includes('옛 판')")
            assert now["apply"], now
            status["old_skin_art"] = False
            for new in (["두칠 테마 스킨"], []):  # 새 판에서 스킨이 늘었으면 그대로 [적용]을 눌러 그림만 더 깔 수 있어요
                status["new_skins"] = new
                page.goto("about:blank")
                page.goto(url)
                now = wait("() => document.querySelector('#chg-n').textContent.includes('%s')" % ("새 스킨" if new else "바꾼 것이 없어요"))
                assert now["apply"] == bool(new) and now["theme"] == OPTIONS["theme"], now
            # 「두칠 테마 스킨」 카드는 스킨과 화면 글꼴을 한 벌로 고르고, 다른 카드로 가면 저절로 고른 것만 돌아와요
            took = """t => { document.querySelector(`[data-theme="${t}"]`).click(); const p = buildPayload(); return [p.theme, p.screen_font]; }"""
            assert page.evaluate(took, "original") == ["original", "malgun"]
            assert page.evaluate(took, "meok") == ["meok", "chosungu"]
            assert page.evaluate(READ)["theme"] == "meok"
            page.evaluate("() => { state.screen_font = 'own'; }")
            assert page.evaluate(took, "original") == ["original", "own"]
            assert page.evaluate(took, "meok") == ["meok", "own"]
            thanks = page.inner_text("#thanks")
            assert "디자인 허락해 준 두칠 테마 깡에게 정말 고마워!!! 깡싸에 두칠붐 와라!" in thanks, thanks
            assert page.eval_on_selector_all("#thanks a", "all => all.map(a => [a.href, a.textContent])") == [[f"https://kkangtong.xyz/posts/{n}", f"kkangtong.xyz/posts/{n}"] for n in (183981, 183837)]
            if shot := os.environ.get("TOUQI_SHOT"):
                page.set_viewport_size({"width": 1180, "height": 900})
                page.screenshot(path=shot)
            browser.close()
    finally:
        ready.set()
        done.set()
        server.shutdown()
        server.server_close()
        mod_gui.mod_manager.get_status, mod_gui.mod_manager.apply_mods, mod_gui.STATUS_CACHE_SEC = keep


def test_new_skins_are_noticed() -> None:
    import mod_manager
    from skins import shapes

    names = [s["name"] for s in shapes.usable().values()]
    with tempfile.TemporaryDirectory(prefix="touqi_new_skin_") as tmp:
        root = Path(tmp) / "Asset" / "mod"
        root.mkdir(parents=True)
        state = Path(tmp) / "state"
        state.mkdir()
        found = lambda: mod_manager.new_skins(Path(tmp), state)  # noqa: E731
        assert mod_manager.new_skins(None) == found() == [], "스킨을 안 깔았으면 알리지 않아요"
        for mode, theme, want in (("modded", "original", []), ("ko_vanilla", "princess", []), ("modded", "princess", names)):
            (state / "active-mods.json").write_text(json.dumps({"mode": mode, "options": {"theme": theme, "ingame_menu": True}}), encoding="utf-8")
            assert found() == want, "옛 스킨을 쓰다가 자동 업데이트하면 그림이 다 빠져도 알려요"
        (root / "skin_princess").mkdir()  # 옛 스킨만 깔린 게임
        assert mod_manager.new_skins(Path(tmp)) == names == ["두칠 테마 스킨"]
        (root / "skin_meok").mkdir()
        assert mod_manager.new_skins(Path(tmp)) == names
        # 폴더가 비어 있거나 그림 파일이 없어도 빠진 것으로 잡아요
        (root / "shape_maedan" / "meok").mkdir(parents=True)
        assert mod_manager.new_skins(Path(tmp)) == names
        (root / "shape_maedan" / "meok" / "a.png").write_bytes(b"x")
        assert mod_manager.new_skins(Path(tmp)) == []


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
