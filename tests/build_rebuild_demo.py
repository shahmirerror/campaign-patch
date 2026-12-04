"""Generate synthetic stale exports; dev-only Playwright dependency."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--chromium')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / 'examples/rebuild'
    target.mkdir(exist_ok=True)
    old = (root / 'examples/summer-launch/landing.html').read_text()
    # Keep this distinct fixture legible to the local OCR engine; the unchanged
    # summer-launch sample retains its original colored panel.
    old = old.replace('background: #e7b486;', 'background: #ffffff; border: 2px solid #e7b486;')
    new = old.replace('20%', '25%').replace('June 12', 'June 19')
    for name in ('landing.html', 'flyer.html'):
        (target / name).write_text(new)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, **({'executable_path': args.chromium} if args.chromium else {}))
        try:
            page = browser.new_page(viewport={'width':1280, 'height':900}, device_scale_factor=1)
            page.set_content(old)
            page.screenshot(path=str(target / 'landing.png'))
            page.emulate_media(media='print')
            page.pdf(path=str(target / 'flyer.pdf'), width='13.3333333333in', height='9.375in', print_background=True,
                     margin={'top':'0','right':'0','bottom':'0','left':'0'})
        finally:
            browser.close()
    mapping = {'exports':[{'asset':a,'source':s} for a,s in [('story.png','story.svg'),('landing.png','landing.html'),('flyer.pdf','flyer.html')]]}
    (root / 'examples/rebuild-source-map.json').write_text(json.dumps(mapping,indent=2)+'\n')


if __name__ == '__main__':
    main()
