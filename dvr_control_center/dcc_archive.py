"""Read-only recording catalogue and bounded playback jobs for DCC."""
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
from dcc_playback_probe import Control, Window, live, frame_rate

from dcc_stream import Manager, IDLE_TIMEOUT

MAX_CLIP = 120
LIMIT_BYTES = 128*1024*1024
ACTIVE = ('capture','mux','compat')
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

def safe_range(header,size):
    if not header: return 0,size-1,200
    m=re.fullmatch(r'bytes=(\d*)-(\d*)',header)
    if not m or not size or not (m[1] or m[2]): raise ValueError()
    if not m[1]:
        count=int(m[2])
        if count<=0: raise ValueError()
        return max(0,size-count),size-1,206
    start=int(m[1]); end=min(size-1,int(m[2])) if m[2] else size-1
    if start>=size or end<start: raise ValueError()
    return start,end,206

class Job:
    def __init__(self,token,ch,start,end,root):
        self.id=token; self.ch=ch; self.start=start; self.end=end
        self.root=root; self.touched=time.monotonic(); self.state='capture'
        self.cancel=threading.Event(); self.stats=None; self.error=''; self.meta=None
        self.compat=False; self.compat_failed=False; self.proc=None
        self.worker=None
    def report(self):
        s=self.stats
        return dict(id=self.id,state=self.state,error=self.error,frames=s.selected if s else 0,
            received=s.received if s else 0,first=s.first if s else None,last=s.last if s else None,
            stop=s.stop_status if s else None,reason=s.reason if s else '',codec=s.codec if s else '',
            resolution=f'{s.width}×{s.height}' if s and s.width else '',meta=self.meta,
            compat=self.compat,compat_failed=self.compat_failed,start=self.start,end=self.end)

