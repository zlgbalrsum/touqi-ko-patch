"""실제 설정창과 가짜 모드만 이어서 미리보기·취소·저장·폭을 확인해요."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_settings import live, mod_gui, exchange, sample
import mod_manager
from companion import server as companion


def test_shared_paper():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "gui").mkdir()
        (root / "ingame").mkdir()
        shutil.copyfile(mod_gui.GUI_DIR / "gui.css", root / "gui" / "gui.css")
        palettes = mod_manager.settings.palettes()
        palette = next(p for p in palettes["palettes"] if p["id"] == "meok")
        # Changing only the game palette must change both windows.
        palette["shape"].update(accent="#b52b12", accentText="#ffad97")
        (root / "ingame" / "palettes.json").write_text(json.dumps(palettes), encoding="utf-8")
        with patch.object(mod_gui, "MODS_DIR", root), patch.object(companion, "MODS_ROOT", root), \
                patch.object(mod_manager, "MOD_BACKUPS_DIR", root / "backup" / "mods"):
            css = companion.paper_style().decode("utf-8")
            assert css.count("--sk-") == 8 and css.count(":polygon(") == 6
            for page in (mod_gui._page(), css):
                assert "--sk-scarlet:#b52b12" in page and "--sk-lit:#ffad97" in page
        with patch.object(companion, "MODS_ROOT", root / "missing"):
            assert b"--sk-ground:var(--strip)" in companion.paper_style()


def test_live_ui(capture=None):
    from playwright.sync_api import sync_playwright
    status = dict(game_found=True, touqi_backup_ok=True, steam_build_ok=True, touqi_running=True,
                  default_name_mode="hanja", active_mods={"mode": "modded", "options": {"theme": "original"}})
    scanning, release_scan = threading.Event(), threading.Event()
    def delayed_status(**_kwargs):
        scanning.set()
        if not release_scan.wait(12):
            raise TimeoutError("The first PC link must open while the status scan is still running.")
        return status

    with tempfile.TemporaryDirectory() as folder, patch.object(mod_manager, "MOD_BACKUPS_DIR", Path(folder)/"backup"/"mods"), \
            patch.object(mod_manager, "get_status", delayed_status):
        server, url = mod_gui.create_server()
        server.live = live.LiveLink(0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        errors, changes, posted = [], [], []

        def respond(route):
            req = route.request
            if not req.url.startswith(url):
                errors.append("외부 요청")
                return route.abort()
            end = req.url[len(url):].split("?")[0]
            if end == "api/status":
                return route.continue_() if w == 1200 else route.fulfill(json=status)
            if end == "api/job":
                return route.fulfill(json={"running": False, "status":"done", "kind":"", "logs":[]})
            if req.method == "POST" and end != "api/live":
                errors.append(end)
                return route.abort()
            if end == "api/live":
                posted.append(req.post_data_json["action"])
            if end == "api/live" and changes and req.post_data_json.get("action") == "preview":
                changes.pop(0)()
            return route.continue_()

        def game(action, **values):
            path = live.PREFIX + action + "?" + urlencode(values)
            code, reply = exchange(server.live._http.server_port, path)
            assert code == 200, code
            return reply

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True, ignore_default_args=["--hide-scrollbars"],
                                             args=["--mute-audio", "--disable-background-networking"])
                for w, h, zoom, touch, contrast in [
                    (1200, 800, 1, False, False), (360, 720, 1.5, True, False), (650, 360, 1.25, False, False),
                    (230, 460, 1, False, False), (230, 360, 1, False, False), (230, 460, 2, True, True),
                ]:
                    shot = f"{w}x{h}-normal" if w == 230 and not contrast else str(w)
                    p = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=zoom, has_touch=touch,
                                         reduced_motion="reduce", forced_colors="active" if contrast else "none")
                    p.set_default_timeout(4000)
                    p.on("pageerror", lambda e: errors.append(str(e)))
                    p.route("**/*", respond)
                    p.goto(url+"#mods")
                    if w == 1200:
                        until = time.monotonic() + 3
                        while not scanning.is_set() and time.monotonic() < until:
                            p.wait_for_timeout(20)
                        assert scanning.is_set() and not p.evaluate("loaded")
                    p.click("#btn-live")
                    p.wait_for_function("document.querySelector('#live-settings')?.textContent.includes('연결 요청')")

                    def wait_link(active=True):
                        until = time.monotonic() + 3
                        while server.live.active != active and time.monotonic() < until:
                            p.wait_for_timeout(25)
                        assert server.live.active == active

                    def check_stage(name):
                        p.evaluate('document.fonts.ready')
                        assert p.locator(".live-dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                        assert p.evaluate("""() => {
                            const dlg = document.querySelector('.live-dialog');
                            const msg = document.querySelector('#live-status').getBoundingClientRect();
                            return dlg.contains(document.activeElement) &&
                                msg.top >= dlg.querySelector('.win-head').getBoundingClientRect().bottom - 1 &&
                                msg.bottom <= dlg.getBoundingClientRect().bottom + 1;
                        }"""), (name, w)
                        if capture:
                            p.screenshot(path=str(capture / f"live-{name}-{shot}.png"))
                        if (w, h) == (230, 360) and name in {"request", "confirm"}:
                            p.set_viewport_size({"width": 180, "height": 320})
                            assert p.locator(".live-dialog").evaluate("""el =>
                                el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1
                            """), (name, "180×320")
                            p.set_viewport_size({"width": w, "height": h})

                    assert not p.is_visible("#live-approve")
                    check_stage("waiting")
                    wait_link()
                    ss = "a" * 18 + "3af702"
                    hello = game("hello", session=ss)
                    assert not hello["approved"]
                    p.wait_for_selector("#live-approve")
                    mark = p.locator("#live-mark")
                    assert mark.inner_text() == ss[-6:]
                    assert mark.evaluate("""el => {
                        const r = el.getBoundingClientRect(), btn = document.querySelector('#live-approve').getBoundingClientRect();
                        return parseFloat(getComputedStyle(el).fontSize) >= (innerWidth >= 320 ? 32 : 22)
                            && r.left >= 0 && r.right <= innerWidth && r.bottom < btn.top && btn.bottom <= innerHeight;
                    }"""), w
                    check_stage("request")
                    approve = p.locator("#live-approve").bounding_box()
                    tap = p.touchscreen.tap if touch else p.mouse.click
                    point = (approve["x"] + 12, approve["y"] + approve["height"] / 2)
                    if w == 1200:
                        p.keyboard.press("Tab")
                        assert p.evaluate("document.activeElement.textContent === '취소'")
                        p.keyboard.press("Tab")
                        assert p.evaluate("document.activeElement.id === 'live-approve'")
                        p.keyboard.press("Enter")
                    else:
                        tap(*point)
                    p.wait_for_function("document.querySelector('#live-approve').hidden")
                    assert mark.inner_text() == ss[-6:] and "연결 확인" in p.inner_text("#live-status")
                    # 창이 좁아도 승인 자리를 다시 누르면 연결이 끊기지 않아야 해요.
                    tap(*point)
                    assert p.is_visible("#live-mark"), ("허용 자리에 연결 끊기", w, zoom)
                    leave = p.locator(".live-prompt .btn").first.bounding_box()
                    assert leave["x"] + leave["width"] <= approve["x"], ("단추 겹침", w, h, zoom)
                    check_stage("confirm")
                    assert game("hello", session=ss)["approved"]
                    if w == 1200:
                        assert not p.evaluate("loaded")
                        release_scan.set()
                        p.wait_for_function("loaded")
                        assert p.is_visible("#live-mark")
                    address = dict(session=ss, server=hello["server"])
                    state = sample(server.live)

                    def poll():
                        return game("poll", **address, state=json.dumps(state))

                    def ack(pkt):
                        game("ack", **address, id=pkt["id"], result="ok")
                        assert poll()["id"] == 0

                    def receive(action, patch=None):
                        until = time.monotonic() + 3
                        while True:
                            packet = poll()
                            if packet.get("action") == action and (patch is None or packet["patch"] == patch):
                                return packet
                            assert time.monotonic() < until, (action,packet)
                            p.wait_for_timeout(20)

                    state["view"] = "editing"
                    poll()
                    p.wait_for_selector("#live-letterSpacing")
                    # 막대와 펼침 목록이 윈도우 기본 모양으로 돌아가지 않아요
                    assert p.evaluate("[...document.querySelectorAll('.live-slider input')].every(e => getComputedStyle(e).appearance === (matchMedia('(forced-colors: active)').matches ? 'auto' : 'none'))")
                    assert p.evaluate("""matchMedia('(forced-colors: active)').matches || !CSS.supports('appearance', 'base-select') ||
                        getComputedStyle(document.querySelector('.live-row select')).appearance === 'base-select'""")
                    assert p.is_disabled("#live-letterSpacing")
                    assert not mark.text_content() and "설정으로" in p.inner_text("#live-status")
                    check_stage("locked")
                    state["view"] = "ready"
                    poll()
                    p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
                    check_stage("ready")
                    assert p.input_value("#live-letterSpacing") == "0"
                    assert p.locator(".live-dialog").get_attribute("tabindex") == "-1"
                    if w == 1200:
                        # 같은 답이 다시 와도 고른 숫자, 포커스와 읽기용 안내를 유지해요.
                        p.focus("#live-letterSpacing")
                        selected = p.evaluate("""() => {
                            const box = document.querySelector('.live-parts');
                            const value = document.querySelector('#live-letterSpacing').nextElementSibling;
                            const range = document.createRange();
                            range.selectNodeContents(value);
                            const selection = window.getSelection();
                            selection.removeAllRanges(); selection.addRange(range);
                            window.idleChanges = 0;
                            window.idleWatch = new MutationObserver(m => window.idleChanges += m.length);
                            window.idleWatch.observe(box, {subtree:true, childList:true, attributes:true});
                            return selection.toString();
                        }""")
                        until = time.monotonic() + 3
                        reads = posted.count("read")
                        # 앞 응답을 처리한 뒤에만 다음 읽기를 보내요.
                        while posted.count("read") < reads + 2 and time.monotonic() < until:
                            p.wait_for_timeout(25)
                        assert posted.count("read") >= reads + 2
                        assert p.evaluate("() => {idleWatch.disconnect(); return idleChanges}") == 0
                        assert selected and p.evaluate("getSelection().toString()") == selected
                        assert p.evaluate("document.activeElement.id") == "live-letterSpacing"
                        # 게임에서 다른 값을 먼저 저장했을 때 연결은 유지하고 새 값부터 다시 골라요.
                        def elsewhere():
                            state["revision"] += 1
                            state["values"]["warm"] = 4
                            poll()
                        changes.append(elsewhere)
                        p.select_option("#live-textColor", "mint")
                        p.wait_for_selector("#live-retry")
                        assert p.is_visible("#live-settings")
                        p.click("#live-retry")
                        command = receive("preview")
                        assert command["patch"] == {"textColor": "mint"}
                        state["view"] = "preview"
                        state["values"].update(command["patch"])
                        ack(command)
                        p.click("#live-cancel")
                        command = receive("cancel")
                        state["view"] = "ready"
                        state["values"]["textColor"] = "auto"
                        ack(command)
                        p.wait_for_function("document.querySelector('#live-settings [role=status]').textContent.includes('돌렸어요')")
                    p.focus("#live-letterSpacing")
                    p.keyboard.press("ArrowLeft")
                    p.keyboard.press("ArrowRight")
                    assert p.evaluate("document.activeElement.id") == "live-letterSpacing"
                    p.keyboard.press("ArrowRight")
                    p.keyboard.press("ArrowRight")
                    command = receive("preview", {"letterSpacing": 2})
                    assert command["action"] == "preview" and command["patch"] == {"letterSpacing": 2}, command
                    state["view"] = "preview"
                    state["values"].update(command["patch"])
                    ack(command)
                    p.wait_for_function("document.querySelector('#live-settings [role=status]').textContent.includes('미리 보여요')")
                    pick = p.locator("#live-textColor")
                    if pick.evaluate("e => getComputedStyle(e).appearance") == "base-select":
                        # 목록을 연 채 Escape를 누르면 목록만 닫히고 연결과 미리 보던 값은 그대로예요.
                        closes = posted.count("close")
                        pick.click()
                        p.wait_for_function("document.querySelector('#live-textColor:open')")
                        p.keyboard.press("Escape")
                        p.wait_for_timeout(120)
                        assert p.locator(".live-dialog").count() == 1, (w, "창까지 닫힘")
                        assert not p.evaluate("!!document.querySelector('select:open')")
                        assert posted.count("close") == closes and poll().get("action") != "disconnect"
                        assert p.input_value("#live-letterSpacing") == "2"
                    if w == 1200:
                        # 미리 보는 중에 잠긴 항목이 생겨도 저장 전 값과 활성 미리보기 값을 구분해요.
                        def fewer():
                            state["choices"]["textColor"].remove("mint")
                            poll()
                        changes.append(fewer)
                        p.select_option("#live-textColor", "mint")
                        p.wait_for_selector("#live-retry")
                        assert not p.is_disabled("#live-cancel")
                        assert p.is_disabled("#live-retry")
                        assert p.is_disabled('#live-textColor option[value="mint"]')
                        assert p.input_value("#live-letterSpacing") == "2"
                        assert p.input_value("#live-textColor") == "auto"
                    p.select_option("#live-textColor", "warm")
                    command = receive("preview")
                    assert command["patch"] == {"letterSpacing": 2, "textColor": "warm"}, command
                    state["values"].update(command["patch"])
                    ack(command)
                    p.click("#live-cancel")
                    command = receive("cancel")
                    assert command["action"] == "cancel", command
                    state = dict(sample(server.live), revision=state["revision"])
                    ack(command)
                    p.wait_for_function("document.querySelector('#live-settings [role=status]').textContent.includes('돌렸어요')")
                    assert p.input_value("#live-letterSpacing") == "0"
                    assert p.input_value("#live-textColor") == "auto"
                    assert not p.is_disabled('#live-textColor option[value="mint"]')
                    count = 0
                    for group in ["text", "skin", "effect", "screen", "ease"]:
                        p.click('[data-group="' + group + '"]')
                        assert p.locator(".dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (w,group)
                        count += p.locator(".live-row").evaluate_all("""rows => rows.filter(row => {
                            const label = row.querySelector('label'), input = label?.control;
                            return input?.getAttribute('aria-label') && (input.type === 'range' ||
                                input.tagName === 'SELECT' || (input.getAttribute('role') === 'switch' &&
                                input.hasAttribute('aria-checked')));
                        }).length""")
                        poll()
                        if capture and group in {"text", "effect"}:
                            p.evaluate('document.fonts.ready')
                            p.screenshot(path=str(capture / f"live-{group}-{shot}.png"))
                    assert count == len(server.live.schema["options"])
                    p.select_option("#live-qteMult", "3")
                    p.click("#live-puzzleMoves")
                    if capture:
                        p.screenshot(path=str(capture / f"live-edited-{shot}.png"))
                    p.click("#live-commit")
                    p.keyboard.press("Escape")
                    assert p.is_visible("#live-settings") and p.is_disabled("#live-stop")
                    if w == 1200:
                        # Disabled selects are skipped while a save is in progress.
                        p.focus('[data-group="ease"]')
                        p.keyboard.press("Tab")
                        assert p.evaluate("document.activeElement.dataset.group === 'skin'")
                        p.keyboard.press("Shift+Tab")
                        assert p.evaluate("document.activeElement.dataset.group === 'ease'")
                    command = receive("commit")
                    assert command["action"] == "commit" and command["patch"] == {"qteMult":3,"puzzleMoves":True}, command
                    if w == 230:
                        previous = posted.count("close")
                        p.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
                        assert not p.locator(".live-dialog").count()
                        p.wait_for_timeout(150)
                        assert posted.count("close") == previous
                        assert poll()["id"] == command["id"]
                        state["values"].update(command["patch"])
                        state["revision"] += 1
                        ack(command)
                        game("bye", **address)
                        p.close()
                        continue
                    if w == 1200:
                        game("ack", **address, id=command["id"], result="failed")
                        state["view"] = "ready"
                        poll()
                        p.wait_for_selector("#live-retry")
                        assert p.input_value("#live-qteMult") == "1"
                        p.click("#live-retry")
                        p.click("#live-commit")
                        command = receive("commit")
                        assert command["action"] == "commit" and command["patch"] == {"qteMult":3,"puzzleMoves":True}, command
                    state["values"].update(command["patch"])
                    state["revision"] += 1
                    ack(command)
                    p.wait_for_function("document.querySelector('#live-settings [role=status]').textContent.includes('저장했어요')")
                    assert p.input_value("#live-qteMult") == "3"
                    assert p.is_disabled("#live-commit")
                    check_stage("saved")
                    if w == 650:
                        game("bye", **address)
                        p.wait_for_selector(".live-intro .btn")
                        assert p.evaluate("document.activeElement.textContent === '다시 연결'")
                        check_stage("disconnected")
                        p.keyboard.press("Enter")
                        wait_link()
                        assert not game("hello", session="b" * 24)["approved"]
                        p.wait_for_selector("#live-approve")
                        assert mark.inner_text() == "bbbbbb"
                        p.locator(".live-prompt .btn").first.click()
                        wait_link(False)
                        assert p.evaluate("document.activeElement.id === 'btn-live'")
                        p.close()
                        continue
                    p.keyboard.press("Escape")
                    assert not p.locator(".live-dialog").count()
                    assert p.evaluate("document.activeElement.id") == "btn-live"
                    close = receive("disconnect")
                    assert close["action"] == "disconnect", close
                    game("ack", **address, id=close["id"], result="ok")
                    p.close()
                browser.close()
            assert not errors, errors
        finally:
            release_scan.set()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    test_shared_paper()
    test_live_ui(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    print("설정 창과 모의 게임 연결 · 6가지 화면 조건, 승인·미리보기·되돌리기·저장·연결 종료 통과")
