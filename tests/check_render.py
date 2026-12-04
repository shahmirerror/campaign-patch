"""Optional demo-only render checks. Requires Playwright and Chromium, not used by the CLI."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--chromium", help="Installed Chromium executable; otherwise use Playwright's browser")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    shots = root / "docs/screenshots"
    shots.mkdir(exist_ok=True)
    with sync_playwright() as p:
        options = {"headless": True, "args": ["--no-sandbox"]}
        if args.chromium:
            options["executable_path"] = args.chromium
        browser = p.chromium.launch(**options)
        try:
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_content((args.review / "review.html").read_text())
                assert page.locator(".status").inner_text() == "READY_WITH_MANUAL_REVIEW"
                assert page.get_by_text("flattened-story.png", exact=True).count() == 1
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"Review overflow at {width}"
                assert page.locator("article").count() == 6
                page.screenshot(path=str(shots / f"review-{width}.png"), full_page=True)
                if width == 1280:
                    page.screenshot(path=str(shots / "review-overview.png"))
                page.close()
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_content((args.delivery / "patched/landing.html").read_text())
                assert page.locator(".offer").inner_text() == "25%"
                assert page.locator(".tag").first.inner_text() == "OPENING JUNE 19"
                assert page.locator("a").get_attribute("href") == "https://example.com/summer-launch"
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"Landing overflow at {width}"
                assert page.locator("aside").evaluate("e => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight")
                page.screenshot(path=str(shots / f"landing-{width}.png"), full_page=True)
                page.close()
            page = browser.new_page(viewport={"width": 540, "height": 960})
            page.set_content("<style>body{margin:0}</style>" + (args.delivery / "patched/story.svg").read_text())
            assert "Opening June 19" in page.locator("svg").text_content()
            assert "25%" in page.locator("svg").text_content()
            boxes = page.locator("text").evaluate_all("els => els.map(e => { const b=e.getBBox(); return {x:b.x,y:b.y,w:b.width,h:b.height}; })")
            assert all(b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["w"] <= 540 and b["y"] + b["h"] <= 960 for b in boxes)
            page.screenshot(path=str(shots / "story-after.png"))
        finally:
            browser.close()
    print("Render checks passed: review and landing at 1280/390px; SVG text fits its canvas.")


if __name__ == "__main__":
    main()
