"""Offline regression tests. Optional original BINs through DCC_TEST_* variables."""
import base64
import contextlib
import http.cookiejar
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import struct
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error
import urllib.parse

import dcc
import dcc_archive as ar
from dcc_file_query_probe_v7 import H,MAGIC,payload,read
from dcc_recordings import parse_packet,Recording
from dcc_playback_probe import MEDIA,MediaParser,Window,receive_playback,Control

BIN=os.getenv('DCC_TEST_PLAYBACK')
CAT=os.getenv('DCC_TEST_CATALOGUE')
DAY='2026-12-22'
START,END=1797897601,1797897640
def packet(seq,cmd,status=0,body=b'',typ=1):
    return H.pack(MAGIC,seq,cmd,typ,0,0,status,len(body))+body
def recv(sock):
    deadline=time.monotonic()+5
    h=H.unpack(read(sock,H.size,deadline))
    return h,read(sock,h[7],deadline)
def media(t,kind=0):
    b=b'\0\0\0\1abc'
    return MEDIA.pack(MAGIC,0,kind,0,2,0,1920,1080,t,0,len(b))+b

class ProtocolTests(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(ar.day_bounds(DAY),(1797897600,1797984000))
        self.assertEqual(ar.month_days(payload('get_record_month_reply',record_info=15728640),2026,12),[21,22,23,24])
        with self.assertRaises(ar.ArchiveError): ar.day_bounds('2026-02-31')
    def test_ranges(self):
        for header,expected in [(None,(0,99,200)),('bytes=0-1',(0,1,206)),('bytes=90-',(90,99,206)),('bytes=-20',(80,99,206)),('bytes=5-999',(5,99,206))]:
            self.assertEqual(ar.safe_range(header,100),expected)
        for header in ['bytes=100-','bytes=2-1','bytes=-0','bytes=0-1,4-5']:
            with self.assertRaises(ValueError): ar.safe_range(header,100)
    def test_catalogue_filter(self):
        a,b=ar.day_bounds(DAY)
        rows=[Recording('a',1,a-1,a,2),Recording('b',2,a+1,a+40,2),Recording('b',2,a+1,a+40,2),Recording('c',1,b,b+1,2)]
        self.assertEqual([x.file_name for x in ar.catalogue_rows(rows,a,b)],['a','b'])
    @unittest.skipUnless(CAT,'Original-Katalog-BIN nicht angegeben')
    def test_real_catalogue_protocol(self):
        raw=Path(CAT).read_bytes(); s,server=socket.socketpair(); m,ms=socket.socketpair(); errors=[]; cmds=[]
        def fake():
            try:
                h,_=recv(server); cmds.append(h[2])
                server.sendall(packet(0,100,body=payload('login_reply',login_id=123,data_port=6002)))
                ms.sendall(packet(0,800,body=struct.pack('<I',456),typ=0))
                h,b=recv(server); cmds.append(h[2]); assert b'file_type="-1"' in b
                server.sendall(packet(1,700))
                h,b=recv(ms); cmds.append(h[2]); assert b==struct.pack('<II',50,14400)
                ms.sendall(raw[:13]); ms.sendall(raw[13:])
                h,_=recv(ms); cmds.append(h[2])
                ms.sendall(packet(0,701,0xffffffff))
                h,_=recv(server); cmds.append(h[2]); server.sendall(packet(3,702))
            except BaseException as e: errors.append(e)
            finally: server.close(); ms.close()
        t=threading.Thread(target=fake,daemon=True);t.start()
        receiver=ar.Receiver(SimpleNamespace(host='test',user='test',password='test'))
        with patch('dcc_archive.socket.create_connection',side_effect=[s,m]):
            rows,complete=receiver.catalogue(1,*ar.day_bounds(DAY))
        t.join(5);self.assertFalse(t.is_alive());self.assertFalse(errors,errors)
        self.assertEqual(cmds,[100,700,701,701,702]);self.assertTrue(complete)
        self.assertEqual(len(rows),32);self.assertEqual((rows[0].start_time,rows[0].stop_time),(START,END))
    def test_cancel_receive(self):
        s,p=socket.socketpair();m,mp=socket.socketpair();cancel=threading.Event()
        with s,p,m,mp:
            w=Window(100,101,io.BytesIO());cancel.set()
            receive_playback(Control(s,123),m,2,w,3,.2,3,1024,cancel)
            self.assertEqual(w.stats.reason,'Abbruch')
    def test_cancel_live_sends_stop(self):
        s,server=socket.socketpair(); m,ms=socket.socketpair(); cancel=threading.Event()
        errors=[]; cmds=[]
        def fake():
            try:
                h,_=recv(server); cmds.append(h[2]); server.sendall(packet(0,100,body=payload('login_reply',login_id=123,data_port=6002)))
                ms.sendall(packet(0,800,body=struct.pack('<I',456),typ=0))
                h,_=recv(server);cmds.append(h[2]);server.sendall(packet(1,300))
                h,_=recv(ms);cmds.append(h[2]);cancel.set()
                h,_=recv(server);cmds.append(h[2]);server.sendall(packet(2,302))
            except BaseException as e: errors.append(e)
            finally: server.close();ms.close()
        t=threading.Thread(target=fake,daemon=True);t.start()
        args=SimpleNamespace(host='test',user='test',channel=2,seconds=4,interval=1,requests=3,max_mib=1)
        w=Window(100,101,io.BytesIO())
        with patch('dcc_playback_probe.socket.create_connection',side_effect=[s,m]):
            ar.live(args,100,101,w,password='test',cancel=cancel)
        t.join(5);self.assertFalse(t.is_alive());self.assertFalse(errors,errors)
        self.assertEqual(cmds,[100,300,303,302]);self.assertEqual(w.stats.stop_status,0);self.assertEqual(w.stats.reason,'Abbruch')
    @unittest.skipUnless(BIN,'Original-Playback-BIN nicht angegeben')
    def test_original_live_transport(self):
        raw=Path(BIN).read_bytes()
        # cut precisely after first video beyond selected recording.
        pos=0
        while pos+44<=len(raw):
            h=MEDIA.unpack_from(raw,pos);pos+=44+h[10]
            if h[2] in (0,1) and h[8]>END:break
        s,server=socket.socketpair();m,ms=socket.socketpair();errors=[];cmds=[]
        def fake():
            try:
                h,_=recv(server);cmds.append(h[2]);server.sendall(packet(0,100,body=payload('login_reply',login_id=123,data_port=6002)))
                ms.sendall(packet(0,800,body=struct.pack('<I',456),typ=0))
                h,_=recv(server);cmds.append(h[2]);server.sendall(packet(1,300))
                h,_=recv(ms);cmds.append(h[2])
                for i in range(0,pos,32768): ms.sendall(raw[i:min(i+32768,pos)])
                h,_=recv(server);cmds.append(h[2]);server.sendall(packet(2,302))
            except BaseException as e:errors.append(e)
            finally:server.close();ms.close()
        t=threading.Thread(target=fake,daemon=True);t.start()
        args=SimpleNamespace(host='test',user='test',channel=2,seconds=8,interval=1,requests=10,max_mib=16)
        with patch('dcc_playback_probe.socket.create_connection',side_effect=[s,m]):
            w=Window(START,END,io.BytesIO());ar.live(args,START,END,w,password='test')
        t.join(6);self.assertFalse(t.is_alive());self.assertFalse(errors,errors)
        self.assertEqual(cmds,[100,300,303,302]);self.assertEqual((w.stats.selected,w.stats.after,w.stats.stop_status),(397,1,0))

@unittest.skipUnless(BIN and CAT,'Original-BINs nicht angegeben')
class HTTPTests(unittest.TestCase):
    def test_auth_catalogue_playback_download_compat(self):
        args=SimpleNamespace(host='test',user='test',password='test',jpeg=False)
        pool=dcc.StreamPool(args,{1:'Kamera 2'})
        archive=ar.Archive(args,pool.names)
        with tempfile.TemporaryDirectory() as tmp:
            pool.layout=dcc.Layout(pool.names,Path(tmp)/'layout.json')
            credential=b'Basic '+base64.b64encode(b'viewer:example-password')
            server=dcc.ThreadingHTTPServer(('127.0.0.1',0),dcc.handler(pool,credential,archive))
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            base='http://127.0.0.1:'+str(server.server_port)
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def get(path,headers=None): return client.open(urllib.request.Request(base+path,headers=headers or {}),timeout=10)
            def post(path,obj,headers=None): return client.open(urllib.request.Request(base+path,data=json.dumps(obj).encode(),headers={'Content-Type':'application/json',**(headers or {})}),timeout=10)
            def js(path): 
                with get(path) as r: return json.load(r)
            def fake_live(a,start,end,window,password=None,cancel=None):
                parser=MediaParser()
                with open(BIN,'rb') as f:
                    while chunk:=f.read(16384):
                        window.stats.received+=len(chunk)
                        for p in parser.feed(chunk):
                            if window.packet(p):
                                window.stats.reason='Aufzeichnungsgrenze';window.stats.stop_status=0;return window.stats
                raise AssertionError('Grenze fehlt')
            try:
                with self.assertRaises(urllib.error.HTTPError) as e: js('/archive/day?channel=1&date='+DAY)
                self.assertEqual(e.exception.code,401)
                with client.open(base+'/login',data=urllib.parse.urlencode(dict(user='viewer',password='example-password')).encode()) as r: self.assertEqual(r.status,200)
                with get('/playback') as r: self.assertIn(b'Tageszeitleiste',r.read())
                archive.receiver.month=lambda y,m:[21,22,23,24]
                archive.receiver.catalogue=lambda *a:(parse_packet(Path(CAT).read_bytes()),True)
                self.assertEqual(js('/archive/month?date='+DAY)['days'],[21,22,23,24])
                data=js('/archive/day?channel=1&date='+DAY)
                self.assertEqual(len(data['rows']),32)
                r=data['rows'][0]; request=dict(channel=1,date=DAY,record=r['id'],start=START,end=END)
                with self.assertRaises(urllib.error.HTTPError) as e: post('/archive/start',request,{'Origin':'http://evil.invalid'})
                self.assertEqual(e.exception.code,403)
                with self.assertRaises(urllib.error.HTTPError) as e: post('/archive/start',{**request,'start':START-1})
                self.assertEqual(e.exception.code,409)
                with patch('dcc_archive.live',fake_live):
                    with post('/archive/start',request) as rr: j=json.load(rr)
                    token=j['id']
                    for _ in range(150):
                        result=js('/archive/status?id='+token)
                        if result['state'] not in ar.ACTIVE:break
                        time.sleep(.1)
                    self.assertEqual(result['state'],'ready',result)
                    self.assertEqual((result['frames'],result['stop'],result['meta']['codec_name']),(397,0,'hevc'))
                    self.assertAlmostEqual(float(result['meta']['duration']),39.7)
                    path='/archive/media/'+token+'/original'
                    with get(path,{'Range':'bytes=0-31'}) as rr:
                        self.assertEqual(rr.status,206); self.assertEqual(len(rr.read()),32);self.assertIn('bytes 0-31/',rr.headers['Content-Range'])
                    with client.open(urllib.request.Request(base+path,method='HEAD')) as rr: self.assertEqual(rr.status,200);self.assertGreater(int(rr.headers['Content-Length']),1000)
                    with get(path+'?download=1') as rr:
                        self.assertIn('attachment',rr.headers['Content-Disposition']);self.assertGreater(len(rr.read()),1000)
                    with self.assertRaises(urllib.error.HTTPError) as e: get(path,{'Range':'bytes=999999999-'})
                    self.assertEqual(e.exception.code,416)
                    # Original and compatibility copy remain separate.
                    with post('/archive/compat',{'id':token}) as rr: self.assertEqual(json.load(rr)['state'],'compat')
                    for _ in range(300):
                        result=js('/archive/status?id='+token)
                        if result['state']!='compat': break
                        time.sleep(.1)
                    self.assertTrue(result['compat'],result)
                    for variant in ('original','compat'):
                        with archive.open_media(token,variant) as f:
                            subprocess.run(['ffmpeg','-v','error','-xerror','-i',f.name,'-f','null','-'],check=True,timeout=60)
                            codec=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=codec_name','-of','csv=p=0',f.name],text=True).strip()
                            self.assertEqual(codec,'hevc' if variant=='original' else 'h264')
                    with get('/archive/media/'+token+'/compat',{'Range':'bytes=0-15'}) as rr: self.assertEqual(rr.status,206)
                    with post('/archive/cancel',{'id':token}) as rr: self.assertEqual(rr.status,200)
                    with self.assertRaises(urllib.error.HTTPError) as e: js('/archive/status?id='+token)
                    self.assertEqual(e.exception.code,404)
                self.assertEqual(archive.metrics()['playback_jobs'],0)
                self.assertEqual(archive.metrics()['playback_cached'],0)
                self.assertTrue(all(not w.is_alive() for w in pool.workers.values()))
            finally:
                server.shutdown();server.server_close();archive.close();pool.close();th.join(2)
