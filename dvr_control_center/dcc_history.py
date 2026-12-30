"""Server-side bounded history, independent of browser sessions; RAM only."""
import csv, io, time, threading
from collections import deque
from datetime import datetime, timezone
FIELDS=('version','uptime','python_cpu','ffmpeg_cpu','python_ram','ffmpeg_ram','python_pss','ffmpeg_pss','container_ram','rx_kbps','tx_kbps','rx_bytes','tx_bytes','archive_rx_kbps','archive_tx_kbps','archive_rx_bytes','archive_tx_bytes','clients','monitor_clients','workers','active','mp4_streams','jpeg_streams','sd_streams','hd_streams','eco_streams','transcoded_streams','live_errors','playback_jobs','playback_cached','playback_streams','playback_exports','playback_queue_bytes','playback_cpu','playback_ram','playback_profile','playback_source_codec','playback_output_codec','live_buffer_bytes','live_fragments','history_points')
MAX_POINTS=60480
class History:
    def __init__(self, measure, closed=lambda:False):
        self.measure=measure;self.closed=closed;self.lock=threading.RLock();self.rows=deque(maxlen=MAX_POINTS);self.interval=5;self.hours=24;self.latest=None;self.event=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def sample(self):
        m=self.measure(); now=time.time()
        with self.lock:
            self.trim(now);m=dict(m,history_points=min(MAX_POINTS,len(self.rows)+1));self.latest=m;self.rows.append((now,*(m.get(k) for k in FIELDS)));self.trim(now)
    def trim(self,now):
        while self.rows and self.rows[0][0]<now-self.hours*3600:self.rows.popleft()
    def run(self):
        while not self.closed():
            t=time.monotonic()
            try:self.sample()
            except Exception as e:print('Systemmonitor:',type(e).__name__,flush=True)
            self.event.wait(max(.1,self.interval-(time.monotonic()-t)));self.event.clear()
    def configure(self, interval, hours):
        if type(interval) is not int or interval not in (2,5,10,30) or type(hours) is not int or hours not in (1,6,24,168):raise ValueError('Ungültiges Messintervall / Aufbewahrung')
        with self.lock:self.interval=interval;self.hours=hours;self.trim(time.time())
        self.event.set()
    def reset(self):
        with self.lock:self.rows.clear()
        self.event.set()
    def select(self,hours):
        if hours not in (1,6,24,168):raise ValueError('Ungültiger Zeitraum')
        with self.lock:
            now=time.time();self.trim(now);return [r for r in self.rows if r[0]>=now-hours*3600]
    def data(self,hours):
        rows=self.select(hours);n=len(rows);step=max(1,(n+1199)//1200)
        display=rows[::step]
        if rows and display[-1]!=rows[-1]:display.append(rows[-1])
        cpu=[r[1+FIELDS.index('python_cpu')]+r[1+FIELDS.index('ffmpeg_cpu')] for r in rows if r[1+FIELDS.index('python_cpu')] is not None and r[1+FIELDS.index('ffmpeg_cpu')] is not None]
        return dict(rows=[dict(time=r[0]*1000,**dict(zip(FIELDS,r[1:]))) for r in display],count=n,cpu_avg=sum(cpu)/len(cpu) if cpu else None,cpu_max=max(cpu) if cpu else None,interval=self.interval,retention=self.hours,effective_hours=min(self.hours,MAX_POINTS*self.interval/3600),first=rows[0][0] if rows else None,last=rows[-1][0] if rows else None)
    def csv(self,hours):
        out=io.StringIO();w=csv.writer(out,delimiter=';',lineterminator='\n');w.writerow(('timestamp',*FIELDS))
        for r in self.select(hours):w.writerow((datetime.fromtimestamp(r[0],timezone.utc).isoformat(),*r[1:]))
        return out.getvalue().encode('utf-8')
