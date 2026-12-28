"""다섯 검색 칸에서 검색만 지우고 누른 곳·필터·한글 조합이 유지되는지 봐요."""

import sys
from pathlib import Path
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).parent))
from test_window_size_ui import window_services

BARS = {
    "forum": "[data-fkind=dm]",
    "graph": "[data-gfilter=choice]",
    "codex": "[data-codex-sub=cgs]",
    "glossary": "#glossary-sprite-only",
    "audio": "[data-audio-sub=bgs]"
}
QUERY = "장마가 끝나고 다시 맑아지는 여름을 기다려요 " * 3
PICKS = """() => JSON.stringify([state.activeTab, state.forumKind, state.forumTag,
    state.graphChapter, state.graphFilters, state.selectedStoryId, state.codexSub, state.codexChapter,
    state.glossarySub, state.glossaryCat, state.glossarySpriteOnly, state.audioSub,
    state.playIndex, state.playlist, state.spoilerShield])"""


def test_companion_search(capture=None):
    with ExitStack() as stack:
        browser, urls, respond, errors, posts = window_services(stack)
        url = urls[1]

        def reply(route):
            if route.request.url == url+"data/audio.json":
                return route.fulfill(json={"bgm":[],"voice":[],"bgs":[
                    {"title_ko":"빗소리","title_zh":"rain","num":1,"size":100,
                     "stories":[],"story_count":0,"path":"pretend"}]})
            if route.request.url == url+"data/endings_codex.json":
                return route.fulfill(json={"endings":[], "cgs":[
                    {"num":1, "ex_id":1, "chapter_id":"ch1", "chapter_title":"첫 장", "story_id":1,
                     "name_hanja":"첫 그림","name_pinyin":"첫 그림","name_zh":"sample",
                     "story_name_hanja":"첫 장","story_name_pinyin":"첫 장","thumb_path":"mock.png"}]})
            if route.request.url.startswith(url+"api/asset"):
                return route.fulfill(status=204)
            return respond(route)

        for width, height, touch, forced in [(1152,760,False,False),(360,740,True,False),
                                             (320,610,False,True),(195,435,False,False)]:
            page = browser.new_page(viewport={"width":width,"height":height}, has_touch=touch,
                                    device_scale_factor=1.5 if touch else 1, reduced_motion="reduce",
                                    forced_colors="active" if forced else "none")
            page.route("**/*", reply)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(5000)
            page.goto(url)
            page.evaluate("document.fonts.ready")
            ime = page.context.new_cdp_session(page)
            for kind, choice in BARS.items():
                page.click(f".tab-btn[data-tab={kind}]")
                page.wait_for_function("k=>!!state[k+'Data']", arg=kind)
                assert not page.locator(".tab-retry").count(), (kind,errors)
                page.click(choice)
                if kind == "codex":
                    page.select_option("#codex-chapter-filter","ch1")
                if kind == "audio":
                    # 곡을 실제로 틀지 않고 재생 목록과 선택만 준비해요.
                    page.evaluate("""() => {
                      state.playlist = state.audioData.bgs.slice();
                      state.playIndex = 0;
                      renderAudioList();
                    }""")
                baseline = page.evaluate(PICKS)
                field = page.locator("#"+kind+"-search")
                clear = page.locator("#"+kind+"-search-clear")
                assert not clear.is_visible()
                assert clear.get_attribute("aria-label") == "찾는 말 지우기"
                field.fill(QUERY)
                assert clear.is_visible(), (width,kind)
                assert page.evaluate("k=>state[k+'Query']",kind) == QUERY
                geometry = field.evaluate("""el=>{
                  const r=el.getBoundingClientRect(),c=el.nextElementSibling.getBoundingClientRect();
                  const pad=parseFloat(getComputedStyle(el).paddingRight), touch=parseFloat(getComputedStyle(el.nextElementSibling,'::after').left)||0;
                  return [c.left+touch-(r.right-pad),r.right-c.right,r.width,c.width,c.height,el.closest('.search-wrap').scrollWidth-el.closest('.search-wrap').clientWidth];
                }""")
                assert geometry[0]>=2 and geometry[1]>=-1 and min(geometry[3:5])>=28 and geometry[5]<=1, (width,kind,geometry)
                if kind == "audio":
                    assert page.locator(".audio-card").count() == 0
                if capture and width in (1152,360):
                    field.scroll_into_view_if_needed()
                    field.locator("..").screenshot(path=str(capture / f"search-{kind}-{width}.png"))
                if touch:
                    clear.tap()
                else:
                    clear.click()
                assert field.input_value() == "" and not clear.is_visible()
                assert field.evaluate("e=>document.activeElement===e"), kind
                assert page.evaluate(PICKS) == baseline, (kind,width)
                if kind == "audio":
                    assert page.locator(".audio-card").count() == 1
                field.fill("")
                # 마지막 음절을 아직 확정하지 않은 상태에서 바로 검색해요.
                ime.send("Input.imeSetComposition", {"text":"강아","selectionStart":2,"selectionEnd":2})
                assert page.evaluate("k=>state[k+'Query']",kind) == "강아", (kind, "조합 중 마지막 글자")
                if kind == "audio":
                    assert page.locator(".audio-card").count() == 0
                field.evaluate("""el=>{
                  el.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,isComposing:true}));
                }""")
                assert field.input_value() == "강아"
                ime.send("Input.insertText", {"text":"강아"})
                assert page.evaluate("k=>state[k+'Query']",kind) == "강아"
                field.press("Escape")
                assert not field.input_value() and not clear.is_visible()
                assert field.evaluate("e=>document.activeElement===e")
                field.fill("봄")
                field.press("Tab")
                assert clear.evaluate("e=>document.activeElement===e")
                clear.press("Enter")
                assert field.evaluate("e=>document.activeElement===e") and not field.input_value()
                assert page.evaluate(PICKS) == baseline
                if kind == "audio":
                    assert page.locator(".audio-card.is-playing").count() == 1
                    field.focus()
                    ime.send("Input.imeSetComposition", {"text":"빗소","selectionStart":2,"selectionEnd":2})
                    # 조합 확정 시 결과를 다시 만들어 첫 클릭을 놓치는지 확인해요. 재생은 막아요.
                    page.evaluate("""() => {
                      const first=document.querySelector('.audio-play-btn');
                      window.sameResult=false;
                      document.addEventListener('click', e=>{
                        e.preventDefault(); e.stopImmediatePropagation();
                        window.sameResult=first.contains(e.target);
                      },{capture:true,once:true});
                    }""")
                    page.locator(".audio-play-btn").first.click()
                    assert page.evaluate("window.sameResult"), (kind, "조합 직후 결과 첫 클릭")
                    assert page.evaluate(PICKS) == baseline
                assert not errors, (width,kind,errors)
            page.close()
        assert not posts, posts


if __name__ == "__main__":
    test_companion_search()
    print("[PASS] 검색 다섯 곳에서 글자와 지우기 단추·필터·클릭·터치·한글 조합·Esc·Tab과 Enter 확인")
