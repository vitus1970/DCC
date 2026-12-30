"""Bounded in-memory fMP4 playback, based on the verified V3 protocol."""
import collections
import os
from pathlib import Path
import select
import struct
import subprocess
import threading
import time
from types import SimpleNamespace
import secrets

from dcc_playback_probe import MediaParser, Window, live, frame_rate

MAX_BOX = 8*1024*1024
MAX_QUEUE = 8*1024*1024
MAX_SEGMENTS = 8
MAX_INIT = 1024*1024
IDLE_TIMEOUT = 25
PAUSE_LIMIT = 30
MAX_WALL = 1800
SPEEDS=(0.5,1,2,4)
def valid_speed(speed):
    if type(speed) not in (int,float) or speed not in SPEEDS:raise ValueError("Ungültige Wiedergabegeschwindigkeit")
    return float(speed)

class Cancelled(Exception): pass

def read_box(stream):
    header=stream.read(8)
    if not header: return None
    if len(header)!=8: raise ValueError('Unvollständiger MP4-Header')
    size,typ=struct.unpack('>I4s',header)
    if size==1:
        ext=stream.read(8)
        if len(ext)!=8: raise ValueError('MP4-Größe fehlt')
        header+=ext; size=struct.unpack('>Q',ext)[0]
    if not len(header)<=size<=MAX_BOX: raise ValueError('MP4-Box außerhalb Pufferlimit')
    data=stream.read(size-len(header))
    if len(data)!=size-len(header): raise ValueError('Unvollständige MP4-Box')
    return typ,header+data

def config_box(init,tag):
    pos=init.find(tag)
    while pos>=4:
        size=struct.unpack_from('>I',init,pos-4)[0]
        if 8<=size<=len(init)-pos+4: return init[pos+4:pos-4+size]
        pos=init.find(tag,pos+4)
    raise ValueError('Codec-Konfiguration fehlt')

def mime_type(init,codec):
    if codec=='h264':
        c=config_box(init,b'avcC')
        if len(c)<4 or c[0]!=1: raise ValueError('AVC-Konfiguration')
        name='avc1.'+c[1:4].hex().upper()
    else:
        c=config_box(init,b'hvcC')
        if len(c)<13 or c[0]!=1: raise ValueError('HEVC-Konfiguration')
        profile=c[1]&31; space=('', 'A','B','C')[c[1]>>6]
        flags=int.from_bytes(c[2:6],'big')
        compat=int(f'{flags:032b}'[::-1],2)
        tier='H' if c[1]&32 else 'L'
        constraints=''.join('.%02X'%v for v in c[6:12].rstrip(b'\0'))
        name=f'hvc1.{space}{profile}.{compat:X}.{tier}{c[12]}{constraints}'
    return f'video/mp4; codecs="{name}"'

