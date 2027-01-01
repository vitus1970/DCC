"""Focused 1.4.0 checks; no device access."""
import datetime as dt
import json
import socket
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import dcc
from dcc_archive import Archive
from dcc_config_read import clock_sample,inventory,send

class ConfigurationTests(unittest.TestCase):
    def test_calendar_month_and_reference(self):
        t=dt.datetime(2026,12,30,19,24,54,tzinfo=dt.timezone.utc)
        sample=clock_sample(inventory(1000,0,b'<dev_cfg year="2026" month="11" day="30" hour="21" minute="24" second="53"/>'),t,t,0)
        self.assertEqual(sample['receiver_wall_time'],'2026-12-30T21:24:53')
        self.assertEqual(sample['reference_utc'],t.isoformat())
        invalid=clock_sample(inventory(1000,0,b'<dev_cfg year="2026" month="12" day="30" hour="21" minute="24" second="53"/>'),t,t,0)
        self.assertIsNone(invalid['receiver_wall_time'])
    def test_read_only(self):
        a,b=socket.socketpair()
        with a,b:
            for cmd in (1001,1003,1005,1007,1011,1015,1017,1022,300):
                with self.assertRaises(ValueError):send(a,1,cmd)
            with self.assertRaises(ValueError):send(a,1,1101,mask=15,body=b'bad')
    def test_header(self):
        for p in (dcc.PAGE,dcc.MONITOR,dcc.ARCHIVE_PAGE,dcc.SETTINGS):
            self.assertEqual(p.count(b'aria-current="page"'),1)
            self.assertEqual(p.count(b'class="dcc-nav"'),1)
            self.assertIn(b'Konfiguration</a>',p)
            self.assertNotIn(b'>Kameras</a>',p)
    def test_browser_titles(self):
        for page, title in (
            (dcc.PAGE, "DCC Liveansicht"),
            (dcc.ARCHIVE_PAGE, "DCC Wiedergabe"),
            (dcc.MONITOR, "DCC Systemmonitor"),
            (dcc.SETTINGS, "DCC Konfiguration"),
        ):
            self.assertEqual(page.count(b"<title>"), 1)
            self.assertIn(f"<title>{title}</title>".encode(), page)

    def test_authenticated_read_busy_and_layout(self):
        args=SimpleNamespace(host='test',user='test',password='test',jpeg=False)
        pool=dcc.StreamPool(args,{0:'Kamera 1',1:'Kamera 2'})
        archive=Archive(args,pool.names)
        with tempfile.TemporaryDirectory() as td:
            pool.layout=dcc.Layout(pool.names,Path(td)/'layout.json')
            server=ThreadingHTTPServer(('127.0.0.1',0),dcc.handler(pool,b'Basic dmlld2VyOnBhc3N3b3Jk',archive))
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            base='http://127.0.0.1:'+str(server.server_port)
            import http.cookiejar
            http=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def get(path):return http.open(base+path,timeout=4)
            try:
                with self.assertRaises(urllib.error.HTTPError) as err:get('/configuration/read')
                self.assertEqual(err.exception.code,401)
                with http.open(base+'/login',data=b'user=viewer&password=password'):pass
                with patch('dcc.receiver_report',return_value={'complete':True}) as read:
                    for p in ('/configuration','/settings'):
                        with get(p) as res:self.assertIn(b'Kameranamen und Reihenfolge',res.read())
                    read.assert_not_called()
                    with archive.device:
                        with self.assertRaises(urllib.error.HTTPError) as err:get('/configuration/read')
                        self.assertEqual(err.exception.code,409)
                    with get('/configuration/read') as res:self.assertTrue(json.load(res)['complete'])
                    read.assert_called_once_with(args,[1,2])
                    self.assertFalse(archive.device.locked())
                with patch('dcc.receiver_report',side_effect=OSError):
                    with self.assertRaises(urllib.error.HTTPError) as err:get('/configuration/read')
                    self.assertEqual(err.exception.code,502)
                    self.assertFalse(archive.device.locked())
                data=[dict(channel=1,name='Hof'),dict(channel=0,name='Tür')]
                req=urllib.request.Request(base+'/layout',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
                with http.open(req) as res:self.assertEqual(json.load(res),data)
                with get('/layout') as res:self.assertEqual(json.load(res),data)
                self.assertFalse(pool.workers)
            finally:server.shutdown();server.server_close();archive.close();pool.close();th.join(2)
