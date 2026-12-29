"""두칠 게임 창과 설정·컴패니언 전용 창에서 한 화소씩 조절해요. 실제 게임 요청은 막아요."""
import sys
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_window_size_ui import window_services


def exercise(section, page, game, touch, width, capture=None):
    fields = section.get_by_role("spinbutton")
    assert fields.count() == 2
    assert section.locator("button.pixel-step").count() == 4
    for i, title in enumerate(("가로", "세로")):
        field = fields.nth(i)
        name = ("게임 " if game else "") + title
        assert field.get_attribute("aria-label") == name
        low = int(field.get_attribute("min"))
        high = int(field.get_attribute("max"))
        decrease = section.get_by_role("button", name=name+" 1픽셀 줄이기", exact=True)
        increase = section.get_by_role("button", name=name+" 1픽셀 늘리기", exact=True)
        for button in (decrease,increase):
            assert button.get_attribute("aria-controls") == field.get_attribute("id")
            area = button.bounding_box()
            assert area["width"] >= 40 and area["height"] >= 40, (width,area)
        assert field.get_attribute("step")=="1"
        assert field.evaluate("e=>getComputedStyle(e).appearance")=="textfield"
        field.fill("1025")
        if touch:
            increase.tap()
        else:
            increase.click()
        assert field.input_value()=="1026"
        decrease.click()
        assert field.input_value()=="1025"
        field.press("ArrowUp")
        assert field.input_value()=="1026"
        field.press("ArrowDown")
        assert field.input_value()=="1025"
        top = field.evaluate("""e=>{
          const row=e.closest('.pixel-row');
          return getComputedStyle(row).readingFlow === "grid-rows" && e.offsetTop < row.firstElementChild.offsetTop;
        }""")
        field.press("Tab")
        if top:
            assert decrease.evaluate("e=>e===document.activeElement")
            page.keyboard.press("Tab")
        assert increase.evaluate("e=>e===document.activeElement")
        page.keyboard.press("Enter")
        assert field.input_value()=="1026"
        page.keyboard.press("Shift+Tab")
        if not top:
            assert field.evaluate("e=>e===document.activeElement")
            page.keyboard.press("Shift+Tab")
        assert decrease.evaluate("e=>e===document.activeElement")
        page.keyboard.press("Space")
        assert field.input_value()=="1025"
        field.press("Home")
        field.press("End")
        assert field.input_value()=="1025"
        field.press("Shift+Home")
        page.keyboard.press("9")
        assert field.input_value()=="9"
        field.fill(str(low))
        assert int(field.input_value())==low and decrease.is_disabled()
        field.press("ArrowDown")
        assert int(field.input_value())==low
        field.fill(str(high))
        assert int(field.input_value())==high and increase.is_disabled()
        field.press("ArrowUp")
        assert int(field.input_value())==high
        field.fill("")
        increase.click()
        assert int(field.input_value())==low
        field.fill("1234")
        field.dispatch_event("keydown", {"key":"ArrowUp", "isComposing":True})
        assert field.input_value()=="1234"
        field.fill("1024.5")
        assert field.evaluate("e=>!e.validity.valid")
        field.fill(str(high))
        assert field.evaluate("""e=>{
            const c=document.createElement("canvas").getContext("2d");
            const s=getComputedStyle(e);
            c.font=s.fontSize+" "+s.fontFamily;
            return c.measureText(e.value).width<=e.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight);
        }""")
        field.fill("1366" if i==0 else "768")
    assert page.locator(".dialog").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert section.locator(".pixel-field").evaluate_all("""fields=>fields.every(f=>{
      const boxes=[...f.querySelectorAll('input,button')].map(x=>x.getBoundingClientRect());
      return boxes.every((b,i)=>boxes.slice(i+1).every(c=>
        b.right<=c.left||c.right<=b.left||b.bottom<=c.top||c.bottom<=b.top));
    })""")
    if capture:
        fields.first.focus()
        section.locator(".window-pair").screenshot(path=str(capture))