class BoundedQueue:
    def __init__(self,cancel):
        self.cv=threading.Condition(); self.items=collections.deque()
        self.cancel=cancel; self.bytes=0; self.peak=0; self.next=0
        self.init=None; self.mime=None; self.ended=False; self.width=None; self.height=None
        self.first_fragment=None
    def put(self,data):
        if len(data)>MAX_QUEUE: raise ValueError('Fragment zu groß')
        with self.cv:
            while not self.cancel.is_set() and (len(self.items)>=MAX_SEGMENTS or self.bytes+len(data)>MAX_QUEUE):
                self.cv.wait(.2)
            if self.cancel.is_set(): raise Cancelled()
            if self.first_fragment is None: self.first_fragment=time.monotonic()
            self.items.append((self.next,data)); self.next+=1; self.bytes+=len(data)
            self.peak=max(self.peak,self.bytes); self.cv.notify_all()
    def set_init(self,init,codec):
        if len(init)>MAX_INIT: raise ValueError('Init-Segment zu groß')
        mime=mime_type(init,codec)
        # VisualSampleEntry: width/height 24/26 bytes after box payload.
        tag=b'avc1' if codec=='h264' else b'hvc1'; pos=0
        while True:
            pos=init.find(tag,pos+1)
            if pos<0:break
            if pos<4 or pos+32>len(init):continue
            size=struct.unpack_from('>I',init,pos-4)[0]
            if 86<=size<=len(init)-pos+4 and (b'avcC' if codec=='h264' else b'hvcC') in init[pos:pos-4+size]:
                self.width,self.height=struct.unpack_from('>HH',init,pos+28);break
        with self.cv: self.init=init; self.mime=mime; self.cv.notify_all()
    def get(self,seq,timeout=1):
        """One sequential consumer, acknowledge earlier fragments only on next request."""
        with self.cv:
            deadline=time.monotonic()+timeout
            while True:
                if self.cancel.is_set(): return None,True
                if self.items and seq<self.items[0][0]: raise ValueError('Fragment bereits bestätigt')
                if seq>self.next: raise ValueError('Ungültige Fragmentfolge')
                while self.items and self.items[0][0]<seq:
                    _,data=self.items.popleft(); self.bytes-=len(data); self.cv.notify_all()
                if self.items and self.items[0][0]==seq: return self.items[0][1],False
                if self.ended: return None,True
                left=deadline-time.monotonic()
                if left<=0: return None,False
                self.cv.wait(left)
    def finish(self):
        with self.cv: self.ended=True; self.cv.notify_all()
    def discard(self):
        with self.cv:
            self.items.clear();self.bytes=0;self.ended=True;self.cv.notify_all()

class Mux:
    def __init__(self,job,codec):
        self.job=job;self.codec=codec;self.error=None;self.control=None;self.proc=None
        output='h264' if job.compat or job.profile else codec
        self.output=output
        cmd=['ffmpeg','-nostdin','-v','error','-xerror','-fflags','+genpts',
             '-probesize','65536','-analyzeduration','0','-fpsprobesize','0','-f',codec,'-r',str(job.fps),'-i','pipe:0','-map','0:v:0','-an']
        if job.profile:
            from dcc_quality import video_args
            st=job.window.stats
            cmd+=video_args(job.profile,codec,st.width,st.height,job.fps)
        elif job.compat:
            cmd+=['-c:v','libx264','-threads','2','-preset','ultrafast','-tune','zerolatency',
                  '-vf','scale=min(960\\,iw):-2','-pix_fmt','yuv420p','-g',str(max(1,round(job.fps)))]
        else: cmd+=['-c:v','copy']
        cmd+=['-tag:v','avc1' if output=='h264' else 'hvc1','-movflags','+empty_moov+default_base_moof+frag_keyframe',
              '-frag_duration','1000000','-flush_packets','1','-f','mp4','pipe:1']
        self.proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        # Buffered reader is needed because FileIO.read(n) can yield short reads.
        import io
        self.stdout=io.BufferedReader(self.proc.stdout,65536)
        os.set_blocking(self.proc.stdin.fileno(),False)
        self.err_tail=bytearray()
        self.reader=threading.Thread(target=self.read_output,daemon=True); self.reader.start()
        self.err_reader=threading.Thread(target=self.read_errors,daemon=True);self.err_reader.start()
    def read_errors(self):
        while b:=self.proc.stderr.read(4096):
            self.err_tail.extend(b)
            if len(self.err_tail)>8192: del self.err_tail[:-8192]
    def read_output(self):
        init=bytearray(); pending=bytearray(); have_moof=False
        try:
            while not self.job.cancel.is_set():
                box=read_box(self.stdout)
                if box is None: break
                typ,data=box
                if self.job.queue.init is None:
                    init.extend(data)
                    if len(init)>MAX_INIT: raise ValueError('Init-Segment zu groß')
                    if typ==b'moov': self.job.queue.set_init(bytes(init),self.output)
                    continue
                if typ==b'mfra': continue
                if typ==b'moof':
                    if have_moof: raise ValueError('Fragment ohne mdat')
                    have_moof=True
                pending.extend(data)
                if len(pending)>MAX_QUEUE: raise ValueError('Fragment zu groß')
                if typ==b'mdat':
                    if not have_moof: raise ValueError('mdat ohne moof')
                    self.job.queue.put(bytes(pending));pending.clear();have_moof=False
            if have_moof and not self.job.cancel.is_set(): raise ValueError('Unvollständiges Fragment')
        except Cancelled: pass
        except Exception as e:
            self.error=str(e)
        finally: self.job.queue.finish()
    def check(self):
        if self.job.cancel.is_set(): raise Cancelled()
        if self.error: raise ValueError(self.error)
        if time.monotonic()-self.job.started>MAX_WALL: raise TimeoutError('Sicherheitszeitlimit')
        if self.proc.poll() is not None: raise ValueError('FFmpeg vorzeitig beendet')
    def pump_control(self):
        # Even if the browser is slow and the pipe blocks, answer receiver keepalives.
        c=self.control
        if c and select.select([c.sock],[],[],0)[0]:
            data=c.sock.recv(65536)
            if not data: raise EOFError('Steuerverbindung beendet')
            c.feed(data)
    def write(self,data):
        view=memoryview(data);fd=self.proc.stdin.fileno()
        while view:
            self.check()
            if select.select([],[fd],[],.1)[1]:
                try: n=os.write(fd,view);view=view[n:]
                except BlockingIOError: pass
            self.pump_control()
    def close(self,abort=False):
        try: self.proc.stdin.close()
        except OSError: pass
        if abort or self.job.cancel.is_set() or self.error:
            self.job.cancel.set()
            if self.proc.poll() is None: self.proc.terminate()
        deadline=time.monotonic()+MAX_WALL
        while self.proc.poll() is None:
            if self.job.cancel.is_set() or self.error or time.monotonic()>deadline:
                self.job.cancel.set();self.proc.terminate()
                try:self.proc.wait(2)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
                break
            time.sleep(.05)
        # FFmpeg may exit before its reader consumes the remaining pipe data.
        while self.reader.is_alive():
            if self.job.cancel.is_set() or time.monotonic()>deadline:
                self.job.cancel.set();self.job.queue.discard()
            self.reader.join(.1)
        self.err_reader.join(1)
        self.stdout.close();self.proc.stderr.close()
        if not abort and self.error: raise ValueError(self.error)
        if not abort and not self.job.cancel.is_set():
            if self.proc.returncode: raise ValueError('FFmpeg meldet Fehler: '+self.err_tail.decode(errors='replace')[-250:])

