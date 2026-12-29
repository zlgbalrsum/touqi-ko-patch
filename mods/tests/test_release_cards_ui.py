"""Check the local release post at wheel/touch breakpoints without loading external content."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_swipe_cards_and_history() -> None:
    from playwright.sync_api import sync_playwright

    markup = (ROOT / "docs/kkangtong-post-swipe.html").read_text(encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="msedge", headless=True, args=["--mute-audio", "--disable-background-networking"],
        )
        for width in (930, 701, 560, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 800},
                                    has_touch=width < 500, reduced_motion="reduce")
            page.set_default_timeout(4000)
            page.route("**/*", lambda r: r.abort())
            page.set_content('<!doctype html><html lang="ko"><style>body{margin:0}</style><body>' + markup)
            page.evaluate("document.fonts.ready")
            cards = page.locator(".tqs-cardwrap")
            assert cards.count() == 4
            assert cards.evaluate_all("""els => els.every(e =>
                e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1)"""), width
            # Reach the update card on the actual track. Desktop uses a rotated scroll axis.
            page.locator(".tqs-track").evaluate("""el => el.scrollTo({
                left: 2 * el.clientWidth, top: 2 * el.clientHeight, behavior:'instant'
            })""")
            assert cards.nth(2).locator(".tqs-warn").evaluate("""e => {
                const notice = e.getBoundingClientRect();
                const view = e.closest('.tqs-stage').getBoundingClientRect();
                return notice.top >= view.top - 1 && notice.bottom <= view.bottom + 1 &&
                       notice.left >= view.left - 1 && notice.right <= view.right + 1;
            }"""), width
            history = page.locator(".tqs-history")
            history.locator("summary").click()
            assert history.locator(".tqs-note:visible").count() >= 3
            history.locator("summary").press("Enter")
            assert not history.locator(".tqs-note:visible").count()
            page.close()
        browser.close()


if __name__ == "__main__":
    test_swipe_cards_and_history()
    print("[PASS] Release notes, backup warning and version history fit on desktop and touch screens")
