"""Authenticated streaming integration using original receiver capture and fake transport."""
import base64, http.cookiejar, json, os, time, threading, tempfile, subprocess, unittest
import urllib.request, urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import dcc
from dcc_archive import Archive
from dcc_playback_probe import MediaParser
from dcc_recordings import parse_packet
from test_stream import collect,args,wait_for
from dcc_stream import Job,Manager,MAX_QUEUE,MAX_SEGMENTS

BIN=os.getenv('DCC_TEST_PLAYBACK')
CAT=os.getenv('DCC_TEST_CATALOGUE')
START,END=1797897601,1797897640
DAY='2026-12-22'

@unittest.skipUnless(BIN and CAT,'Original-BINs fehlen')
class IntegrationTests(unittest.TestCase):
    def test_auto_fps_seek_and_pause_expiry(self):
        m=Manager(args())
        try:
            j=m.start(1797897610,1797897620,2,None,False)
            collect(j,78,'hevc')
            self.assertEqual(j.status()['fps'],10)
            self.assertEqual(j.status()['first'],1797897613254118)
            j=m.start(START,END,2,None,False)
            wait_for(lambda:j.queue.next>=MAX_SEGMENTS)
            j.pause();self.assertTrue(j.resume());j.pause()
            j.paused_since=time.monotonic()-31;j.expire_pause();j.worker.join(10)
            self.assertFalse(j.worker.is_alive());self.assertFalse(j.status()['ffmpeg'])
            self.assertTrue(j.pause_expired);self.assertEqual(j.queue.bytes,0)
        finally:m.close()

    def test_authenticated_stream_and_export_exclusion(self):
        a=SimpleNamespace(host='test',user='test',password='test',jpeg=False)
        pool=dcc.StreamPool(a,{1:'Eingang',3:'Hof'})
        archive=Archive(a,pool.names)
        with tempfile.TemporaryDirectory() as tmp:
            pool.layout=dcc.Layout(pool.names,Path(tmp)/'layout.json')
            credential=b'Basic '+base64.b64encode(b'viewer:example-password')
            server=ThreadingHTTPServer(('127.0.0.1',0),dcc.handler(pool,credential,archive))
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            base='http://127.0.0.1:'+str(server.server_port)
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def get(path):return client.open(base+path,timeout=10)
            def js(path):
                with get(path) as r:return json.load(r)
            def post(path,obj,headers=None):
                req=urllib.request.Request(base+path,data=json.dumps(obj).encode(),headers={'Content-Type':'application/json',**(headers or {})})
                with client.open(req,timeout=10) as r:return json.load(r)
            commands=[]
            def fake_live(a,start,end,window,password=None,cancel=None):
                commands.append((a.channel,start,end));p=MediaParser();stats=window.stats
                stats.requests=1
                try:
                    with open(BIN,'rb') as f:
                        while chunk:=f.read(16384):
                            if cancel.is_set(): return stats
                            stats.received+=len(chunk)
                            for packet in p.feed(chunk):
                                if window.packet(packet):stats.reason='Aufzeichnungsgrenze';return stats
                    raise AssertionError('Grenze fehlt')
                finally:stats.stop_status=0
            try:
                for path in ['/archive/stream/config','/archive/stream/status?id=bad','/archive/stream/init?id=bad','/archive/stream/fragment?id=bad&seq=0']:
                    with self.assertRaises(urllib.error.HTTPError) as e:js(path)
                    self.assertEqual(e.exception.code,401)
                with client.open(base+'/login',data=b'user=viewer&password=example-password') as r:self.assertEqual(r.status,200)
                conf=js('/archive/stream/config');self.assertEqual(conf['channels'],[1,3]);self.assertEqual(conf['names']['3'],'Hof')
                with get('/playback') as r:
                    html=r.read();self.assertIn(b'MP4-Export',html);self.assertIn(b'/archive/stream/init',html)
                archive.receiver.month=lambda *a:[22]
                archive.receiver.catalogue=lambda *a:(parse_packet(Path(CAT).read_bytes()),True)
                day=js('/archive/day?channel=1&date='+DAY)
                row=day['rows'][0];req=dict(channel=1,date=DAY,record=row['id'],start=START,end=END,compat=False,fps=None,csrf=conf['csrf'])
                prefix='/archive/stream/'
                for payload,headers,expected in [(dict(req,csrf='bad'),None,403),(req,{'Origin':'http://evil.invalid'},403),(dict(req,end=END+100),None,409),(dict(req,channel=2),None,400)]:
                    with self.assertRaises(urllib.error.HTTPError) as e:post(prefix+'start',payload,headers)
                    self.assertEqual(e.exception.code,expected)
                with patch('dcc_stream.live',fake_live):
                    started=post(prefix+'start',req);token=started['id'];params=dict(id=token,csrf=conf['csrf'])
                    wait_for(lambda:js(prefix+'status?id='+token)['fragments']>=MAX_SEGMENTS)
                    wait_for(lambda:js('/metrics')['playback_streams']==1);m=js('/metrics');self.assertEqual(m['playback_streams'],1);self.assertEqual(m['playback_detail']['camera'],'Eingang');self.assertGreater(m['active'],0);self.assertLessEqual(m['playback_queue_bytes'],MAX_QUEUE);h=js('/history?hours=1');self.assertTrue(any(r['playback_streams']==1 for r in h['rows']));self.assertTrue(any(r['archive_rx_bytes']>0 for r in h['rows']))
                    with self.assertRaises(urllib.error.HTTPError) as e:post(prefix+'start',req)
                    self.assertEqual(e.exception.code,409)
                    with self.assertRaises(urllib.error.HTTPError) as e:post('/archive/start',req)
                    self.assertEqual(e.exception.code,409)
                    self.assertEqual(post(prefix+'speed',dict(params,speed=4))['speed'],4)
                    with self.assertRaises(urllib.error.HTTPError) as e:post(prefix+'speed',dict(params,speed=16))
                    self.assertEqual(e.exception.code,400)
                    self.assertEqual(post(prefix+'speed',dict(params,speed=1))['id'],token)
                    ps=post(prefix+'pause',params);self.assertIsNotNone(ps['paused_remaining'])
                    rs=post(prefix+'resume',params);self.assertTrue(rs['can_resume']);self.assertEqual(rs['id'],token)
                    # Assemble exact stream over authenticated HTTP.
                    out=Path(tmp)/'stream.mp4'
                    with out.open('wb') as f:
                        with get(prefix+'init?id='+token) as r:f.write(r.read())
                        seq=0
                        for _ in range(120):
                            with get(prefix+'fragment?id='+token+'&seq='+str(seq)) as r:
                                if r.status==204 and r.headers['X-Done']=='1':break
                                if r.status==200:f.write(r.read());seq+=1
                        else:self.fail('Fragmentende fehlt')
                    wait_for(lambda:not js(prefix+'status?id='+token)['worker'])
                    st=js(prefix+'status?id='+token)
                    self.assertEqual((st['frames'],st['fps'],st['stop'],st['output_width'],st['output_height']),(397,10,0,1920,1080))
                    self.assertEqual(commands[0],(2,START,END))
                    cmd=['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=codec_name,nb_read_frames','-of','json',str(out)]
                    stream=json.loads(subprocess.check_output(cmd))['streams'][0]
                    self.assertEqual(stream,{'codec_name':'h264','nb_read_frames':'397'})
                    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,timeout=30)
                    post(prefix+'stop',params)
                    # Start new compatible job, cancel while it is active.
                    j=post(prefix+'start',dict(req,profile='sd'));token2=j['id']
                    wait_for(lambda:js(prefix+'status?id='+token2)['fragments']>0)
                    post(prefix+'stop',dict(id=token2,csrf=conf['csrf']))
                    wait_for(lambda:not js(prefix+'status?id='+token2)['worker'])
                    self.assertFalse(archive.device.locked())
                # Original MP4 export still uses the former DCC 1.1 endpoint.
                with patch('dcc_archive.live',fake_live):
                    ex=post('/archive/start',req);eid=ex['id']
                    wait_for(lambda:js('/archive/status?id='+eid)['state']=='ready')
                    self.assertEqual(js('/archive/status?id='+eid)['meta']['codec_name'],'hevc')
                    with get('/archive/media/'+eid+'/original?download=1') as r:self.assertIn('attachment',r.headers['Content-Disposition']);self.assertGreater(len(r.read()),1000)
                    post('/archive/cancel',dict(id=eid))
                # Simulate lost browser: idle timeout does not require client stop.
                with patch('dcc_stream.live',fake_live):
                    j=post(prefix+'start',req);token=j['id'];wait_for(lambda:archive.streams.job.queue.next>=MAX_SEGMENTS)
                    archive.streams.job.seen=time.monotonic()-26
                    wait_for(lambda:not archive.streams.job.worker.is_alive())
                    self.assertFalse(archive.device.locked());self.assertEqual(archive.streams.job.queue.bytes,0)
            finally:server.shutdown();server.server_close();archive.close();pool.close();th.join(2)
