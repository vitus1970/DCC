#!/usr/bin/env python3
"""DCC Playback Diagnose V4.1: local browser-based fragmented MP4 streaming."""
import argparse
import getpass
import json
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from dcc_stream import Manager
from dcc_recordings import parse_packet
from dcc_catalogue import Catalogue, ArchiveError, day_bounds
import datetime as dt
from xml.etree.ElementTree import ParseError

HERE=Path(__file__).resolve().parent
def handler(manager,config,catalogue):
    page=(HERE/'player.html').read_bytes()
    csrf=secrets.token_urlsafe(24)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def valid_host(self):
            return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
        def send(self,b,typ='application/json',code=200,**headers):
            self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(b)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            for k,v in headers.items():self.send_header(k,str(v))
            self.end_headers()
            try:self.wfile.write(b)
            except (BrokenPipeError,ConnectionResetError):pass
        def js(self,obj,code=200): self.send(json.dumps(obj).encode(),code=code)
        def error(self,e):
            code=e.status if isinstance(e,ArchiveError) else 404 if isinstance(e,KeyError) else 409 if isinstance(e,RuntimeError) else 400
            self.js({'error':str(e)},code)
        def do_GET(self):
            if not self.valid_host():self.js({'error':'Nur lokaler Zugriff'},403);return
            u=urlsplit(self.path);q=parse_qs(u.query)
            try:
                if u.path=='/':self.send(page,'text/html; charset=utf-8');return
                if u.path=='/config':self.js(dict(config,csrf=csrf));return
                if u.path=='/month':self.js(catalogue.month(q['date'][0],q.get('refresh')==['1']));return
                if u.path=='/day':self.js(catalogue.day(int(q['channel'][0]),q['date'][0],q.get('refresh')==['1']));return
                j=manager.get(q['id'][0])
                if u.path=='/status':self.js(j.status());return
                if u.path=='/init':
                    with j.queue.cv:data=j.queue.init
                    if data is None:self.send(b'',code=204)
                    else:self.send(data,'video/mp4')
                    return
                if u.path=='/fragment':
                    seq=int(q['seq'][0])
                    if seq<0:raise ValueError('Sequenz ungültig')
                    data,ended=j.queue.get(seq)
                    self.send(data or b'','video/mp4',200 if data else 204,**{'X-Done':'1' if ended else '0'})
                    return
                self.js({'error':'Unbekannte Route'},404)
            except (ValueError,TypeError,KeyError,RuntimeError,ArchiveError,OSError,EOFError,ParseError) as e:self.error(e)
        def do_POST(self):
            if not self.valid_host() or self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')):
                self.js({'error':'Nur lokaler Zugriff'},403);return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096:raise ValueError('Anfrage zu groß')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict) or data.get('csrf')!=csrf:self.js({'error':'Ungültige Sitzung'},403);return
                if self.path=='/start':
                    catalogue.validate(data['channel'],data['date'],data['record'],data['start'],data['end'])
                    j=manager.start(data['start'],data['end'],data['channel'],data['fps'],data['compat'])
                    self.js(j.status());return
                if self.path in ('/pause','/resume'):
                    j=manager.get(data['id'])
                    if self.path=='/pause':j.pause();self.js(j.status())
                    else:
                        can=j.resume();self.js(dict(j.status(),can_resume=can))
                    return
                if self.path=='/stop':
                    j=manager.get(data['id']);j.stop();self.js(j.status());return
                self.js({'error':'Unbekannte Route'},404)
            except (ValueError,TypeError,KeyError,RuntimeError,ArchiveError,OSError,EOFError,ParseError) as e:self.error(e)
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default='192.0.2.10');p.add_argument('--user',default='admin')
    p.add_argument('--channel',type=int,choices=range(1,9),default=2)
    p.add_argument('--channels',default='1,2,3,4',help='Verfügbare Kameranummern, kommagetrennt')
    p.add_argument('--date',help='Receiver-Datum YYYY-MM-DD')
    p.add_argument('--start',type=int);p.add_argument('--end',type=int)
    p.add_argument('--recordings',type=Path,help='Optionale 701-BIN-Metadaten für Offline-Aufnahmen')
    p.add_argument('--offline',type=Path,help='BIN statt Receiver; keinerlei Receiverzugriff')
    p.add_argument('--replay-speed',type=float,default=1.0,help='Offline Zeitfaktor (0 = so schnell wie möglich)')
    p.add_argument('--fps',type=float,default=None,help='Optional feste Quellbildrate, sonst automatisch')
    p.add_argument('--port',type=int,default=8081)
    a=p.parse_args()
    if not shutil.which('ffmpeg'):p.error('FFmpeg fehlt (Mac: brew install ffmpeg)')
    if not 0<=a.replay_speed<=100 or (a.fps is not None and not 1<=a.fps<=120) or not 1024<=a.port<=65535:p.error('Ungültige Wiedergabeparameter')
    if a.start is not None and not 0<a.start<2147483648:p.error('Ungültiger Start')
    if a.end is not None and (a.start is None or not a.start<=a.end<2147483648):p.error('Ungültiges Ende')
    if a.offline:
        if not a.offline.is_file():p.error('BIN fehlt')
        channels=[a.channel]
    else:
        try:channels=sorted(set(map(int,a.channels.split(','))))
        except ValueError:p.error('Ungültige Kameraliste')
        if a.channel not in channels or any(c not in range(1,9) for c in channels):p.error('Ungültige Kameraliste')
        a.password=getpass.getpass('DVR-Passwort: ')
    manager=Manager(a)
    try:
        catalogue=Catalogue(a,manager,channels)
        if a.start is None and a.offline:a.start=catalogue.spans[0][0]
        if a.date is None:a.date=dt.datetime.fromtimestamp(a.start,dt.timezone.utc).date().isoformat() if a.start else dt.date.today().isoformat()
        day_bounds(a.date)
        config=dict(channel=a.channel,channels=channels,date=a.date,start=a.start,end=a.end,fps=a.fps,offline=bool(a.offline),speed=a.replay_speed,pause_limit=30)
        server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(manager,config,catalogue))
    except BaseException:manager.close();raise
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    print(f'Browser: http://127.0.0.1:{a.port} | Ctrl+C beendet | '+('Offline-BIN' if a.offline else 'Receiver'),flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        server.server_close();manager.close()
        print('V4.1 beendet.',flush=True)
if __name__=='__main__':main()
