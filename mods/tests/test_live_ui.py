"""실제 설정창과 가짜 모드만 이어서 미리보기·취소·저장·폭을 확인해요."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_settings import live, mod_gui, exchange, sample
import mod_manager


def test_live_ui(capture=None):
    from playwright.sync_api import sync_playwright
    status = dict(game_found=True, touqi_backup_ok=True, steam_build_ok=True, touqi_running=True,
                  default_name_mode="hanja", active_mods={"mode": "modded", "options": {"theme": "original"}})
    with tempfile.TemporaryDirectory() as folder, patch.object(mod_manager, "MOD_BACKUPS_DIR", Path(folder)/"backup"/"mods"):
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
                return route.fulfill(json=status)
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
                for w, h, zoom in [(1200, 800, 1), (360, 720, 1.5), (650, 360, 1.25), (230, 460, 2)]:
                    p = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=zoom, has_touch=w < 500,
                                         reduced_motion="reduce", forced_colors="active" if w < 300 else "none")
                    p.set_default_timeout(4000)
                    p.on("pageerror", lambda e: errors.append(str(e)))
                    p.route("**/*", respond)
                    p.goto(url+"#mods")
                    p.click("#btn-live")
                    p.wait_for_function("document.querySelector('#live-settings')?.textContent.includes('연결 요청')")
                    until = time.monotonic() + 3
                    while not server.live.active and time.monotonic() < until:
                        p.wait_for_timeout(25)
                    assert server.live.active
                    ss = "a" * 24
                    hello = game("hello", session=ss)
                    assert not hello["approved"]
                    p.click("#live-approve")
                    p.wait_for_function("document.querySelector('#live-approve').hidden")
                    assert game("hello", session=ss)["approved"]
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
                    assert p.is_disabled("#live-letterSpacing")
                    state["view"] = "ready"
                    poll()
                    p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
                    assert p.input_value("#live-letterSpacing") == "0"
                    assert p.locator(".live-dialog").get_attribute("tabindex") == "-1"
                    if w == 1200:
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
                    if w == 1200:
                        # 미리 보는 중에 잠긴 항목이 생겨도 저장 전 값과 활성 미리보기 값을 구분해요.
                        def fewer():
                            state["choices"]["textColor"].remove("mint")
                            poll()
                        changes.append(fewer)
                        p.select_option("#live-textColor", "mint")
                        p.wait_for_selector("#live-retry")
                        assert not p.is_disabled("#live-cancel")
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
                            p.screenshot(path=str(capture / f"live-{group}-{w}.png"))
                    assert count == len(server.live.schema["options"])
                    p.select_option("#live-qteMult", "3")
                    p.click("#live-puzzleMoves")
                    p.click("#live-commit")
                    p.keyboard.press("Escape")
                    assert p.is_visible("#live-settings") and p.is_disabled("#live-stop")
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
                    assert p.evaluate("document.activeElement.closest('.live-dialog') !== null")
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
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    test_live_ui(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    print("설정 창과 모의 게임 연결 · 4가지 배율과 폭, 승인·미리보기·되돌리기·저장·연결 종료 통과")