def test_pixel_fields(capture=None):
    with ExitStack() as stack:
        browser,urls,respond,errors,posts = window_services(stack)
        game_posts=[]
        def reply(route):
            if route.request.url==urls[0]+"api/game-window":
                data=route.request.post_data_json
                game_posts.append(data)
                return route.fulfill(json={"width":data.get("width",960),"height":data.get("height",540),"restore":False})
            return respond(route)
        for w,h,dpi,touch,forced in [(1152,800,1,False,False),(440,710,1.25,False,False),
                                     (360,720,1.5,True,False),(320,620,1,False,True),(195,425,2,False,False)]:
            p=browser.new_page(viewport={"width":w,"height":h},device_scale_factor=dpi,has_touch=touch,
                               reduced_motion="reduce",forced_colors="active" if forced else "none")
            p.route("**/*",reply)
            p.on("pageerror",lambda err:errors.append(str(err)))
            p.set_default_timeout(6000)
            for index,url in enumerate(urls):
                p.goto(url if index else url+"#home")
                p.click("#btn-look,#btn-settings")
                p.click(".window-toggle")
                panel=p.locator("#window-size")
                panel.locator("select").select_option("fit")
                assert all(b.is_disabled() for b in panel.locator(".pixel-step").all())
                panel.locator("select").select_option("1280x720")
                panel.locator('[aria-label="가로 1픽셀 늘리기"]').click()
                assert panel.locator("select").input_value()=="custom"
                assert panel.locator("#window-width").input_value()=="1281"
                spoken=panel.locator(".pixel-spoken").first
                assert spoken.text_content()=="가로 1281픽셀"
                panel.locator("select").select_option("1280x720")
                assert spoken.text_content()=="", "프리셋으로 돌아갈 때 지난 안내도 지워요"
                panel.locator('[aria-label="가로 1픽셀 늘리기"]').click()
                assert spoken.text_content()=="가로 1281픽셀"
                panel.locator("#window-width").fill("7680")
                panel.locator("#window-height").fill("320")
                assert panel.locator('[aria-label="가로 1픽셀 늘리기"]').is_disabled()
                assert panel.locator('[aria-label="세로 1픽셀 줄이기"]').is_disabled()
                panel.locator("select").select_option("1366x768")
                assert all(b.is_enabled() for b in panel.locator(".pixel-step").all())
                exercise(panel,p,False,touch,w,capture / f"field-{index}-{w}.png" if capture else None)
                p.keyboard.press("Escape")
                assert not p.locator(".dialog").count()
                if index:
                    continue
                before=len(game_posts)
                p.click("#btn-game-size")
                game=p.locator("#game-size")
                game.locator("select").select_option("80")
                game.locator("#game-width").press("ArrowUp")
                assert game.locator("#game-width").input_value()=="1281"
                assert game.locator("#game-height").input_value()=="720"
                game.locator("#game-height").fill("4320")
                assert game.locator("#game-height").input_value()=="4320"
                assert game.locator("#game-width").input_value()=="7680"
                assert game.locator('[aria-label="게임 가로 1픽셀 늘리기"]').is_disabled()
                assert game.locator('[aria-label="게임 세로 1픽셀 늘리기"]').is_disabled()
                game.locator(".switch").click()
                assert game.locator('[aria-label="게임 세로 1픽셀 늘리기"]').is_enabled()
                exercise(game,p,True,touch,w,capture / f"field-game-{w}.png" if capture else None)
                assert game_posts[before:]==[{"action":"read"}]
                game.locator(".pri").click()
                p.wait_for_function("!document.querySelector('#game-size .pri').disabled")
                assert game_posts[-1] == {"action":"apply","aspect":False,"width":1366,"height":768}
                p.keyboard.press("Escape")
                assert not p.locator(".dialog").count()
            p.close()
        assert not posts and not errors,(posts,errors)


if __name__=="__main__":
    test_pixel_fields()
    print("[PASS] 두칠 게임·설정·컴패니언의 여섯 숫자 칸을 다섯 가지 배율·폭·입력 조건으로 확인했어요.")
