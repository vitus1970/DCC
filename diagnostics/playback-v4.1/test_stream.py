"""Offline-only tests using the original V2 capture (DCC_TEST_PLAYBACK)."""
import io
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from dcc_stream import Job, Manager, BoundedQueue, MAX_QUEUE, MAX_SEGMENTS, read_box
from dcc_playback_v41 import handler
from dcc_catalogue import Catalogue
from dcc_file_query_probe_v7 import H,MAGIC,payload,read

BIN=os.getenv('DCC_TEST_PLAYBACK')
START,END=1797897601,1797897640
def args(speed=0):
    return SimpleNamespace(offline=Path(BIN),replay_speed=speed,recordings=None)
def wait_for(pred,seconds=15):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if pred():return
        time.sleep(.025)
    raise AssertionError('Zeitlimit')
def collect(j,expected,codec):
    try:
        wait_for(lambda:j.queue.init is not None or not j.worker.is_alive())
        assert j.queue.init is not None,j.status()
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'assembled.mp4'
            with p.open('wb') as f:
                f.write(j.queue.init);seq=0; deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    b,done=j.queue.get(seq,.5)
                    if b:
                        f.write(b);seq+=1
                    if done:break
                else:raise AssertionError('Fragmentende fehlt')
            j.worker.join(10)
            assert j.state=='done',j.status()
            s=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=codec_name,width,height,nb_read_frames,duration','-of','json',str(p)]))['streams'][0]
            assert s['codec_name']==codec,s
            assert int(s['nb_read_frames'])==expected,s
            assert abs(float(s['duration'])-expected/10)<0.11,s
            subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(p),'-f','null','-'],check=True,timeout=60)
            return s
    finally:
        if j.worker.is_alive():j.stop();j.worker.join(5)

class UnitTests(unittest.TestCase):
    def test_box_bounds(self):
        with self.assertRaises(ValueError):read_box(io.BytesIO(struct.pack('>I4s',MAX_QUEUE+1,b'mdat')))
        self.assertEqual(read_box(io.BytesIO(struct.pack('>I4s',8,b'free')))[0],b'free')
    def test_queue_backpressure_retry(self):
        stop=threading.Event();q=BoundedQueue(stop)
        for i in range(MAX_SEGMENTS):q.put(bytes([i]))
        t=threading.Thread(target=lambda:q.put(b'x'));t.start()
        time.sleep(.1);self.assertTrue(t.is_alive())
        self.assertEqual(q.get(0)[0],b'\0');self.assertEqual(q.get(0)[0],b'\0')
        self.assertTrue(t.is_alive())
        self.assertEqual(q.get(1)[0],b'\1')
        t.join(1);self.assertFalse(t.is_alive());self.assertLessEqual(len(q.items),MAX_SEGMENTS)
        self.assertLessEqual(q.peak,MAX_QUEUE)
        stop.set();q.discard()

