"""실제 두칠 설정 창과 컴패니언에서 책갈피 막대의 너비·색·동작을 확인해요."""
from contextlib import ExitStack
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from test_window_size_ui import window_services
from look import look


def contrast(a, b):
    def luminance(hexa):
        rgb = [int(hexa[i:i+2], 16) / 255 for i in (1,3,5)]
        components = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return sum(w*v for w, v in zip((.2126,.7152,.0722), components))
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi+.05)/(lo+.05)


def test_bar_contrast():
    for hue in look.source()["hues"]:
        for tone in ("day", "night"):
            c = look.colors(hue["id"], tone)
            for part in ("strip-icon", "strip-text", "strip-pair"):
                assert contrast(c["strip"], c[part]) >= 3, (hue["id"], tone, part)


def test_scrollbars(capture=None):
    with ExitStack() as stack:
        browser, urls, respond, errors, posts = window_services(stack)
        for index, url in enumerate(urls):
            for width, height, zoom, touch in [(1080,720,1,False),(390,580,1.5,False),
                                                 (320,600,2,True),(195,405,2,False)]:
                page = browser.new_page(viewport={"width": width,"height": height},
                                        has_touch=touch, device_scale_factor=zoom, reduced_motion="reduce")
                page.route("**/*", respond)
                page.on("pageerror", lambda msg: errors.append(str(msg)))
                page.set_default_timeout(4000)
                page.goto(url)
                previous = page.evaluate("getComputedStyle(document.documentElement).overflowY")
                before = page.evaluate("document.body.clientWidth")
                page.click("#btn-look,#btn-settings")
                page.click("#window-size .window-toggle")
                page.wait_for_selector("#window-size .pri:enabled")
                page.evaluate("document.fonts.ready")
                assert page.evaluate("getComputedStyle(document.documentElement).overflowY") == "hidden"
                assert page.evaluate("document.body.clientWidth") == before
                page.evaluate("document.querySelector('.dialog').scrollTop=0")
                geometry = page.locator(".dialog").evaluate("""e=>[e.offsetWidth-e.clientWidth,
                    e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight]""")
                if not touch and geometry[2] > 0:
                    assert abs(geometry[0]-(14 if width>480 else 12)) <= 1, (index, width, geometry)
                assert geometry[1] <= 1, (index,width,geometry)
                if capture:
                    page.screenshot(path=str(capture / f"book-{index}-{width}.png"))
                if width == 1080:
                    # 기본 화면을 그대로 두고 가로·세로로 넘치는 읽기 칸 하나를 덧붙여요.
                    page.evaluate("""() => {
                       const test=document.createElement('div');
                       test.id='bar-test';test.tabIndex=0;
                       test.style.cssText='position:fixed;left:18px;top:24px;z-index:90;width:260px;height:220px;overflow:scroll;background:var(--strip)';
                       const inner=document.createElement('div');
                       inner.style.cssText='width:750px;height:880px';
                       test.append(inner);document.body.append(test);
                    }""")
                    sample = page.locator("#bar-test")
                    for hue in look.source()["hues"]:
                        for tone in ("day","night"):
                            page.evaluate("""([h,t])=>Object.assign(document.documentElement.dataset,{hue:h,tone:t})""",
                                          [hue["id"],tone])
                            bar = sample.evaluate("""el=>[el.offsetWidth-el.clientWidth,el.offsetHeight-el.clientHeight,
                              getComputedStyle(el,'::-webkit-scrollbar-thumb').backgroundColor]""")
                            color = look.colors(hue["id"],tone)["strip-icon"]
                            expected = "rgb(" + ", ".join(str(int(color[i:i+2],16)) for i in (1,3,5)) + ")"
                            assert bar == [14,14,expected], (index,hue["id"],tone,bar)
                    if capture:
                        sample.screenshot(path=str(capture / f"grab-{index}.png"))
                    # 화면 코드로 scrollTop을 대입하지 않고 누른 상태로 70px 끌고 놓아요.
                    for x, y, dx, dy, prop in [(271,45,0,70,"scrollTop"),(43,237,80,0,"scrollLeft")]:
                        page.mouse.move(x,y)
                        page.mouse.down()
                        page.mouse.move(x+dx,y+dy,steps=8)
                        page.mouse.up()
                        page.wait_for_function(f"document.querySelector('#bar-test').{prop}>50")
                    sample.focus()
                    page.keyboard.press("End")
                    page.wait_for_function("document.querySelector('#bar-test').scrollTop>600")
                    page.keyboard.press("Home")
                    page.wait_for_function("document.querySelector('#bar-test').scrollTop<3")
                    page.mouse.move(55,55)
                    page.mouse.wheel(0,180)
                    page.wait_for_function("document.querySelector('#bar-test').scrollTop>40")
                    page.evaluate("document.querySelector('#bar-test').remove()")
                page.emulate_media(forced_colors="active")
                system = page.locator(".dialog").evaluate("""e=>[
                    getComputedStyle(e).scrollbarColor,getComputedStyle(e).scrollbarWidth,
                    getComputedStyle(e,'::-webkit-scrollbar-thumb').backgroundImage,
                    e.scrollWidth-e.clientWidth]""")
                assert system[:3] == ["auto","auto","none"] and system[3] <= 1, (width, index, system)
                if capture and width == 390:
                    page.screenshot(path=str(capture / f"contrast-{index}.png"))
                page.emulate_media(forced_colors="none")
                page.keyboard.press("Escape")
                assert page.locator(".dialog").count() == 0
                assert page.evaluate("getComputedStyle(document.documentElement).overflowY") == previous
                assert page.evaluate("document.body.clientWidth") == before
                page.close()
        assert not errors, errors
        assert not posts, posts


if __name__ == "__main__":
    test_bar_contrast()
    test_scrollbars()
    print("[PASS] 두 화면의 스크롤바 · 6색 · PC/터치 · 양방향 끌기 · 키보드 · 휠 · 고대비")
