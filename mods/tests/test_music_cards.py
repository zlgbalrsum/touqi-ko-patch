"""컴패니언 「음악」의 곡 카드를 창 없는 크롬에서 실제로 눌러 봐요 — 틀기 · 멈춤 그림이 바뀐 카드만 한 번 움직이고, 글쇠 자리가 남아야 해요."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "companion"), str(Path(__file__).resolve().parent)]

import server
from test_keep_mods import _browser

# 곡 목록은 원작에서 뽑는 자료라 저장소에 없어요. 그래서 세 곡짜리를 끼워요
SONGS = {"bgm": [{"num": n, "path": f"{n}.mp3", "title_ko": f"노래 {n}", "title_zh": "", "size": 1, "story_count": 0, "stories": []} for n in (1, 2, 3)],
         "bgs": [], "voice": []}
# 소리는 무음 20초로 바꿔 끼워요
STUB = """() => {
  const n = 160000, v = new DataView(new ArrayBuffer(44 + n)), put = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  put(0, 'RIFF'); v.setUint32(4, 36 + n, true); put(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 8000, true); v.setUint32(28, 8000, true); v.setUint16(32, 1, true); v.setUint16(34, 8, true); put(36, 'data'); v.setUint32(40, n, true);
  new Uint8Array(v.buffer, 44).fill(128);
  const url = URL.createObjectURL(new Blob([v.buffer], { type: 'audio/wav' }));
  window.assetUrl = () => url;
}"""
# 카드 그림에 불이 붙는 움직임의 시작과 끝을 「몇째 카드:그림 이름」으로 적어요
WATCH = """() => {
  window.ended = []; window.started = [];
  if (window.watching) return;
  window.watching = true;
  const name = e => `${[...document.querySelectorAll('.audio-play-btn')].indexOf(e.target.closest('.audio-play-btn'))}:${e.target.dataset.ic}`;
  const list = document.querySelector('#audio-list');
  list.addEventListener('animationstart', e => { if (e.animationName === 'ic-lit') started.push(name(e)); });
  list.addEventListener('animationend', e => { if (e.animationName === 'ic-lit') ended.push(name(e)); });
}"""


def test_song_cards_move_once_when_they_change() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[SKIP] Playwright 가 없어 음악 카드 시험은 건너뛰었어요")
        return
    srv = server.create_server(port=0, auto_fallback_port=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as play:
            browser = _browser(play)
            if browser is None:
                print("[SKIP] Chrome · Edge 가 없어 음악 카드 시험은 건너뛰었어요")
                return
            page = browser.new_page()
            page.route("**/data/audio.json*", lambda r: r.fulfill(body=json.dumps(SONGS), content_type="application/json"))
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/", wait_until="networkidle")
            page.evaluate(STUB)
            page.evaluate("() => document.querySelector('.tab[data-tab=audio]').click()")
            page.wait_for_selector(".audio-play-btn")
            first, second = page.locator(".audio-play-btn").nth(0), page.locator(".audio-play-btn").nth(1)

            def moved(act) -> list[str]:
                page.evaluate(WATCH)
                act()
                page.wait_for_timeout(600)
                begun, ended = page.evaluate("() => [started, ended]")
                assert sorted(begun) == sorted(ended), f"움직임이 도중에 끊겼어요: 시작 {begun} · 끝 {ended}"
                return sorted(ended)

            assert moved(first.click) == ["0:pause"], "틀면 그 카드만 한 번 움직여야 해요"
            assert moved(lambda: page.click("#player-play")) == ["0:play"], "아래 줄에서 멈춰도 카드가 움직여야 해요"
            assert moved(second.click) == ["1:pause"], "다른 곡을 틀면 그 카드가 움직여야 해요"
            assert moved(lambda: page.keyboard.press("Enter")) == ["1:play"], "글쇠로 멈출 수 있어야 해요"
            assert moved(lambda: page.keyboard.press("Enter")) == ["1:pause"], "글쇠 자리가 남아 이어서 누를 수 있어야 해요"
            assert "멈추기" in second.get_attribute("aria-label") and "틀기" in first.get_attribute("aria-label")
            assert page.locator(".audio-card.is-playing").count() == 1
            assert moved(lambda: page.fill("#audio-search", "노래")) == [], "찾기만 했는데 움직이면 안 돼요"
            page.fill("#audio-search", "")
            tips = []
            for _ in range(2):
                page.click("#player-mute")
                tips.append(page.get_attribute("#player-mute", "title"))
            assert "꺼 뒀어요" in tips[0] and "나와요" in tips[1], tips
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
    print("[PASS] 곡 카드는 바뀐 것만 한 번 움직이고, 글쇠 자리와 소리 단추 설명이 맞아요")


if __name__ == "__main__":
    test_song_cards_move_once_when_they_change()