class Target:
    def __init__(self,job):
        self.job=job;self.mux=None;self.control=None
        self.pending=[];self.pending_bytes=0
    def start_mux(self):
        if self.mux:return
        if self.job.fps is None:
            self.job.fps=frame_rate(self.job.window.stats,None)
            if not 1<=self.job.fps<=120:raise ValueError('Unplausible Quellbildrate')
        self.mux=Mux(self.job,self.job.window.stats.codec);self.job.mux=self.mux
        self.mux.control=self.control
        for data in self.pending:self.mux.write(data)
        self.pending.clear();self.pending_bytes=0
    def write(self,data):
        if self.mux:self.mux.write(data);return
        self.pending.append(data);self.pending_bytes+=len(data)
        if self.job.fps is not None or len(self.job.window.stats.intervals)>=5 or self.pending_bytes>=2*1024*1024:
            self.start_mux()
    def flush(self):
        if self.pending:self.start_mux()

class StreamWindow(Window):
    def packet(self,p):
        s=self.stats
        if self.target.job.cancel.is_set(): raise Cancelled()
        if time.monotonic()-self.target.job.started>MAX_WALL: raise TimeoutError('Sicherheitszeitlimit')
        result=super().packet(p)
        if len(s.intervals)>256: del s.intervals[:-128]
        return result

