"""Optional Chromium rendering/interaction regression. Requires playwright + Chromium; no device."""
import json
import os
from pathlib import Path
import dcc
from playwright.sync_api import sync_playwright

def run():
    layout=[dict(channel=i,name='Kamera '+str(i+1)) for i in range(4)]
    history=dict(rows=[],count=0,cpu_avg=None,cpu_max=None,interval=5,retention=24,effective_hours=24,first=None,last=None)
    requests=[]
    snapshot=dict(created_local='2026-12-30T20:24:54+01:00',complete=True,clock_samples=[],commands=[])
    ps={'/':dcc.PAGE,'/playback':dcc.ARCHIVE_PAGE,'/monitor':dcc.MONITOR,'/configuration':dcc.SETTINGS}
    def route(r):
        from urllib.parse import urlsplit
        path=urlsplit(r.request.url).path
        if path in ps:r.fulfill(status=200,content_type='text/html',body=ps[path]);return
        if path=='/layout':
            if r.request.method=='POST':layout[:]=r.request.post_data_json
            data=layout
        elif path=='/status':data=[]
        elif path=='/configuration/read':data=snapshot;requests.append(path)
        elif path=='/history/config':
            conf=r.request.post_data_json;history.update(interval=conf['interval'],retention=conf['hours']);data={}
        elif path=='/history':data=history
        elif path=='/history.csv':r.fulfill(status=200,content_type='text/csv',body='timestamp;version\n');return
        elif path=='/metrics':data=dict(camera_names=[],cameras=[])
        else:data={}
        r.fulfill(status=200,content_type='application/json',body=json.dumps(data))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1591,'height':1000},timezone_id='Europe/Berlin',accept_downloads=True)
        page.route('http://dcc.test/**',route)
        page.on('dialog',lambda d:d.accept())
        for width in (1591,390,320):
            page.set_viewport_size({'width':width,'height':920});headers=[]
            for path in ps:
                page.goto('http://dcc.test'+path)
                head=page.locator('.dcc-header').bounding_box();nav=page.locator('.dcc-nav').bounding_box()
                headers.append((head['x'],head['y'],head['width'],nav['y'],nav['height']))
                assert page.locator('.dcc-nav [aria-current=page]').count()==1
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(width,path)
                if width!=320 and os.getenv('DCC_SCREENSHOTS'):page.screenshot(path=str(Path(os.environ['DCC_SCREENSHOTS'])/(str(width)+'-'+(path.strip('/') or 'live')+'.png')))
            assert len(set(headers))==1,(width,headers)
        page.goto('http://dcc.test/configuration#cameras')
        page.locator('#save').wait_for()
        page.get_by_role('button',name='Nach unten').first.click()
        page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent==='Gespeichert.'")
        assert layout[0]['channel']==1
        assert not requests
        page.locator('#refreshReceiver').click();page.wait_for_function("document.querySelector('#readStatus').textContent.includes('abgeschlossen')")
        assert requests==['/configuration/read']
        page.set_viewport_size({'width':1300,'height':900})
        page.goto('http://dcc.test/monitor')
        page.wait_for_function("!document.querySelector('#hours').disabled")
        page.select_option('#interval','2');page.select_option('#retention','1')
        assert page.locator('#hours').input_value()=='1'
        assert page.evaluate('appliedHours')==24
        page.evaluate('loadHistory()');page.wait_for_timeout(200)
        assert page.locator('#retention').input_value()=='1'
        page.locator('#apply').click();page.wait_for_function("appliedHours===1&&!applying")
        with page.expect_download() as dl:page.locator('#export').click()
        assert dl.value.suggested_filename=='DCC_1.5.1_Messwerte-1h.csv'
        page.select_option('#interval','5');page.select_option('#retention','24')
        page.locator('#apply').click();page.wait_for_function("appliedHours===24&&!applying")
        with page.expect_download() as dl:page.locator('#export').click()
        assert dl.value.suggested_filename=='DCC_1.5.1_Messwerte-24h.csv'
        browser.close()
    print('Chromium: 4 Seiten bei 1591/390/320 px, gleiche Header, kein horizontaler Überlauf, lokale Kamerareihenfolge, Abruf nur per Klick, Monitor 1h/24h und CSV: OK')

if __name__=='__main__':run()
