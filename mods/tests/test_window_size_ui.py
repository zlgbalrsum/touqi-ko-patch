"""설정 창과 컴패니언 전용 창을 모의 자료로 열고, 크기를 바꾸고 다시 열어 봐요."""

import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mod_gui
import mod_manager
from companion import server as companion

STATUS = dict(game_found=True, touqi_backup_ok=True, steam_build_ok=True, touqi_running=False,
              default_name_mode="hanja", active_mods={"mode": "modded", "options": {"theme": "original"}})


def window_services(context):
    from playwright.sync_api import sync_playwright
    root = Path(context.enter_context(tempfile.TemporaryDirectory()))
    state = root / "backup" / "mods"
    context.enter_context(patch.object(mod_manager, "MOD_BACKUPS_DIR", state))
    context.enter_context(patch.object(companion.ko_patch, "mod_state_dir", return_value=state))
    context.enter_context(patch.object(companion, "detect_steam_data_dir", return_value=None))
    context.enter_context(patch.object(companion.AssetResolver, "_load_pack_index", return_value=None))
    context.enter_context(patch.object(companion.CompanionHandler, "log_message", return_value=None))
    urls = []
    for server in (mod_gui.create_server(port=0)[0], companion.create_server(0, touqi_dir=root, data_dir=root/"mock")):
        context.callback(server.server_close)
        context.callback(server.shutdown)
        urls.append(f"http://127.0.0.1:{server.server_port}/")
        threading.Thread(target=server.serve_forever, daemon=True).start()
    errors, posts = [], []

    def respond(route):
        req = route.request
        if not req.url.startswith(tuple(urls)):
            errors.append("외부 요청")
            return route.abort()
        path = urlsplit(req.url).path
        if req.method == "POST":
            posts.append(path)
            if path != "/api/look":
                return route.abort()
        if path == "/api/status":
            return route.fulfill(json=STATUS)
        if path == "/api/job":
            return route.fulfill(json={"running": False, "status": "done", "logs": []})
        if path == "/api/health":
            return route.fulfill(json={"counts": {"speakers": 0, "terms": 0, "notes": 0, "bgm": 0}, "steam_connected": False})
        if path.startswith("/data/"):
            return route.fulfill(json={"stories": [], "chapters": [], "speakers": [], "bgm": [], "terms": [],
                                       "meta": {"by_kind": {}, "total_stories": 0}, "endings": [], "cgs": [],
                                       "bgs": [], "voice": []})
        if path.startswith("/api/") and path != "/api/look":
            return route.fulfill(json={})
        route.continue_()

    pw = context.enter_context(sync_playwright())
    browser = pw.chromium.launch(channel="msedge", headless=True, ignore_default_args=["--hide-scrollbars"], args=[
        "--mute-audio", "--disable-background-networking", "--window-size=1100,730", "--screen-info={0,0 1720x992}"])
    context.callback(browser.close)

    return browser, urls, respond, errors, posts


