"""Edge → 설정 서버 → 임시 포트 → 실제 모드 JS → 가짜 게임 → Edge 왕복. Steam은 열지 않아요."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import mod_gui
import mod_manager
import live_settings
from ingame import settings, horror_sounds


def test_ui_to_runtime():
    _exercise_pairing("original")


def test_ui_to_runtime_with_delayed_skin():
    _exercise_pairing("maedan")


def _exercise_pairing(shape):
    from playwright.sync_api import sync_playwright
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(mod_manager,"MOD_BACKUPS_DIR",root/"backup"/"mods"))
        server,url = mod_gui.create_server()
        server.live = live_settings.LiveLink(0)
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        status=dict(game_found=True,touqi_backup_ok=True,touqi_running=True,steam_build_ok=True,
                    active_mods={"mode":"modded","options":{"theme":"meok" if shape=="maedan" else "original"}})
        errors=[]

        def route(request):
            req = request.request
            if not req.url.startswith(url) or (req.method == "POST" and req.url != url+"api/live"):
                errors.append("not allowed")
                return request.abort()
            if req.url == url+"api/status":
                return request.fulfill(json=status)
            if req.url == url+"api/job":
                return request.fulfill(json={"running":False,"status":"done","logs":[]})
            request.continue_()

        js = root/"mock.js"
        index = root/"sound-index.json"
        js.write_text(settings.load_runtime_js(),encoding="utf8")
        index.write_text(json.dumps(horror_sounds.INDEX),encoding="utf8")
        pw = stack.enter_context(sync_playwright())
        browser=pw.chromium.launch(channel="msedge",headless=True,ignore_default_args=["--hide-scrollbars"],
                                   args=["--mute-audio","--disable-background-networking"])
        stack.callback(browser.close)
        p=browser.new_page(viewport={"width":1100,"height":785},reduced_motion="reduce")
        p.set_default_timeout(6000)
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.route("**/*",route)
        p.goto(url+"#mods")
        p.click("#btn-live")
        p.wait_for_function("document.querySelector('#live-settings')?.textContent.includes('연결 요청')")
        end=time.monotonic()+5
        while server.live._http is None:
            p.wait_for_timeout(30)
            if time.monotonic()>end or not p.locator("#live-approve").count():
                raise AssertionError("설정 창 열기 실패")
        env = os.environ | {"ENGINE_HARNESS_RUNTIME": str(js),"ENGINE_HARNESS_AUDIO":str(index)}
        process=subprocess.Popen(["node",str(HERE/"live_window_peer.js"),str(server.live._http.server_port),shape],
                                 env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 text=True,encoding="utf8",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        def finish():
            process.stdin.close()
            try: process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=3)
        stack.callback(finish)
        replies=Queue()
        def listen():
            for item in process.stdout:
                replies.put(json.loads(item))
        threading.Thread(target=listen,daemon=True).start()

        def call(command="read"):
            print(command,file=process.stdin,flush=True)
            result=replies.get(timeout=4)
            assert "failed" not in result and result["errors"]==0, result
            return result

        def wait(**wanted):
            until=time.monotonic()+5
            while True:
                state=call()
                if all(state[k]==v for k,v in wanted.items()):
                    return state
                if time.monotonic()>until:
                    raise AssertionError((wanted,state))
                p.wait_for_timeout(60)

        started = call("start")
        assert started["entry"] == shape
        p.click("#live-approve")
        wait(confirmed=True)
        # 평상시 연결 유예(5초)보다 더 오래 두 창의 번호를 비교해도 첫 확인은 받아야 해요.
        p.wait_for_timeout(6100)
        call("confirm")
        p.wait_for_selector("#live-letterSpacing")
        assert p.is_disabled("#live-letterSpacing")
        call("close")
        p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
        assert p.input_value("#live-textColor")=="cool"
        slider=p.locator("#live-letterSpacing")
        slider.scroll_into_view_if_needed()
        box=slider.bounding_box()
        assert box
        def drag(fraction):
            p.mouse.move(box["x"]+box["width"]*fraction,box["y"]+box["height"]/2,steps=5)
        drag(.4)
        p.mouse.down()
        drag(.83)
        amount=int(slider.input_value())
        assert amount
        wait(spacing=amount,savedSpacing=0,writes=0)
        p.mouse.up()
        p.click("#live-cancel")
        wait(spacing=0,savedSpacing=0,writes=0)
        p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
        p.focus("#live-letterSpacing")
        p.keyboard.press("ArrowRight")
        p.keyboard.press("ArrowRight")
        wait(spacing=2,savedSpacing=0,writes=0)
        p.select_option("#live-textColor","warm")
        wait(color="warm",spacing=2,saved="cool",stored="cool",writes=0)
        p.click("#live-cancel")
        wait(color="cool",spacing=0,writes=0)
        p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
        p.select_option("#live-textColor","pink")
        wait(color="pink")
        call("reject")
        p.click("#live-commit")
        p.wait_for_function("document.querySelector('#live-settings [role=status]').textContent.includes('못했어요')")
        wait(color="pink",saved="cool",stored="cool",writes=0,extra=True)
        call("accept")
        p.click("#live-commit")
        wait(color="pink",stored="pink",writes=1,extra=True)
        p.wait_for_function("!document.querySelector('#live-textColor').disabled")
        p.select_option("#live-textColor","warm")
        wait(color="warm",stored="pink")
        call("local")
        wait(color="pink",stored="pink")
        p.wait_for_function("document.querySelector('#live-letterSpacing').disabled")
        call("localSave")
        p.wait_for_function("!document.querySelector('#live-letterSpacing').disabled")
        assert p.input_value("#live-textColor") == "pink"
        p.select_option("#live-textColor","mint")
        wait(color="mint",stored="pink")
        p.keyboard.press("Escape")
        wait(color="pink",stored="pink",extra=True)
        assert not p.locator("#live-settings").count()
        assert call()["fault"]==0
        assert not errors,errors


if __name__=="__main__":
    test_ui_to_runtime()
    test_ui_to_runtime_with_delayed_skin()
    print("[PASS] PC 설정 화면과 모드 JS 양방향 연결·승인·미리보기·취소·저장·재편집·닫기")