class Job:
    def __init__(self,args,start,end,channel,fps,compat,profile=None,speed=1):
        self.id=secrets.token_urlsafe(24);self.args=args;self.start=start;self.end=end
        self.channel=channel;self.fps=fps;self.auto_fps=fps is None;self.compat=compat;self.profile=profile
        self.speed=valid_speed(speed);self.request_interval=1/self.speed;self.paused_since=None;self.pause_expired=False;self.pause_lock=threading.Lock()
        self.cancel=threading.Event();self.started=time.monotonic();self.seen=self.started
        self.queue=BoundedQueue(self.cancel);self.mux=None;self.state='connecting';self.error=''
        self.target=Target(self);self.window=StreamWindow(start,end,self.target)
        self.worker=threading.Thread(target=self.run,daemon=True)
    def set_speed(self,speed):
        self.speed=valid_speed(speed)
        return self.speed
    def pace(self):
        # A full queue is backpressure, not a reason to flood the receiver.
        with self.queue.cv:
            full=len(self.queue.items)>=MAX_SEGMENTS-2 or self.queue.bytes>=MAX_QUEUE*0.75
        self.request_interval=max(1/self.speed,1.0) if full or self.paused_since is not None else 1/self.speed
        return self.request_interval
    def replay(self):
        parser=MediaParser(); ref=None; wall=None
        with open(self.args.offline,'rb') as f:
            while chunk:=f.read(16384):
                self.window.stats.received+=len(chunk)
                for p in parser.feed(chunk):
                    if self.cancel.is_set(): raise Cancelled()
                    if p.kind in (0,1) and p.stamp>=self.start*1_000_000 and self.args.replay_speed>0:
                        if ref is None: ref=p.stamp;wall=time.monotonic()
                        # Skip the gap AFTER the selected end; receiver can jump to next recording.
                        if p.stamp<(self.end+1)*1_000_000:
                            delay=(p.stamp-ref)/1e6/self.args.replay_speed-(time.monotonic()-wall)
                            if delay>0 and self.cancel.wait(delay): raise Cancelled()
                    if self.window.packet(p):
                        self.window.stats.reason='Aufzeichnungsgrenze';return
        self.window.stats.rest=len(parser.buf)
        if parser.buf: raise ValueError('BIN mit Teilpaket')
        self.window.stats.reason='Dateiende ohne Folgevideo'
    def run(self):
        try:
            self.state='streaming'
            if self.args.offline: self.replay()
            else:
                a=SimpleNamespace(host=self.args.host,user=self.args.user,channel=self.channel,
                                  seconds=MAX_WALL,interval=1.0,requests=MAX_WALL*4,max_mib=2048,pacing=self.pace)
                live(a,self.start,self.end,self.window,password=self.args.password,cancel=self.cancel)
            if self.cancel.is_set(): raise Cancelled()
            s=self.window.stats
            if not s.selected: raise ValueError('Keine Videobilder im Zeitfenster')
            if not self.args.offline and s.stop_status!=0: raise ValueError('302 nicht bestätigt')
            if s.rest: raise ValueError('Unvollständiges Medienpaket')
            self.state='flushing'
            self.target.flush()
            if self.mux: self.mux.close()
            if self.cancel.is_set(): raise Cancelled()
            self.state='done'
        except Cancelled:
            self.state='cancelled'
            if self.pause_expired:self.window.stats.reason='Pause abgelaufen'
            elif not self.window.stats.reason:self.window.stats.reason='Abbruch'
        except Exception as e:
            self.state='cancelled' if self.cancel.is_set() and not (self.mux and self.mux.error) else 'error'
            if self.state=='error': self.error=f'{type(e).__name__}: {e}'
        finally:
            if self.state!='done':
                self.cancel.set();self.queue.discard()
                if self.mux:
                    try:self.mux.close(abort=True)
                    except (OSError,ValueError):pass
            self.target.pending.clear();self.target.pending_bytes=0
            self.queue.finish()
            print('DCC Wiedergabe:',self.status(touch=False),flush=True)
    def status(self,touch=True):
        if touch:self.seen=time.monotonic()
        s=self.window.stats; q=self.queue; paused=self.paused_since
        with q.cv:
            return dict(id=self.id,state=self.state,error=self.error,codec=s.codec,channel=self.channel,requested_start=self.start,requested_end=self.end,
                        auto_fps=self.auto_fps,output_width=q.width,output_height=q.height,
                        pause_expired=self.pause_expired,paused_remaining=max(0,round(PAUSE_LIMIT-(time.monotonic()-paused),1)) if paused is not None else None,
                        speed=self.speed,request_interval_s=self.request_interval,profile=self.profile,output='h264' if self.compat or self.profile else s.codec,width=s.width,height=s.height,fps=self.fps,
                        first=s.first,last=s.last,frames=s.selected,requests=s.requests,received=s.received,
                        stop=s.stop_status,reason=s.reason,queue_bytes=q.bytes,peak_bytes=q.peak,
                        fragments=q.next,init=q.init is not None,mime=q.mime,
                        first_fragment_s=round(q.first_fragment-self.started,3) if q.first_fragment else None,
                        worker=self.worker.is_alive(),ffmpeg=bool(self.mux and self.mux.proc.poll() is None),
                        offline=bool(self.args.offline))
    def pause(self):
        with self.pause_lock:
            if self.worker.is_alive() and not self.cancel.is_set() and self.paused_since is None:
                self.paused_since=time.monotonic()
    def resume(self):
        with self.pause_lock:
            # Race with expiry is serialized here.
            if self.paused_since is not None and time.monotonic()-self.paused_since>=PAUSE_LIMIT:
                self.pause_expired=True;self.paused_since=None
                if self.worker.is_alive():self.stop()
            self.paused_since=None
            return not self.cancel.is_set() and self.state not in ('error','cancelled')
    def expire_pause(self):
        with self.pause_lock:
            if self.paused_since is not None and time.monotonic()-self.paused_since>=PAUSE_LIMIT:
                self.pause_expired=True;self.paused_since=None
                if self.worker.is_alive():self.stop()
    def stop(self):
        self.cancel.set();self.queue.discard()

