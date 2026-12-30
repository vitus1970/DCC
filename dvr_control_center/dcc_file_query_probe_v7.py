#!/usr/bin/env python3
"""DCC 1.1 file query probe v6: login, 700/701/702; no video or settings changes."""
import select, contextlib, argparse, datetime as dt, getpass, socket, struct, time, sys
import xml.etree.ElementTree as ET
from dcc_recordings import parse_result
H=struct.Struct('<8I'); MAGIC=0x55AA5A5A

def payload(tag, **attrs):
    root=ET.Element('Message',Version='1')
    ET.SubElement(ET.SubElement(root,'Header'),tag,{k:str(v) for k,v in attrs.items()})
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root,encoding='utf-8')+b'\0'

def send(s,seq,cmd,sid,mask,body=b'',typ=0):
    s.sendall(H.pack(MAGIC,seq,cmd,typ,sid,mask,0,len(body))+body)

def read(s,n,deadline):
    out=bytearray()
    while len(out)<n:
        left=deadline-time.monotonic()
        if left<=0: raise TimeoutError('Antwortfrist abgelaufen')
        s.settimeout(left); part=s.recv(n-len(out))
        if not part: raise EOFError('DVR hat Verbindung geschlossen')
        out.extend(part)
    return bytes(out)

def reply(s,seq,cmd,sid):
    deadline=time.monotonic()+12
    while True:
        h=H.unpack(read(s,32,deadline))
        if h[0]!=MAGIC or h[7]>2_000_000: raise ValueError('Ungueltiger Header')
        b=read(s,h[7],deadline)
        print(f'RX cmd={h[2]} seq={h[1]} typ={h[3]} status={h[6]} bytes={h[7]}')
        if h[2]==801 and h[3]==0: send(s,h[1],801,sid,0,typ=1)
        elif (h[1],h[2],h[3])==(seq,cmd,1): return h[6],b

