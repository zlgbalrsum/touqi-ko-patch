"""덮어 깔아도 모드가 켜진 채로 적히는지, 모드 창에서 고른 값이 말없이 지워지지 않는지 시험해요. 게임 폴더는 건드리지 않아요.

    python -B mods/tests/test_keep_mods.py

창 시험은 Playwright 와 Chrome(또는 Edge)이 있을 때만 숨긴 창으로 돌고, 없으면 건너뛰어요.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import mod_gui  # noqa: E402
import mods_link  # noqa: E402

OPTIONS = {"theme": "princess", "replace_eyes": True, "horror_calm": "off", "timeout_mult": 2.0, "caution_hints": True, "puzzle_moves": True,
           "font_preset": "pixel", "name_mode": "hanja", "text_outline": "standard", "cute_audio": "mute_horror", "ingame_menu": True}


def _state(root: Path, **over: object) -> Path:
    state = {"mode": "modded", "ingame_menu": True, "options": dict(OPTIONS)} | over
    (root / "active-mods.json").write_text(json.dumps(state), encoding="utf-8")
    (root / "manifest.json").write_text('{"files": []}', encoding="utf-8")
    (root / "Asset" / "mod").mkdir(parents=True, exist_ok=True)
    return root


def test_reinstall_keeps_mods_on() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_keep_") as tmp:
        root = Path(tmp)
        assert mods_link.mods_alive(_state(root), root)
        assert mods_link.keep_modded(root, "pinyin") == "", "글꼴을 안 바꾼 사람에게 「글꼴이 빠졌다」고 하면 안 돼요"
        now = json.loads((root / "active-mods.json").read_text(encoding="utf-8"))
        assert mods_link.is_modded(root) and now["options"] == OPTIONS | {"name_mode": "pinyin"}

        _state(root, options=OPTIONS | {"font_preset": "jua"})
        for _ in range(2):  # 적용을 안 누르고 두 번 덮어 깔아도 빠진 글꼴을 기억해요
            assert mods_link.keep_modded(root, "hanja") == "jua"
        assert json.loads((root / "active-mods.json").read_text(encoding="utf-8"))["options"]["font_preset"] == "pixel"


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
PICK = "() => { for (const s of ['[data-theme=night]', '[data-seg=horror_calm] [data-val=soft]', '[data-seg=cute_audio] [data-val=off]']) document.querySelector(s).click(); }"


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
            assert (now["theme"], now["horror_calm"], now["cute_audio"]) == ("princess", "off", "mute_horror") and not now["locked"], now
            assert "공주" in now["top"] and not now["apply"], now

            # 적용: 화면 값 그대로 들어가고, 하는 동안과 끝나고 다시 읽는 동안에는 못 골라요
            page.evaluate(PICK)
            shown = page.evaluate(READ)
            assert shown["theme"] == "night" and shown["say"] == "바꾼 것 3가지" and shown["apply"], shown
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

            # 고르던 것이 있는데 [설치]를 눌러도 안 지워져요
            page.evaluate("() => { document.querySelector('[data-theme=night]').click(); status.active_mods.dropped_font = ''; }")
            page.evaluate("""async () => {
              const real = fetch;
              window.fetch = (u, o) => u === "/api/job" ? Promise.resolve(new Response(JSON.stringify({kind: "설치", code: "install", status: "done", logs: []}))) : real(u, o);
              await pollJob();
              window.fetch = real;
            }""")
            assert page.evaluate(READ)["theme"] == "night"
            status["active_mods"].pop("dropped_font")
            status["old_skin_art"] = True
            page.goto("about:blank")
            page.goto(url)
            now = wait("() => document.querySelector('#chg-n').textContent.includes('옛 판')")
            assert now["apply"], now
            status["old_skin_art"] = False
            for new in (["주사"], ["또렷하게"], []):  # 새 판에서 색 스킨 · 꼴 스킨이 늘었으면 그대로 [적용]을 눌러 그림만 더 깔 수 있어요
                status["new_skins"] = new
                page.goto("about:blank")
                page.goto(url)
                now = wait("() => document.querySelector('#chg-n').textContent.includes('%s')" % ("새 스킨" if new else "바꾼 것이 없어요"))
                assert now["apply"] == bool(new) and now["theme"] == OPTIONS["theme"], now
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

    ready = [t for t in mod_manager.VALID_THEMES if t != "original"]
    usable_shapes = shapes.usable()
    with tempfile.TemporaryDirectory(prefix="touqi_new_skin_") as tmp:
        root = Path(tmp) / "Asset" / "mod"
        root.mkdir(parents=True)
        assert mod_manager.new_skins(None) == mod_manager.new_skins(Path(tmp)) == [], "스킨을 안 깔았으면 알리지 않아요"
        for t in ready[1:]:
            (root / f"skin_{t}").mkdir()
        # 꼴 스킨이 하나도 안 깔렸으면 색 스킨 1개 + 꼴 스킨 전부가 잡혀요
        assert len(mod_manager.new_skins(Path(tmp))) == 1 + len(usable_shapes)
        (root / f"skin_{ready[0]}").mkdir()
        assert set(mod_manager.new_skins(Path(tmp))) == {s["name"] for s in usable_shapes.values()}
        # 꼴 폴더가 비어 있거나 그림 파일이 없어도 빠진 것으로 잡아요
        shape_ids = list(usable_shapes)
        for sid in shape_ids[1:]:
            (root / f"shape_{sid}" / "original").mkdir(parents=True)
            (root / f"shape_{sid}" / "original" / "a.png").write_bytes(b"x")
        (root / f"shape_{shape_ids[0]}" / "original").mkdir(parents=True)
        assert mod_manager.new_skins(Path(tmp)) == [usable_shapes[shape_ids[0]]["name"]]
        (root / f"shape_{shape_ids[0]}" / "original" / "a.png").write_bytes(b"x")
        assert mod_manager.new_skins(Path(tmp)) == []


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