class Manager:
    def __init__(self,args,device=None):
        self.device=device
        self.args=args;self.lock=threading.RLock();self.job=None;self.closed=False;self.searching=False
        self.sweeper=threading.Thread(target=self.sweep,daemon=True);self.sweeper.start()
    def start(self,start,end,channel,fps,compat,profile=None,speed=1):
        valid_speed(speed)
        if type(start) is not int or type(end) is not int or not 0<start<=end<2147483648 or end-start>86400:
            raise ValueError('Ungültiger Protokollzeitbereich (max. 24 Stunden)')
        if type(channel) is not int or not 1<=channel<=8 or (fps is not None and (type(fps) not in (int,float) or not 1<=fps<=120)) or type(compat) is not bool:
            raise ValueError('Kanal, FPS oder Modus ungültig')
        if profile not in (None,"hd","sd","eco"):raise ValueError("Qualitätsprofil ungültig")
        with self.lock:
            if self.closed or self.searching or (self.job and self.job.worker.is_alive()): raise RuntimeError('Vorheriger Auftrag wird noch beendet')
            if self.job:self.job.stop()
            if self.device and not self.device.acquire(False): raise RuntimeError('Receiver beschäftigt – Export oder Suche läuft')
            try:
                self.job=Job(self.args,start,end,channel,fps,compat,profile,speed)
                if self.device:
                    j=self.job
                    def work():
                        try:j.run()
                        finally:self.device.release()
                    j.worker=threading.Thread(target=work,daemon=True)
                self.job.worker.start()
                return self.job
            except BaseException:
                if self.device:self.device.release()
                raise
    def get(self,token):
        with self.lock:
            if self.job is None or self.job.id!=token: raise KeyError('Auftrag nicht verfügbar')
            self.job.seen=time.monotonic();return self.job
    def sweep(self):
        while not self.closed:
            with self.lock:
                if self.job:
                    self.job.expire_pause()
                    if time.monotonic()-self.job.seen>IDLE_TIMEOUT:self.job.stop()
            time.sleep(.5)
    def close(self):
        with self.lock:
            self.closed=True;j=self.job
            if j:j.stop()
        if j:j.worker.join(60)