def show(body):
    if not body: return
    try:
        root=ET.fromstring(body.rstrip(b'\0'))
    except ET.ParseError:
        print('Binaerantwort:',len(body),'Bytes; erste 64 Bytes:',body[:64].hex(' '))
        return
    for n in root.iter():
        print('XML',n.tag,{k:v for k,v in n.attrib.items() if k.lower() not in ('login_id','password','username','socket')})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default='192.0.2.10'); p.add_argument('--user',default='admin')
    p.add_argument('--date',type=dt.date.fromisoformat,default=dt.date(2026,12,22))
    p.add_argument('--channel',type=int,choices=range(1,9),default=2)
    p.add_argument('--start',type=dt.time.fromisoformat,default=dt.time(0,0))
    p.add_argument('--end',type=dt.time.fromisoformat,default=dt.time(2,0))
    p.add_argument('--time-mode',choices=['utc','local'],default='utc')
    p.add_argument('--file-type',type=int,choices=[-1,0,1,2,3,4,6,16,255],default=-1)
    p.add_argument('--result-format',choices=['binary','xml'],default='binary')
    p.add_argument('--result-session',choices=['zero','media','login','low16'],default='login')
    p.add_argument('--entry-count',type=int,choices=[16,50],default=50)
    p.add_argument('--pages',type=int,default=5)
    p.add_argument('--full-day',action='store_true')
    p.add_argument('--delay',type=float,default=1.0)
    a=p.parse_args()
    if not 0<=a.delay<=5: p.error('delay muss 0 bis 5 sein')
    def stamp(t):
        d=dt.datetime.combine(a.date,t)
        return int((d.replace(tzinfo=dt.timezone.utc) if a.time_mode=='utc' else d).timestamp())
    start,end=stamp(a.start),stamp(a.end)
    if a.full_day: start=stamp(dt.time(0)); end=start+86400
    if not 1<=a.pages<=100: p.error("pages: 1 bis 100")
    if not 0<=start<end<=2147483647: p.error('Ungueltiger Zeitraum')
    password=getpass.getpass('DVR-Passwort: ')
    with contextlib.ExitStack() as stack:
        s=stack.enter_context(socket.create_connection((a.host,6001),timeout=8))
        send(s,0,100,0,0,payload('login_request',username=a.user,password=password))
        status,b=reply(s,0,100,0)
        if status: raise ValueError(f'Login fehlgeschlagen: {status}')
        node=ET.fromstring(b.rstrip(b'\0')).find('Header/login_reply')
        sid=int(node.attrib['login_id'])
        port=int(node.get('data_port','6002'))
        media=stack.enter_context(socket.create_connection((a.host,port),timeout=8))
        deadline=time.monotonic()+8
        h=H.unpack(read(media,32,deadline))
        if h[0]!=MAGIC or h[2]!=800 or h[6]!=0 or h[7]!=4: raise ValueError('Unerwarteter Medienheader')
        msid=struct.unpack('<I',read(media,4,deadline))[0]
        socket_id=msid & 0xffff
        print(f'Medienverbindung Port {port}: Befehl 800 OK (Kennung verborgen)')
        print('Login OK (Sitzungskennung verborgen)')
        mask=1<<(a.channel-1)
        print(f'TX 700 mask={mask} start={start} stop={end} file_type={a.file_type} socket=media_low16')
        try:
            send(s,1,700,sid,mask,payload('start_find_file_request',file_type=a.file_type,socket=socket_id,start_time=start,stop_time=end))
            status,b=reply(s,1,700,sid); show(b)
            if status: print('Dateisuche abgelehnt:',status); return
            buf_len=a.entry_count*288
            print(f'TX 701 ueber Medienport: seq=0 mask=0 format={a.result_format} buf_len={buf_len} entry_cnt={a.entry_count}')
            body=struct.pack('<II',a.entry_count,buf_len) # original binary path: count then buffer length
            if a.result_format=='xml': body=payload('find_result_request',buf_len=buf_len,entry_cnt=a.entry_count)
            time.sleep(a.delay)
            result_sid={'zero':0,'media':msid,'login':sid,'low16':socket_id}[a.result_session]
            print('701 Sitzungsmodus:',a.result_session,'Wartezeit:',a.delay)
            request=body
            seen=set()
            for page in range(1,a.pages+1):
                send(media,0,701,result_sid,0,request)
                deadline=time.monotonic()+25
                buffers={s:bytearray(),media:bytearray()}
                result=None
                while result is None:
                    left=deadline-time.monotonic()
                    if left<=0: raise TimeoutError('701 timeout')
                    ready,_,_=select.select([s,media],[],[],left)
                    for conn in ready:
                        conn.settimeout(2); chunk=conn.recv(65536)
                        if not chunk: raise EOFError('Verbindung geschlossen')
                        buf=buffers[conn]; buf.extend(chunk)
                        while len(buf)>=32:
                            h=H.unpack_from(buf)
                            if h[0]!=MAGIC or h[7]>2_000_000: raise ValueError('Header')
                            if len(buf)<32+h[7]: break
                            packet=bytes(buf[:32+h[7]]); del buf[:32+h[7]]
                            if conn is s and h[2]==801 and h[3]==0: send(s,h[1],801,sid,0,typ=1)
                            elif conn is media and h[2:4]==(701,1): result=(h,packet)
                    
                h,packet=result
                import tempfile
                with tempfile.NamedTemporaryFile(prefix='dcc_page_',suffix='.bin',dir='.',delete=False) as f:
                    f.write(packet); print('Rohdaten:',f.name)
                print(f'Seite {page}: status={h[6]} bytes={h[7]}')
                if h[6] or not h[7]: break
                rows=parse_result(packet[32:]); print('Eintraege:',len(rows))
                keys={r.file_name for r in rows}
                print('Neue Dateien:',len(keys-seen))
                if not keys-seen: break
                seen.update(keys)
                print('Erste/letzte Protokollzeit:',rows[0].start_time,rows[-1].stop_time)
                if buffers[s] or buffers[media]:
                    print('Teilpaket vorhanden; weitere Abfrage abgebrochen'); break
            print('Eindeutige Dateien:',len(seen))

        finally:
            try:
                s.settimeout(3); send(s,3,702,sid,0); print('TX 702: Suche beenden'); status,b=reply(s,3,702,sid); print('Stopstatus:',status)
            except (OSError,ValueError,EOFError) as e: print('Stop nicht bestaetigt:',type(e).__name__)
    print('Verbindung geschlossen. Keine Wiedergabe gestartet.')
if __name__=='__main__':
    try: main()
    except (OSError,ValueError,EOFError,ET.ParseError,KeyError,AttributeError) as e:
        print('Diagnose abgebrochen:',type(e).__name__,str(e)); sys.exit(1)
