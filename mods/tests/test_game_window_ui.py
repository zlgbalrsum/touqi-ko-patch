"""무음 모의 화면에서 게임 창과 설정 창을 구별하고 크기 조절·닫기까지 확인해요."""

import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mod_gui
import mod_manager


def test_game_size_ui(capture=None):
    from playwright.sync_api import sync_playwright

    status = dict(game_found=True, touqi_backup_ok=True, steam_build_ok=True, touqi_running=True,
                  default_name_mode="hanja", active_mods={"mode": "modded", "options": {"theme": "original"}})
    sent, errors = [], []
    with tempfile.TemporaryDirectory() as folder, patch.object(mod_manager, "MOD_BACKUPS_DIR", Path(folder)/"backup"/"mods"):
        server, _ = mod_gui.create_server(port=0)
        url = f"http://127.0.0.1:{server.server_port}/"
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def respond(route):
            req = route.request
            if not req.url.startswith(url):
                errors.append("외부 요청")
                return route.abort()
            end = req.url[len(url):].split("?")[0]
            if req.method == "POST":
                if end != "api/game-window":
                    errors.append(end)
                    return route.abort()
                body = req.post_data_json
                sent.append(body)
                action = body["action"]
                if action == "read":
                    return route.fulfill(status=400, json={"error": "두칠을 창 모드로 열어 주세요."})
                width = 960 if action == "restore" else body["width"]
                height = 540 if action == "restore" else body["height"]
                if action == "fit":
                    width, height = 1776, 999
                return route.fulfill(json={"width": width, "height": height, "restore": action != "restore"})
            if end == "api/status":
                return route.fulfill(json=status)
            if end == "api/job":
                return route.fulfill(json={"running": False, "status": "done", "kind": "", "logs": []})
            return route.continue_()

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True, ignore_default_args=["--hide-scrollbars"], args=["--mute-audio", "--disable-background-networking"])
                for w, h, dpi in [(1100, 790, 1), (360, 640, 1.5), (720, 360, 1.25), (195, 410, 2)]:
                    page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=dpi,
                                            has_touch=w < 720, reduced_motion="reduce")
                    page.set_default_timeout(5000)
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.route("**/*", respond)
                    page.goto(url+"#home")
                    page.click("#btn-game-size")
                    panel = page.locator("#game-size")
                    note = panel.locator("[role=status]")
                    page.wait_for_function("document.querySelector('#game-size [role=status]').textContent.includes('창 모드')")
                    assert panel.locator(".switch").get_attribute("aria-checked") == "true"
                    assert not panel.locator("input").first.is_visible()
                    apply = panel.locator(".pri")
                    apply.click()
                    page.wait_for_function("document.querySelector('#game-size [role=status]').textContent.includes('1776')")
                    assert sent[-1] == {"action": "fit", "aspect": True, "width": 960, "height": 540}
                    panel.locator("select").select_option("80")
                    inputs = panel.locator("input")
                    assert [x.input_value() for x in inputs.all()] == ["1280", "720"]
                    inputs.first.fill("1600")
                    assert inputs.last.input_value() == "900"
                    inputs.last.fill("1080")
                    assert inputs.first.input_value() == "1920"
                    inputs.last.press("Enter")
                    page.wait_for_function("document.querySelector('#game-size [role=status]').textContent.includes('1920')")
                    assert sent[-1] == {"action": "apply", "aspect": True, "width": 1920, "height": 1080}
                    assert page.locator(".dialog").evaluate("e=>e.scrollWidth <= e.clientWidth + 1"), w
                    if capture:
                        page.evaluate("document.fonts.ready")
                        page.screenshot(path=str(capture / f"game-{w}.png"))
                    panel.locator(".switch").click()
                    inputs.first.fill("815")
                    inputs.last.fill("710")
                    apply.click()
                    page.wait_for_function("document.querySelector('#game-size [role=status]').textContent.includes('815')")
                    assert sent[-1] == {"action": "apply", "aspect": False, "width": 815, "height": 710}
                    count = len(sent)
                    inputs.first.fill("319")
                    apply.click()
                    assert len(sent) == count
                    panel.locator(".btn:not(.pri)").click()
                    page.wait_for_function("document.querySelector('#game-size [role=status]').textContent.includes('960')")
                    assert sent[-1] == {"action": "restore"}
                    # 펼친 목록은 목록만 닫혀요. 창까지 닫히면 고르던 값이 사라져요.
                    pick = panel.locator("select")
                    if pick.evaluate("e => getComputedStyle(e).appearance") == "base-select":
                        for way in ("Escape", "바깥", "Shift+Tab", "Tab"):
                            pick.click()
                            page.wait_for_function("document.querySelector('#game-size select:open')")
                            if way == "바깥":
                                page.mouse.click(2, 2)
                            else:
                                page.keyboard.press(way)
                            page.wait_for_timeout(120)
                            assert page.locator(".dialog").count() == 1, (w, way, "창까지 닫힘")
                            assert not page.evaluate("!!document.querySelector('select:open')"), (w, way, "목록이 남음")
                            assert page.evaluate("document.querySelector('.dialog').contains(document.activeElement)"), (w, way)
                    page.keyboard.press("Escape")
                    assert not page.locator(".dialog").count()
                    assert page.evaluate("document.activeElement.id") == "btn-game-size"
                    page.click("#btn-look")
                    page.click(".window-toggle")
                    assert page.is_visible("#window-size")
                    assert not page.locator("#game-size").count()
                    assert page.locator("#window-size option").count() == 24
                    page.keyboard.press("Escape")
                    assert not page.locator(".dialog").count()
                    page.close()
                browser.close()
            assert not errors, errors[:3]
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    test_game_size_ui()
    print("[PASS] 게임 창과 모드 설정 창 네 크기에서 조절·되돌리기·닫기를 확인했어요.")
