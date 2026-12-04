"""Rebuild synthetic demo assets from local templates. Dev-only: Playwright and reportlab."""
import argparse
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / "examples/sale-change"
    target.mkdir(exist_ok=True)
    old_svg = (root / "examples/summer-launch/story.svg").read_text()
    (target / "story.svg").write_text(old_svg.replace("20%", "25%").replace("June 12", "June 19"))
    shutil.copyfile(root / "examples/summer-launch/flattened-story.png", target / "stale-story.png")
    with sync_playwright() as p:
        options = {"headless": True, "args": ["--no-sandbox"]}
        if args.chromium:
            options["executable_path"] = args.chromium
        browser = p.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 720})
            card = '<html><style>body{margin:0;background:#f6f2e8;color:#213b32;font-family:Arial;padding:90px;box-sizing:border-box}h1{font-size:72px}p{font-size:42px}.brand{font-size:24px;letter-spacing:4px}</style><div class="brand">FIELDWORK / THE OPENING COLLECTION</div><h1>Save 20 percent.</h1><p>Opening 12 June</p><p>A little more room to make.</p></html>'
            page.set_content(card)
            page.screenshot(path=str(target / "discount-card.jpg"), type="jpeg", quality=95)
            # The negative case deliberately contains only an unrelated number, no old offer phrase.
            page.set_content(card.replace("Save 20 percent.", "120% growth.").replace("Opening 12 June", "A different campaign.").replace("A little more room to make.", "Our independent studio report."))
            page.screenshot(path=str(target / "unrelated-growth.png"))
        finally:
            browser.close()
    pdf = canvas.Canvas(str(target / "poster.pdf"), pagesize=(720, 960), invariant=1)
    for discount, date, title in (("Save twenty percent", "June 12", "The original poster"), ("Save twenty-five percent", "June 19", "The approved poster")):
        pdf.setFillColor(HexColor("#f6f2e8"))
        pdf.rect(0, 0, 720, 960, fill=1, stroke=0)
        pdf.setFillColor(HexColor("#213b32"))
        pdf.setFont("Helvetica-Bold", 22)
        pdf.drawString(60, 860, "FIELDWORK / SUMMER STUDIO")
        pdf.setFont("Helvetica", 24)
        pdf.drawString(60, 770, title)
        pdf.setFont("Helvetica-Bold", 44)
        pdf.drawString(60, 600, discount)
        pdf.setFont("Helvetica", 34)
        pdf.drawString(60, 500, "Opening " + date)
        pdf.setFont("Helvetica", 18)
        pdf.drawString(60, 140, "Synthetic fixture. No live promotion.")
        pdf.showPage()
    pdf.save()
    print("Built seeded sale-change demo: current sources, stale PNG/JPEG, mixed-version PDF, unrelated-number negative.")


if __name__ == "__main__":
    main()
