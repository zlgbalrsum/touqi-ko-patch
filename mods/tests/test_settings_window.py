"""브라우저에서 설정 창만 열어요. 설치와 게임·컴패니언 실행은 전부 모의 응답이에요."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

MODS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODS))
import mod_gui  # noqa: E402


def test_settings_window() -> None:
    from playwright.sync_api import sync_playwright
    server, _ = mod_gui.create_server(port=0)
    url = f"http://127.0.0.1:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    status = dict(game_found=True, touqi_backup_ok=True, steam_build_ok=True, default_name_mode="hanja",
                  active_mods={"mode": "modded", "options": {"theme": "original", "screen_font": "malgun", "replace_eyes": True}})
    sent: list[tuple[str, dict]] = []
    errors: list[str] = []

    def reply(route):
        req, end = route.request, route.request.url.split("/")[-1].split("?")[0]
        if not req.url.startswith(url):
            errors.append("외부 요청")
            route.abort()
        elif req.method == "POST":
            sent.append((end, req.post_data_json))
            route.fulfill(json={"ok": True})
        elif end == "status":
            route.fulfill(json=status)
        elif end == "job":
            route.fulfill(json={"running": False, "status": "done", "kind": "적용", "code": "apply", "logs": []})
        elif end == "look":
            route.fulfill(json={"hue": "jusa", "tone": "auto"})
        else:
            route.continue_()

    visible = """e => {
      const {left,top,width,height} = e.getBoundingClientRect();
      const right = left + width - 2, bottom = top + height - 2;
      return [[left+2,top+2],[right,bottom],[(left+right)/2,(top+bottom)/2]]
        .every(([x,y]) => e.contains(document.elementFromPoint(x,y)));
    }"""
    try:
        with sync_playwright() as play:
            for channel in ["msedge", "chrome", None]:
                try:
                    browser = play.chromium.launch(channel=channel, headless=True, ignore_default_args=["--hide-scrollbars"], args=["--mute-audio"])
                    break
                except Exception:  # 브라우저 설치가 다르면 다음 후보를 써요.
                    if channel is None:
                        raise
            for w, h in [(1392, 1040), (1180, 650), (1024, 520), (595, 530), (390, 844), (320, 640), (740, 360)]:
                page = browser.new_page(viewport={"width": w, "height": h}, has_touch=w < 901, reduced_motion="reduce")
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route("**/*", reply)
                if w == 390:
                    # 진행 상태를 아직 모를 때는 기존 작업과 겹치지 않게 막아요.
                    page.add_init_script("""{
                      const send = window.fetch.bind(window);
                      let first = true;
                      window.fetch = (path, opts) => {
                        if (first && path === "/api/job") {
                          first = false;
                          return new Promise(end => { window.resumeJobCheck = () => end(send(path, opts)); });
                        }
                        return send(path, opts);
                      };
                    }""")
                page.goto(url + "#mods")
                if w == 390:
                    page.wait_for_function("() => typeof resumeJobCheck === 'function'")
                    assert page.is_disabled("#btn-install") and page.is_disabled("[data-theme=meok]")
                    page.evaluate("() => resumeJobCheck()")
                page.wait_for_selector("[data-theme=original][aria-checked=true]:enabled")
                page.evaluate("() => document.fonts.ready")
                assert page.evaluate("() => document.fonts.check('24px \"Touqi Brush\"','두칠')")
                assert page.evaluate("() => document.querySelector('.tab svg.lantern').getBoundingClientRect().height <= 32")
                assert page.evaluate("() => document.querySelectorAll('.tab').length") == 4
                assert page.is_disabled("#btn-apply")
                for face, words in [("Touqi Print", "원작"), ("Touqi Title", "頭七")]:
                    assert page.evaluate("([face, words]) => document.fonts.check('24px ' + JSON.stringify(face), words)", [face, words])
                page.click("[data-theme=meok]")
                assert page.evaluate("() => buildPayload().screen_font") == "chosungu"
                page.click("#btn-revert")
                assert page.get_attribute("[data-theme=original]", "aria-checked") == "true"
                if w in (390, 1392):
                    # 아이콘뿐 아니라 행 이름으로도 열고 Esc로 닫을 수 있어요.
                    help_button = page.locator(".opt:has(#opt-replace-eyes) .help")
                    if w == 390:
                        help_button.tap()
                    else:
                        help_button.hover()
                    page.wait_for_selector("#patch-help")
                    assert help_button.get_attribute("aria-expanded") == "true"
                    page.keyboard.press("Escape")
                    assert not page.is_visible("#patch-help")
                    page.click("[data-tab=home]")
                    page.click("[data-name=pinyin]")
                    page.click("[data-tab=mods]")
                    page.click("[data-theme=meok]")
                    page.click("#btn-revert")
                    assert page.evaluate("() => state.name_mode") == "pinyin"
                    assert page.evaluate("() => document.querySelector('.pv:not([hidden]) i').textContent") == "리위팅"
                page.click("#more > summary")
                if w in (390, 1180):
                    # 화면 글꼴을 직접 눌렀다면 같은 값이어도 스킨의 기본 글꼴보다 먼저예요.
                    page.click("[data-seg=screen_font] [data-val=malgun]")
                    page.click("[data-theme=meok]")
                    assert page.evaluate("() => state.screen_font") == "malgun"
                    assert page.is_visible("[data-scene=meok]") and not page.is_visible("[data-scene=original]")
                    assert page.locator("#chg-t").inner_text() == "스킨"
                    page.click("#btn-revert")
                    assert page.is_visible("[data-scene=original]")
                page.focus("#btn-own-font")
                page.wait_for_function(f"() => ({visible})(document.querySelector('#btn-own-font'))")
                assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
                page.click("[data-seg=timeout_mult] [data-val='3']")
                page.click("[data-theme=meok]")
                page.click("#opt-replace-eyes")
                page.click("#btn-apply")
                page.wait_for_selector("#job:not([hidden])")
                assert sent[-1][0] == "apply" and sent[-1][1]["timeout_mult"] == 3 and not sent[-1][1]["replace_eyes"]
                page.click("#btn-close-job")
                for tab in ("comp", "home", "undo"):
                    page.click(f"[data-tab={tab}]")
                    assert page.is_visible(f"#tab-{tab}") and not page.is_visible(".applybar")
                    assert page.evaluate("() => document.querySelector('.pages').scrollTop") == 0
                page.click("#btn-restore-orig")
                page.wait_for_selector("[role=alertdialog]")
                page.keyboard.press("Escape")
                assert not page.is_visible("[role=alertdialog]")
                page.focus("[data-tab=undo]")
                page.keyboard.press("ArrowLeft")
                assert page.get_attribute("[data-tab=mods]", "aria-selected") == "true"
                assert not errors, errors[:4]
                page.close()
            # 모드를 처음 켜는 사람: 스킨만 골랐으면 다른 편의가 함께 들어가지 않아요.
            status["active_mods"] = {}
            page = browser.new_page(viewport={"width": 1180, "height": 650}, reduced_motion="reduce")
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", reply)
            page.goto(url + "#mods")
            page.wait_for_selector("[data-theme=meok]:enabled")
            page.click("[data-theme=meok]")
            assert page.locator("#chg-t").inner_text() == "스킨 · 화면 글꼴"
            page.click("#btn-apply")
            page.wait_for_selector("#job:not([hidden])")
            first = sent.pop()[1]
            defaults = mod_gui.mod_manager.settings.default_cfg()
            assert {k: first[k] for k in ("horror_calm", "timeout_mult", "caution_hints", "puzzle_moves", "replace_eyes", "cute_audio", "text_outline")} == {
                "horror_calm": defaults["flashCalm"], "timeout_mult": defaults["qteMult"], "caution_hints": defaults["cautionHints"],
                "puzzle_moves": defaults["puzzleMoves"], "replace_eyes": defaults["replaceEyes"], "cute_audio": defaults["cuteAudio"],
                "text_outline": defaults["textOutline"]}, first
            assert not errors, errors[:4]
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert [end for end, _ in sent] == ["apply"] * 7


if __name__ == "__main__":
    test_settings_window()
    print("[PASS] 모드 창 일곱 크기에서 고르기·적용·취소·탭·닫기·자판과 마지막 단추를 확인했어요.")