@unittest.skipUnless(BIN,'Original-BIN nicht angegeben')
class StreamTests(unittest.TestCase):
    def test_native_complete(self):
        j=Job(args(10),START,END,2,10,False);j.worker.start()
        wait_for(lambda:j.queue.next>0)
        self.assertLess(j.window.stats.selected,397)
        self.assertEqual(j.state,'streaming')
        print('Erstes Fragment bei',j.window.stats.selected,'Bildern nach',j.status()['first_fragment_s'],'Sekunden (10x)')
        s=collect(j,397,'hevc');self.assertEqual((s['width'],s['height']),(1920,1080))
        self.assertEqual(j.window.stats.after,1);self.assertEqual(j.queue.next,40)
    def test_compat(self):
        j=Job(args(),START,END,2,10,True);j.worker.start()
        s=collect(j,397,'h264');self.assertEqual((s['width'],s['height']),(960,540))
    def test_pause_resume_and_limit(self):
        m=Manager(args(0))
        try:
            j=m.start(START,END,2,10,False)
            wait_for(lambda:len(j.queue.items)>=MAX_SEGMENTS)
            self.assertLessEqual(j.queue.bytes,MAX_QUEUE)
            j.stop();j.worker.join(5);self.assertFalse(j.worker.is_alive());self.assertEqual(j.state,'cancelled')
            self.assertEqual(j.queue.bytes,0)
            k=m.start(1797897610,1797897620,2,10,False)
            collect(k,78,'hevc');self.assertEqual(k.window.stats.first,1797897613254118)
        finally:m.close()
    def test_realtime_first_fragment(self):
        j=Job(args(1),START,END,2,10,False);j.worker.start()
        try:
            wait_for(lambda:j.queue.next>0,12)
            print('Erstes Fragment 1x:',j.status()['first_fragment_s'],'s, Bilder',j.window.stats.selected)
            self.assertLess(j.window.stats.selected,397)
            j.stop();j.worker.join(5);self.assertFalse(j.worker.is_alive());self.assertEqual(j.state,'cancelled')
        finally:
            if j.worker.is_alive():j.stop();j.worker.join(5)
    def test_live_stop_with_slow_consumer_and_keepalive(self):
        a=SimpleNamespace(offline=None,host='test',user='test',password='test',replay_speed=0)
        control,server=socket.socketpair();media,ms=socket.socketpair()
        commands=[];errors=[]
        def pkt(seq,cmd,body=b'',typ=1):return H.pack(MAGIC,seq,cmd,typ,0,0,0,len(body))+body
        def recv(s):
            deadline=time.monotonic()+10;h=H.unpack(read(s,H.size,deadline));return h,read(s,h[7],deadline)
        def fake():
            try:
                h,_=recv(server);commands.append(h[2]);server.sendall(pkt(0,100,payload('login_reply',login_id=123,data_port=6002)))
                ms.sendall(pkt(0,800,struct.pack('<I',456),0))
                h,_=recv(server);commands.append(h[2]);server.sendall(pkt(1,300))
                h,_=recv(ms);commands.append(h[2])
                def send_media():
                    try:ms.sendall(Path(BIN).read_bytes())
                    except OSError:pass
                sender=threading.Thread(target=send_media,daemon=True);sender.start()
                # Allow pipe to fill; keepalive must still be answered.
                time.sleep(.3);server.sendall(pkt(7,801,typ=0))
                h,_=recv(server);commands.append(h[2]);assert h[2]==801 and h[3]==1
                h,_=recv(server);commands.append(h[2]);assert h[2]==302
                server.sendall(pkt(2,302))
            except BaseException as e:errors.append(e)
            finally:server.close();ms.close()
        t=threading.Thread(target=fake,daemon=True);t.start()
        j=Job(a,START,END,2,10,False)
        with patch('dcc_playback_probe.socket.create_connection',side_effect=[control,media]):
            j.worker.start()
            wait_for(lambda:len(j.queue.items)>=MAX_SEGMENTS,8)
            wait_for(lambda:801 in commands,4)
            j.stop();j.worker.join(10)
        t.join(3);self.assertFalse(errors,errors);self.assertFalse(j.worker.is_alive())
        self.assertEqual(commands,[100,300,303,801,302]);self.assertEqual(j.window.stats.stop_status,0)
    def test_http(self):
        m=Manager(args(10));s=ThreadingHTTPServer(('127.0.0.1',0),handler(m,dict(start=START,end=END,channel=2,fps=10,offline=True,speed=10),Catalogue(m.args,m,[2])))
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start();base='http://127.0.0.1:'+str(s.server_port)
        def get(p):return urllib.request.urlopen(base+p,timeout=10)
        def api(p,data=None):
            if data is None:
                with get(p) as r:return json.load(r)
            req=urllib.request.Request(base+p,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=10) as r:return json.load(r)
        try:
            conf=api('/config');day=api('/day?channel=2&date=2026-12-22');params=dict(start=START,end=END,channel=2,fps=10,compat=False,date=day['date'],record=day['rows'][0]['id'])
            with self.assertRaises(urllib.error.HTTPError) as e:api('/start',params)
            self.assertEqual(e.exception.code,403)
            j=api('/start',{**params,'csrf':conf['csrf']});token=j['id']
            wait_for(lambda:api('/status?id='+token)['fragments']>0)
            with get('/init?id='+token) as r:self.assertEqual(r.status,200);self.assertIn(b'moov',r.read())
            with get('/fragment?id='+token+'&seq=0') as r:self.assertEqual(r.status,200);self.assertIn(b'moof',r.read())
            p=api('/pause',dict(id=token,csrf=conf['csrf']));self.assertIsNotNone(p['paused_remaining'])
            r=api('/resume',dict(id=token,csrf=conf['csrf']));self.assertTrue(r['can_resume']);self.assertEqual(r['id'],token)
            api('/stop',dict(id=token,csrf=conf['csrf']))
            wait_for(lambda:not api('/status?id='+token)['worker'])
            self.assertFalse(api('/status?id='+token)['ffmpeg'])
        finally:s.shutdown();s.server_close();m.close();t.join(2)
