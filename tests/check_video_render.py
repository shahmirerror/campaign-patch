"""Inspect real MP4 playback, sample frames and responsive report; requires Playwright."""
import argparse
import base64
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--delivery',type=Path,required=True)
    parser.add_argument('--chromium')
    args=parser.parse_args()
    receipt=json.loads((args.delivery/'receipt.json').read_text())
    assert receipt['passed'] and len(receipt['samples'])==2
    root=Path(__file__).resolve().parents[1]
    shots=root/'docs/screenshots'
    content=(args.delivery/'report.html').read_text()
    resources={s[k]:'image/png' for s in receipt['samples'] for k in ('before','after')}
    resources.update({'original.mp4':'video/mp4','revised.mp4':'video/mp4'})
    for relative,mime in resources.items():
        data=base64.b64encode((args.delivery/relative).read_bytes()).decode()
        content=content.replace('"'+relative+'"','"data:'+mime+';base64,'+data+'"')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,**({'executable_path':args.chromium} if args.chromium else {}))
        try:
            for width in (1280,390):
                page=browser.new_page(viewport={'width':width,'height':960})
                page.set_content(content)
                page.locator('img').evaluate_all('els=>Promise.all(els.map(e=>e.decode()))')
                page.wait_for_function('Array.from(document.querySelectorAll("video")).every(v=>v.readyState>=1)')
                metadata=page.locator('video').evaluate_all('els=>els.map(e=>({duration:e.duration,width:e.videoWidth,height:e.videoHeight}))')
                assert len(metadata)==2 and all(m=={'duration':6,'width':640,'height':360} for m in metadata), metadata
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert page.locator('img').count()==4
                page.locator('video').evaluate_all('els=>Promise.all(els.map(e=>new Promise(resolve=>{e.addEventListener("seeked",resolve,{once:true});e.currentTime=1.5})))')
                page.wait_for_function('Array.from(document.querySelectorAll("video")).every(v=>v.readyState>=4&&!v.seeking)')
                # Prime actual playback after seeking: Chromium's native data-URL
                # player can retain a loading indicator until its first play event.
                page.locator('video').evaluate_all('els=>Promise.all(els.map(async e=>{e.muted=true;await e.play()}))')
                page.wait_for_timeout(200)
                page.locator('video').evaluate_all('els=>els.forEach(e=>e.pause())')
                # Let the native player's temporary seeking indicator settle.
                page.wait_for_timeout(500)
                page.screenshot(path=str(shots/f'video-overview-{width}.png'))
                page.locator('article').nth(0).screenshot(path=str(shots/f'video-offer-{width}.png'))
                if width==1280:
                    page.locator('article').nth(1).screenshot(path=str(shots/'video-date.png'))
                    # Decode/play both complete silent clips; this is a playback check,
                    # not a claim that a human inspected every frame or any narration.
                    result=page.locator('video').evaluate_all('els=>Promise.all(els.map(e=>new Promise(async(resolve,reject)=>{e.currentTime=0;e.muted=true;e.addEventListener("ended",()=>{const q=e.getVideoPlaybackQuality();resolve({time:e.currentTime,frames:q.totalVideoFrames,dropped:q.droppedVideoFrames})},{once:true});e.addEventListener("error",()=>reject(new Error("video decode failed")),{once:true});try{await e.play()}catch(err){reject(err)}})))')
                    assert all(v['time']>=5.9 and v['frames']-v['dropped']>=170 for v in result), result
                page.close()
        finally:browser.close()
    print('Passed at 1280/390px: two actual six-second MP4s, full playback, four decoded frame previews, no horizontal overflow.')


if __name__=='__main__':main()
