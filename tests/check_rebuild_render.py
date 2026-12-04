"""Capture the actual rebuilt deliverables and responsive review report."""
import argparse
import base64
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--delivery',type=Path,required=True)
    parser.add_argument('--chromium')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    shots = root / 'docs/screenshots'
    receipt = json.loads((args.delivery/'receipt.json').read_text())
    assert receipt['passed'] and len(receipt['exports']) == 3
    content = (args.delivery/'report.html').read_text()
    for record in receipt['exports']:
        for key in ('before_preview','after_preview'):
            relative = record[key]
            data = base64.b64encode((args.delivery/relative).read_bytes()).decode()
            content = content.replace(f'src="{relative}"', f'src="data:image/png;base64,{data}"')
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,**({'executable_path':args.chromium} if args.chromium else {}))
        try:
            for width in (1280,390):
                page = browser.new_page(viewport={'width':width,'height':960})
                page.set_content(content)
                page.locator('img').evaluate_all('els=>Promise.all(els.map(e=>e.decode()))')
                assert page.locator('img').count() == 6
                assert page.locator('article').count() == 3
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(shots/f'rebuild-overview-{width}.png'))
                story = page.locator('article').filter(has=page.get_by_role('heading',name='story.png',exact=True))
                story.screenshot(path=str(shots/f'rebuild-story-{width}.png'))
                if width == 1280:
                    page.locator('article').filter(has=page.get_by_role('heading',name='landing.png',exact=True)).screenshot(path=str(shots/'rebuild-landing.png'))
                page.close()
        finally:
            browser.close()
    print('Passed at 1280/390px: three export pairs, six decoded previews, no horizontal overflow.')


if __name__ == '__main__': main()