class Archive:
    """One capture/conversion globally, at most three temporary clips."""
    def __init__(self,args,names):
        self.args=args; self.names=names; self.receiver=Receiver(args)
        self.lock=threading.RLock(); self.device=threading.Lock()
        self.jobs={}; self.cache={}; self.months={}; self.closed=False; self.retired_rx=0; self.http_bytes=0
        playback_args=SimpleNamespace(host=args.host,user=getattr(args,'user',''),password=getattr(args,'password',''),offline=None,replay_speed=1)
        self.streams=Manager(playback_args,self.device)
        self.temp=tempfile.TemporaryDirectory(prefix='dcc_archive_')
        self.root=Path(self.temp.name)
        self.sweeper=threading.Thread(target=self.sweep,daemon=True); self.sweeper.start()
    def channel(self,value):
        if type(value) is not int or value not in self.names: raise ArchiveError('Unbekannte Kamera')
        return value
    def month(self,date,refresh=False):
        day_bounds(date); y,m=map(int,date[:7].split('-'))
        key=(y,m)
        with self.lock:
            hit=self.months.get(key)
            if not refresh and hit and time.monotonic()-hit[0]<60: return hit[1]
        if not self.device.acquire(False): raise ArchiveError('Receiver beschäftigt, bitte erneut versuchen',409)
        try: days=self.receiver.month(y,m)
        finally: self.device.release()
        result=dict(days=days,scope='all',month=date[:7])
        with self.lock:
            if len(self.months)>=24: self.months.clear()
            self.months[key]=(time.monotonic(),result)
        return result
    def day(self,ch,date,refresh=False):
        ch=self.channel(ch); start,end=day_bounds(date); key=(ch,date)
        with self.lock:
            hit=self.cache.get(key)
            if not refresh and hit and time.monotonic()-hit[0]<60: return hit[1]
        if not self.device.acquire(False): raise ArchiveError('Receiver beschäftigt, bitte erneut versuchen',409)
        try: rows,complete=self.receiver.catalogue(ch,start,end)
        finally: self.device.release()
        result=dict(channel=ch,date=date,start=start,end=end,complete=complete,
                    rows=[dict(id=secrets.token_urlsafe(16),start=max(r.start_time,start),
                               end=min(r.stop_time,end-1),type=r.type,size=r.size) for r in rows])
        with self.lock:
            if len(self.cache)>=16: self.cache.pop(next(iter(self.cache)))
            self.cache[key]=(time.monotonic(),result)
        return result
    def stream_start(self,data):
        ch=self.channel(data['channel']); date=data['date']; day_bounds(date)
        start,end=data['start'],data['end']
        if type(start) is not int or type(end) is not int or not 1<=end-start+1<=86400: raise ArchiveError('Ungültiger Wiedergabebereich')
        with self.lock:
            if self.closed or not hasattr(self.args,'password'):raise ArchiveError('Receiver nicht verfügbar',503)
            if any(j.state in ACTIVE for j in self.jobs.values()):raise ArchiveError('Ein Export läuft bereits',409)
            hit=self.cache.get((ch,date))
            if not hit or not any(r['id']==data['record'] and r['start']<=start<=end<=r['end'] for r in hit[1]['rows']):
                raise ArchiveError('Aufzeichnung erneut laden; Zeitfenster muss innerhalb eines Eintrags liegen',409)
            with self.streams.lock:
                old=self.streams.job
                if old and not old.cancel.is_set() and time.monotonic()-old.seen<IDLE_TIMEOUT:
                    raise ArchiveError('Eine Wiedergabesitzung ist bereits geöffnet. Bitte zuerst stoppen.',409)
                try:
                    j=self.streams.start(start,end,ch+1,data.get('fps'),False,data.get('profile','hd'),data.get('speed',1))
                    if old:self.retired_rx+=old.window.stats.received
                except RuntimeError as e:raise ArchiveError(str(e),409)
                return j.status()
    def stream_get(self,token):
        try:return self.streams.get(token)
        except KeyError:raise ArchiveError('Wiedergabesitzung nicht mehr verfügbar',404)
    def get(self,token):
        if not isinstance(token,str) or token not in self.jobs: raise ArchiveError('Clip nicht mehr verfügbar',404)
        return self.jobs[token]
    def remove(self,j):
        self.retired_rx+=j.stats.received if j.stats else 0
        self.jobs.pop(j.id,None)
        for f in j.root.iterdir():
            f.unlink(missing_ok=True)
        j.root.rmdir()
    def start(self,data):
        ch=self.channel(data['channel']); date=data['date']; day_bounds(date)
        start,end=data['start'],data['end']
        if type(start) is not int or type(end) is not int or not 1<=end-start+1<=MAX_CLIP: raise ArchiveError('Clipdauer: 1–120 Sekunden')
        with self.lock:
            if self.closed or any(j.state in ACTIVE for j in self.jobs.values()): raise ArchiveError('Eine Wiedergabe wird bereits vorbereitet',409)
            hit=self.cache.get((ch,date))
            if not hit or not any(r['id']==data['record'] and r['start']<=start<=end<=r['end'] for r in hit[1]['rows']):
                raise ArchiveError('Aufzeichnung erneut laden; Zeitfenster muss innerhalb eines Eintrags liegen',409)
            while len(self.jobs)>=3:
                self.remove(min(self.jobs.values(),key=lambda j:j.touched))
            token=secrets.token_urlsafe(24); root=self.root/token; root.mkdir(mode=0o700)
            j=Job(token,ch,start,end,root)
            if not self.device.acquire(False):
                root.rmdir(); raise ArchiveError('Receiver beschäftigt',409)
            self.jobs[token]=j
            j.worker=threading.Thread(target=self.capture,args=(j,),daemon=True); j.worker.start()
            return j.report()
    def run_process(self,j,cmd,timeout,output=None):
        with tempfile.TemporaryFile() as logs:
            p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=logs,stderr=logs)
            with self.lock: j.proc=p
            deadline=time.monotonic()+timeout
            try:
                while p.poll() is None:
                    if j.cancel.wait(.15): raise ArchiveError('Abgebrochen')
                    if time.monotonic()>deadline or (output and output.exists() and output.stat().st_size>LIMIT_BYTES): raise ArchiveError('Konvertierungslimit erreicht')
                if p.returncode: raise ArchiveError('FFmpeg/FFprobe meldet einen Fehler')
                if output and output.stat().st_size>LIMIT_BYTES: raise ArchiveError('Dateilimit erreicht')
                logs.seek(0)
                return logs.read(65536)
            finally:
                if p.poll() is None:
                    p.terminate()
                    try: p.wait(2)
                    except subprocess.TimeoutExpired: p.kill(); p.wait()
                with self.lock: j.proc=None
    def capture(self,j):
        raw=j.root/'video.raw'; target=j.root/'original.mp4'
        try:
            try:
                a=SimpleNamespace(host=self.args.host,user=self.args.user,channel=j.ch+1,
                    seconds=180,interval=1.0,requests=180,max_mib=128)
                with raw.open('wb') as f:
                    window=Window(j.start,j.end,f); j.stats=window.stats
                    live(a,j.start,j.end,window,password=self.args.password,cancel=j.cancel)
            finally: self.device.release()
            if j.cancel.is_set(): raise ArchiveError('Abgebrochen')
            s=j.stats
            if not s.selected: raise ArchiveError('Keine vollständigen Videobilder im Zeitfenster')
            if s.stop_status!=0: raise ArchiveError('Receiver-Stopp nicht bestätigt; Clip verworfen')
            if s.rest: raise ArchiveError('Unvollständiges Medienpaket; Clip verworfen')
            # EOF/limit without following picture: allow a verified partial clip with explicit warning.
            with self.lock: j.state='mux'
            fps=frame_rate(s,None)
            cmd=['ffmpeg','-nostdin','-v','error','-xerror','-f',s.codec,'-r',str(fps),'-i',str(raw),
                '-map','0:v:0','-an','-c:v','copy','-tag:v','hvc1' if s.codec=='hevc' else 'avc1',
                '-movflags','+faststart',str(target)]
            self.run_process(j,cmd,60,target)
            meta=json.loads(self.run_process(j,['ffprobe','-v','error','-count_packets','-select_streams','v:0',
                '-show_entries','stream=codec_name,width,height,nb_read_packets,duration','-of','json',str(target)],30))['streams'][0]
            if (meta['codec_name'],meta['width'],meta['height'],int(meta['nb_read_packets']))!=(s.codec,s.width,s.height,s.selected): raise ArchiveError('MP4-Format oder Paketanzahl stimmt nicht')
            with self.lock:
                j.meta=meta; j.state='ready'; j.touched=time.monotonic()
        except Exception as e:
            with self.lock:
                j.error=str(e) if isinstance(e,ArchiveError) else 'Receiver-/Exportfehler: '+type(e).__name__
                j.state='cancelled' if j.cancel.is_set() else 'error'
            target.unlink(missing_ok=True)
        finally: raw.unlink(missing_ok=True)
    def status(self,token):
        with self.lock:
            j=self.get(token); j.touched=time.monotonic()
            return j.report()
    def cancel_job(self,token):
        with self.lock:
            j=self.get(token); j.cancel.set()
            if j.state not in ACTIVE:
                self.remove(j)
            return {}
    def compatibility(self,token):
        with self.lock:
            j=self.get(token)
            if j.state!='ready' or j.compat or j.compat_failed or any(k.state in ACTIVE for k in self.jobs.values()) or (self.streams.job and self.streams.job.worker.is_alive()):
                raise ArchiveError('Kompatibilitätsmodus momentan nicht verfügbar',409)
            if j.stats.codec=='h264': raise ArchiveError('Original ist bereits H.264')
            j.state='compat'; j.touched=time.monotonic()
            j.worker=threading.Thread(target=self.convert,args=(j,),daemon=True); j.worker.start()
            return j.report()
    def convert(self,j):
        target=j.root/'compat.mp4'
        try:
            self.run_process(j,['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-i',str(j.root/'original.mp4'),
                '-an','-vf','scale=min(960\\,iw):-2','-c:v','libx264','-threads','2','-preset','ultrafast','-crf','25',
                '-pix_fmt','yuv420p','-movflags','+faststart',str(target)],180,target)
            with self.lock: j.compat=True; j.state='ready'
        except Exception:
            target.unlink(missing_ok=True)
            with self.lock:
                j.compat_failed=True; j.error='H.264-Kompatibilitätsmodus fehlgeschlagen'; j.state='cancelled' if j.cancel.is_set() else 'ready'
    def open_media(self,token,variant):
        with self.lock:
            j=self.get(token)
            if j.state not in ('ready','compat') or variant not in ('original','compat') or (variant=='compat' and not j.compat): raise ArchiveError('Clip noch nicht verfügbar',404)
            j.touched=time.monotonic()
            return (j.root/(variant+'.mp4')).open('rb')
    def sweep(self):
        while not self.closed:
            with self.lock:
                now=time.monotonic()
                for j in list(self.jobs.values()):
                    if j.state in ACTIVE:
                        if now-j.touched>35: j.cancel.set()
                    elif (j.cancel.is_set() or now-j.touched>300) and (not j.worker or not j.worker.is_alive()): self.remove(j)
            time.sleep(1)
    def record_tx(self,n):
        with self.lock:self.http_bytes+=n
    def metrics(self):
        with self.lock:
            exports=sum(j.state in ACTIVE for j in self.jobs.values())
            pids=[j.proc.pid for j in self.jobs.values() if j.proc and j.proc.poll() is None]
            j=self.streams.job
            s=j.status(touch=False) if j else None
            active=bool(s and s['worker'])
            if active and s['ffmpeg'] and j.mux:pids.append(j.mux.proc.pid)
            return dict(archive_rx_bytes=self.retired_rx+sum(j.stats.received for j in self.jobs.values() if j.stats)+(s['received'] if s else 0),archive_tx_bytes=self.http_bytes,playback_profile=s['profile'] if active else None,playback_source_codec=s['codec'] if active else None,playback_output_codec=s['output'] if active else None,playback_jobs=exports+int(active),playback_exports=exports,playback_streams=int(active),
                        playback_cached=sum(j.state=='ready' for j in self.jobs.values()),playback_pids=pids,
                        playback_queue_bytes=s['queue_bytes'] if s else 0,
                        playback_detail=dict(camera=self.names.get(s['channel']-1,'Kamera '+str(s['channel'])),
                            state=s['state'],codec=s['output'],profile=s['profile'],paused=s['paused_remaining'] is not None,received=s['received']) if active else None)
    def close(self):
        with self.lock:
            self.closed=True
            jobs=list(self.jobs.values())
            for j in jobs: j.cancel.set()
        self.streams.close()
        for j in jobs:
            if j.worker: j.worker.join(60)
        self.temp.cleanup()
