"""Read-only recording catalogue, reused from DCC 1.1.0."""
import calendar
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import struct
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from dcc_file_query_probe_v7 import H, MAGIC, payload, send, read, reply
from dcc_recordings import parse_result
from dcc_playback_probe import Control, MediaParser

class ArchiveError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status=status

def day_bounds(date):
    if not isinstance(date,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):
        raise ArchiveError('Ungültiges Datum')
    try:
        d=dt.date.fromisoformat(date)
        if not 2000<=d.year<=2037: raise ValueError()
    except ValueError: raise ArchiveError('Datum außerhalb des Bereichs 2000–2037')
    start=calendar.timegm(d.timetuple())
    return start,start+86400

def month_days(body, year, month):
    node=ET.fromstring(body.rstrip(b'\0')).find('Header/get_record_month_reply')
    bits=int(node.attrib['record_info'])
    if not 0<=bits<=0xffffffff: raise ValueError('Monatsmaske')
    return [day for day in range(1,calendar.monthrange(year,month)[1]+1) if bits & (1<<(day-1))]

def catalogue_rows(rows,start,end):
    seen={}
    for r in rows:
        if r.start_time<end and r.stop_time>=start:
            key=(r.file_name,r.start_time,r.stop_time)
            seen[key]=r
    return sorted(seen.values(),key=lambda r:(r.start_time,r.stop_time,r.file_name))

class Receiver:
    def __init__(self,args):
        self.args=args
    @contextlib.contextmanager
    def connect(self, media=False):
        a=self.args
        if not hasattr(a,'password'): raise ArchiveError('Wiedergabe im Replay-Modus nicht verfügbar',503)
        with contextlib.ExitStack() as stack:
            s=stack.enter_context(socket.create_connection((a.host,6001),8))
            send(s,0,100,0,0,payload('login_request',username=a.user,password=a.password))
            status,b=reply(s,0,100,0)
            if status: raise ArchiveError('Receiver-Anmeldung fehlgeschlagen',502)
            n=ET.fromstring(b.rstrip(b'\0')).find('Header/login_reply')
            sid=int(n.attrib['login_id'])
            if not media: 
                yield s,sid
                return
            port=int(n.get('data_port','6002'))
            m=stack.enter_context(socket.create_connection((a.host,port),8))
            deadline=time.monotonic()+8
            h=H.unpack(read(m,H.size,deadline))
            if h[0]!=MAGIC or h[2]!=800 or h[6] or h[7]!=4: raise ValueError('Medienheader')
            msid=struct.unpack('<I',read(m,4,deadline))[0]
            s.settimeout(3); m.settimeout(3)
            yield s,sid,m,msid
    def month(self,year,month):
        with self.connect() as (s,sid):
            send(s,1,1105,sid,0,payload('get_record_month_request',year=year,month=month))
            status,b=reply(s,1,1105,sid)
            if status: raise ArchiveError('Monatsabfrage abgelehnt',502)
            return month_days(b,year,month)
    def catalogue(self,ch,start,end):
        rows=[]; seen=set(); complete=False
        with self.connect(True) as (s,sid,m,msid):
            ctl=Control(s,sid)
            mb=bytearray()
            try:
                send(s,1,700,sid,1<<ch,payload('start_find_file_request',file_type=-1,socket=msid&65535,start_time=start,stop_time=end))
                status,_=reply(s,1,700,sid)
                if status: raise ArchiveError('Dateisuche abgelehnt',502)
                time.sleep(1)
                overall=time.monotonic()+65
                for _ in range(64):
                    send(m,0,701,sid,0,struct.pack('<II',50,14400))
                    deadline=min(overall,time.monotonic()+12)
                    result=None
                    while result is None:
                        if time.monotonic()>=deadline: raise TimeoutError('Dateisuche')
                        ready,_,_=select.select([s,m],[],[],max(0,deadline-time.monotonic()))
                        for conn in ready:
                            chunk=conn.recv(65536)
                            if not chunk: raise EOFError('Dateisuche')
                            if conn is s: ctl.feed(chunk); continue
                            mb.extend(chunk)
                            if len(mb)>=H.size:
                                h=H.unpack_from(mb)
                                if h[0]!=MAGIC or h[2:4]!=(701,1) or h[7]>2_000_000: raise ValueError('701-Header')
                                if len(mb)>=H.size+h[7]:
                                    result=(h,bytes(mb[H.size:H.size+h[7]]))
                                    del mb[:H.size+h[7]]
                    h,b=result
                    if h[6]==0xffffffff and not b:
                        complete=True
                        break
                    if h[6]: raise ArchiveError('Dateiliste abgelehnt',502)
                    if not b:
                        complete=True
                        break
                    new=parse_result(b)
                    if not new:
                        complete=True
                        break
                    keys={(r.file_name,r.start_time,r.stop_time) for r in new}
                    if keys<=seen: break
                    seen.update(keys); rows.extend(new)
                    # Receiver may ignore the search end, verified in V7.
                    if all(r.start_time>=end for r in new): 
                        complete=True
                        break
            finally:
                # Use buffered control parser: preserve any partial keepalive.
                try:
                    send(s,3,702,sid,0)
                    deadline=time.monotonic()+5
                    confirmed=False
                    while time.monotonic()<deadline and not confirmed:
                        ready,_,_=select.select([s],[],[],max(0,deadline-time.monotonic()))
                        if not ready: break
                        chunk=s.recv(65536)
                        if not chunk: break
                        for h in ctl.feed(chunk):
                            if (h[1],h[2],h[3])==(3,702,1):
                                confirmed=h[6]==0
                                if not confirmed: raise ValueError('702 abgelehnt')
                                break
                    if not confirmed: print('DCC Archiv: 702 nicht bestätigt',flush=True)
                except (OSError,ValueError,EOFError):
                    print('DCC Archiv: 702 nicht bestätigt',flush=True)
        return catalogue_rows(rows,start,end),complete