def test_popup_ui(capture=None):
    with ExitStack() as context:
        browser, urls, respond, errors, posts = window_services(context)
        def pick(page):
            page.click("#btn-look,#btn-settings")
            page.click("#window-size .window-toggle")
            page.wait_for_selector("#window-size .pri:enabled")
            return page.locator("#window-size")

        def verify(page, size):
            page.wait_for_function("s=>Math.abs(outerWidth-s[0])<=2&&Math.abs(outerHeight-s[1])<=2", arg=size)

        browser_context = browser.new_context(no_viewport=True, reduced_motion="reduce")
        context.callback(browser_context.close)
        browser_context.set_default_timeout(5000)
        browser_context.on("page", lambda p: p.on("pageerror", lambda e: errors.append(str(e))))
        browser_context.route("**/*", respond)
        for index, url in enumerate(urls):
            host = browser_context.new_page()
            host.goto(url)
            parent = host.evaluate("[outerWidth,outerHeight,screenX,screenY]")
            panel = pick(host)
            assert panel.locator("option").count() == 24
            panel.locator("select").select_option("custom")
            panel.locator("[aria-label=가로]").fill("832")
            panel.locator("[aria-label=세로]").fill("609")
            panel.locator(".switch").click()
            with browser_context.expect_page() as opened:
                panel.locator(".pri").click()
            other = opened.value
            other.wait_for_url(url + "**")
            verify(other, [832, 609])
            controls = pick(other)
            assert controls.locator(".switch").get_attribute("aria-checked") == "true"
            for key, size in [("440x700", [440, 700]), ("1280x720", [1280, 720]), ("3840x2160", [1720, 992])]:
                controls.locator("select").select_option(key)
                controls.locator(".pri").click()
                verify(other, size)
                if size[0] == 440:
                    other.wait_for_function("""() => document.querySelector('.window-toggle').getBoundingClientRect().top >=
                        document.querySelector('.dialog .win-head').getBoundingClientRect().bottom - 1""")
                if capture and size[0] == 440:
                    other.screenshot(path=str(capture / f"pane-{index}.png"))
            other.evaluate("resizeTo(940,660)")
            other.wait_for_timeout(500)
            verify(other, [1720, 992])
            controls.locator("select").select_option("800x600")
            controls.locator(".switch").click()
            controls.locator(".pri").click()
            verify(other, [800, 600])
            # F11 전체 화면과 작업표시줄 밖의 최대화 테두리가 저장한 기본 크기를 지우지 않아요.
            other.evaluate("""() => {
              const real = window.matchMedia.bind(window);
              window.matchMedia = q => q === '(display-mode: fullscreen)' ? {matches:true} : real(q);
              window.restoreMedia = () => {window.matchMedia = real};
              window.resizeTo(900,700);
            }""")
            other.wait_for_timeout(400)
            assert "800 × 600" in controls.locator(".window-toggle").inner_text()
            other.evaluate("""() => {
              restoreMedia();
              const saved = ['outerWidth','outerHeight'].map(k => [k,Object.getOwnPropertyDescriptor(window,k)]);
              window.restoreSize = () => saved.forEach(([k,desc]) => Object.defineProperty(window,k,desc));
              Object.defineProperty(window,'outerWidth',{value:screen.availWidth+16, configurable:true});
              Object.defineProperty(window,'outerHeight',{value:screen.availHeight+16, configurable:true});
              dispatchEvent(new Event('resize'));
            }""")
            other.wait_for_function("document.querySelector('.window-toggle').textContent.includes('화면에 맞춤')")
            pane = other.evaluate("fetch('/api/look').then(r=>r.json()).then(x=>x.windowSize)")
            assert pane["fit"] and [pane["width"], pane["height"]] == [800,600]
            other.evaluate("() => restoreSize()")
            size = [920 + index * 80, 650 + index * 45]
            other.evaluate("s=>resizeTo(...s)", size)
            verify(other, size)
            other.wait_for_function("s=>document.querySelector('.window-toggle').textContent.includes(s.join(' × '))", arg=size)
            other.close()
            assert host.evaluate("[outerWidth,outerHeight,screenX,screenY]") == parent
            host.wait_for_function("s=>document.querySelector('.window-toggle').textContent.includes(s.join(' × '))", arg=size)
            panel.locator("select").select_option("1152x864")
            with browser_context.expect_page() as second:
                panel.locator(".pri").click()
            again = second.value
            again.wait_for_url(url + "**")
            verify(again, [1152, 864])
            host.wait_for_function("document.querySelector('.window-toggle').textContent.includes('1152 × 864')")
            again.close()
            host.reload()
            panel = pick(host)
            assert "1152 × 864" in panel.locator(".window-toggle").inner_text()
            host.evaluate("window.open = () => null")
            count = len(posts)
            panel.locator("select").select_option("1600x900")
            panel.locator(".switch").click()
            panel.locator(".pri").click()
            host.evaluate("window.dispatchEvent(new Event('focus'))")
            host.wait_for_timeout(400)
            assert "차단" in panel.locator("[role=status]").inner_text()
            assert panel.locator("select").input_value() == "1600x900"
            assert panel.locator(".switch").get_attribute("aria-checked") == "true"
            assert count == len(posts)
            host.keyboard.press("Escape")
            assert not host.locator(".dialog").count()
            host.close()
        assert not errors, errors
        assert posts and set(posts) == {"/api/look"}


if __name__ == "__main__":
    test_popup_ui()
    print("[PASS] 부모 탭 보존·전용 창 열기·고정과 해제·수동 조절·저장·차단 안내·닫기")
