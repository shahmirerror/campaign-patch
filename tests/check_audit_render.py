"""Render the real demo audit and check image/overlay alignment. Requires Playwright."""
import argparse
import base64
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    shots = root / "docs/screenshots"
    shots.mkdir(exist_ok=True)
    report = json.loads((args.audit / "audit.json").read_text())
    content = (args.audit / "audit.html").read_text()
    # Inline the generated previews only for headless set_content rendering. The shipped
    # report retains normal relative image links, alongside its previews directory.
    for asset in report["assets"]:
        for page in asset["pages"]:
            if page.get("preview"):
                path = args.audit / page["preview"]
                mime = "image/jpeg" if path.suffix in {".jpg", ".jpeg"} else "image/png"
                data = base64.b64encode(path.read_bytes()).decode()
                content = content.replace('src="' + page["preview"] + '"', 'src="data:' + mime + ';base64,' + data + '"')
    with sync_playwright() as p:
        options = {"headless": True, "args": ["--no-sandbox"]}
        if args.chromium:
            options["executable_path"] = args.chromium
        browser = p.chromium.launch(**options)
        try:
            for width in (1280, 390):
                tab = browser.new_page(viewport={"width": width, "height": 960})
                tab.set_content(content)
                tab.locator("img").evaluate_all("els => Promise.all(els.map(e => e.decode()))")
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert tab.locator('article[data-status="needs_source_edit"]').count() == 3
                assert tab.locator('article[data-status="new_value_seen"]').count() == 2
                assert tab.locator('article[data-status="no_match_found"]').count() == 1
                assert tab.locator("img").count() == 5
                boxes = tab.locator("rect").evaluate_all("els => els.map(e => ({x:+e.getAttribute('x'),y:+e.getAttribute('y'),w:+e.getAttribute('width'),h:+e.getAttribute('height'),vw:e.ownerSVGElement.viewBox.baseVal.width,vh:e.ownerSVGElement.viewBox.baseVal.height}))")
                assert len(boxes) == 8
                assert all(b["x"] >= 0 and b["y"] >= 0 and b["x"]+b["w"] <= b["vw"]+1 and b["y"]+b["h"] <= b["vh"]+1 for b in boxes)
                tab.screenshot(path=str(shots / f"audit-overview-{width}.png"))
                story = tab.locator("article").filter(has=tab.get_by_role("heading", name="stale-story.png", exact=True))
                assert story.get_by_text("story.svg", exact=True).count() == 1
                assert story.locator("rect.old").count() == 2
                story.screenshot(path=str(shots / f"audit-stale-story-{width}.png"))
                if width == 1280:
                    tab.locator("article").filter(has=tab.get_by_role("heading", name="poster.pdf", exact=True)).screenshot(path=str(shots / "audit-pdf.png"))
                tab.close()
        finally:
            browser.close()
    print("Audit render passed at 1280/390px: five real previews, eight aligned finding boxes, mapped stale export and explicit coverage.")


if __name__ == "__main__":
    main()