def offline_spans(path):
    """Only ranges actually present in a single-camera BIN; gaps >3 s split."""
    parser=MediaParser(); spans=[]; first=last=None; frames=0
    with open(path,'rb') as f:
        while chunk:=f.read(65536):
            for p in parser.feed(chunk):
                if p.kind not in (0,1): continue
                if last is not None and p.stamp<last: raise ArchiveError('BIN mit rückwärts laufenden Videozeiten')
                if first is None or p.stamp-last>3_000_000:
                    if first is not None: spans.append((first//1_000_000,last//1_000_000))
                    first=p.stamp
                last=p.stamp;frames+=1
    if parser.buf: raise ArchiveError('BIN mit unvollständigem Paket')
    if first is not None:spans.append((first//1_000_000,last//1_000_000))
    if not frames:raise ArchiveError('Keine Videobilder in BIN')
    return spans

class Catalogue:
    def __init__(self,args,manager,channels):
        self.args=args;self.manager=manager;self.channels=channels;self.receiver=Receiver(args)
        self.cache={};self.month_cache={};self.lock=threading.RLock()
        self.spans=None
        if args.offline:
            self.spans=offline_spans(args.offline)
            if args.recordings:
                from dcc_recordings import parse_packet
                rows=parse_packet(args.recordings.read_bytes())
                # Use actual capture coverage AND metadata limits, not invented recordings.
                self.spans=sorted(set((max(a,r.start_time),min(b,r.stop_time))
                    for a,b in self.spans for r in rows if a<=r.stop_time and b>=r.start_time))
            if not self.spans:raise ArchiveError('BIN und Aufzeichnungsliste haben keine gemeinsame Zeit')
    @contextlib.contextmanager
    def search(self):
        with self.manager.lock:
            if self.manager.closed or self.manager.searching or (self.manager.job and self.manager.job.worker.is_alive()):
                raise ArchiveError('Receiver beschäftigt. Wiedergabe zuerst stoppen.',409)
            self.manager.searching=True
        try:yield
        finally:
            with self.manager.lock:self.manager.searching=False
    def month(self,date,refresh=False):
        day_bounds(date); y,m=map(int,date[:7].split('-'));key=(y,m)
        with self.lock:
            hit=self.month_cache.get(key)
            if not refresh and hit and time.monotonic()-hit[0]<60:return hit[1]
        if self.spans is not None:
            days=[]
            for d in range(1,calendar.monthrange(y,m)[1]+1):
                start,end=day_bounds(f'{y:04d}-{m:02d}-{d:02d}')
                if any(a<end and b>=start for a,b in self.spans):days.append(d)
        else:
            with self.search():days=self.receiver.month(y,m)
        result=dict(month=date[:7],days=days,scope='bin' if self.spans is not None else 'all')
        with self.lock:
            if len(self.month_cache)>=24:self.month_cache.clear()
            self.month_cache[key]=(time.monotonic(),result)
        return result
    def day(self,channel,date,refresh=False):
        if type(channel) is not int or channel not in self.channels:raise ArchiveError('Kamera nicht verfügbar')
        start,end=day_bounds(date); key=(channel,date)
        with self.lock:
            hit=self.cache.get(key)
            if not refresh and hit and time.monotonic()-hit[0]<60:return hit[1]
        if self.spans is not None:
            rows=[dict(start=max(a,start),end=min(b,end-1),type=None) for a,b in self.spans if a<end and b>=start]
            complete=True
        else:
            with self.search(): rs,complete=self.receiver.catalogue(channel-1,start,end)
            rows=[dict(start=max(r.start_time,start),end=min(r.stop_time,end-1),type=r.type) for r in rs]
        for r in rows:r['id']=secrets.token_urlsafe(16)
        result=dict(channel=channel,date=date,start=start,end=end,complete=complete,rows=rows)
        with self.lock:
            if len(self.cache)>=16:self.cache.pop(next(iter(self.cache)))
            self.cache[key]=(time.monotonic(),result)
        return result
    def validate(self,channel,date,record,start,end):
        with self.lock:
            hit=self.cache.get((channel,date))
            if not hit or not any(r['id']==record and r['start']<=start<=end<=r['end'] for r in hit[1]['rows']):
                raise ArchiveError('Keine Aufzeichnung in diesem Zeitfenster. Bitte Liste neu laden.',409)
