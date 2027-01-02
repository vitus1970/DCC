#!/usr/bin/env python3
"""Read-only IPC configuration and native live-stream measurements (Python 3.9+)."""
import argparse
import getpass
import json
import re
import select
import socket
import struct
import time
import xml.etree.ElementTree as ET

H=struct.Struct('<8I')
M=struct.Struct('<11I')
MAGIC=0x55AA5A5A
GETTERS=(1100,1107,1108,1016,1026)
FIELDS=set('channel ch_cnt stream_type stream_index bitrate resolution framerate evetn_bitrate evetn_resolution evetn_framerate event_bitrate event_resolution event_framerate work_mode outdoor_day outdoor_night indoor_day indoor_night frequence fixed_mode fixed_mode_start_hour fixed_mode_start_mini fixed_mode_end_hour fixed_mode_end_min analog_ch_cnt digital_ch_cnt'.split())
PROFILE=re.compile(r'stream(?:_cnt|\d+_(?:cnt|stream_index|stream_type|video_width|video_height|support_size|index\d+|type\d+|width\d+|height\d+))')
NUM=re.compile(r'[+-]?\d{1,10}')

def xml(tag,attrs):
    root=ET.Element('Message',Version='1')
    ET.SubElement(ET.SubElement(root,'Header'),tag,attrs)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root,encoding='utf-8')+b'\0'

def parse(b):
    if b'<!' in b or len(b)>65536:raise ValueError('XML')
    return ET.fromstring(b.rstrip(b'\0'))

def read(sock,n,deadline):
    out=bytearray()
    while len(out)<n:
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError()
        sock.settimeout(remaining)
        b=sock.recv(n-len(out))
        if not b:raise EOFError()
        out.extend(b)
    return bytes(out)

class Session:
    def __init__(self,sock):
        self.sock=sock; self.seq=0; self.sid=0

    def request(self,cmd,mask=0,body=b''):
        if cmd not in (100,200,*GETTERS):raise ValueError('Befehl nicht erlaubt')
        if cmd in GETTERS and (body or (mask!=0 if cmd in (1100,1107) else mask not in (1,2,4,8))):
            raise ValueError('Leseabfrage')
        seq=self.seq;self.seq+=1
        self.sock.settimeout(8)
        self.sock.sendall(H.pack(MAGIC,seq,cmd,0,self.sid,mask,0,len(body))+body)
        end=time.monotonic()+8
        for _ in range(64):
            h=H.unpack(read(self.sock,H.size,end))
            if h[0]!=MAGIC or h[7]>65536:raise ValueError('Header')
            b=read(self.sock,h[7],end)
            if (h[1],h[2],h[3])==(seq,cmd,1):return h[6],b
            if h[2]==801 and h[3]==0:self.ack(h)
        raise TimeoutError()

    def ack(self,h):
        self.sock.sendall(H.pack(MAGIC,h[1],801,1,self.sid,0,0,0))

    def login(self,user,pw):
        if any(len(s.encode())>31 or any(ord(c)<32 for c in s) for s in (user,pw)):
            raise ValueError('Zugangsdaten')
        status,b=self.request(100,body=xml('login_request',dict(username=user,password=pw)))
        if status:raise PermissionError()
        el=parse(b).find('Header/login_reply')
        if el is None:raise ValueError('Login')
        self.sid=int(el.attrib['login_id']);port=int(el.attrib['data_port'])
        if not 0<=self.sid<=0xffffffff or not 1<=port<=65535:raise ValueError('Login')
        return port

def inventory(cmd,status,b):
    item=dict(command=cmd,result=status,payload_bytes=len(b),values=[])
    if status or not b:return item
    try:root=parse(b)
    except (ValueError,ET.ParseError):
        item['note']='unexpected_xml';return item
    for node in list(root.iter())[:100]:
        # Strict allowlist; never export arbitrary attribute names, raw bytes or text.
        v={k:x for k,x in node.attrib.items() if (k in FIELDS or PROFILE.fullmatch(k)) and NUM.fullmatch(x)}
        if v:item['values'].append(v)
    return item

class Measure:
    def __init__(self):
        self.buf=bytearray();self.video=0;self.key=0;self.bytes=0;self.profiles=set()
        self.stamps=[];self.last_key=None;self.gaps=[]
    def feed(self,data):
        self.buf.extend(data)
        while len(self.buf)>=M.size:
            h=M.unpack_from(self.buf)
            if h[0]!=MAGIC or not 0<h[10]<=16*1024*1024:raise ValueError('Media header')
            n=M.size+h[10]
            if len(self.buf)<n:break
            del self.buf[:n]
            if h[2] not in (0,1):continue
            if h[4] not in (1,2) or not 0<h[6]<=8192 or not 0<h[7]<=8192 or h[9]>=1000000:
                raise ValueError('Media fields')
            stamp=h[8]*1000000+h[9]
            self.profiles.add(({1:'h264',2:'hevc'}[h[4]],h[6],h[7]))
            self.video+=1;self.bytes+=h[10];self.stamps.append(stamp)
            if h[2]==0:
                self.key+=1
                if self.last_key is not None:self.gaps.append(self.video-self.last_key)
                self.last_key=self.video
    def report(self,elapsed):
        steps=[b-a for a,b in zip(self.stamps,self.stamps[1:])]
        fps=round((len(self.stamps)-1)*1e6/(self.stamps[-1]-self.stamps[0]),2) if steps and all(x>0 for x in steps) else None
        return dict(video_frames=self.video,keyframes=self.key,profiles=[dict(codec=c,width=w,height=h) for c,w,h in sorted(self.profiles)],
                    source_fps=fps,received_video_kbit_s=round(self.bytes*8/max(.001,elapsed)/1000,2),
                    keyframe_intervals_frames=self.gaps,measurement_seconds=round(elapsed,2))

def sample(connect,host,user,pw,ch,index,seconds):
    m=Measure();started=None
    try:
        with connect((host,6001),timeout=8) as control:
            s=Session(control);port=s.login(user,pw)
            for cmd,mask in ((1100,0),(1107,0),(1108,1<<(ch-1))):
                status,b=s.request(cmd,mask)
                if status:raise ValueError('Stream query')
            with connect((host,port),timeout=8) as media:
                deadline=time.monotonic()+8
                h=H.unpack(read(media,H.size,deadline))
                if h[0]!=MAGIC or h[2]!=800 or h[6]!=0 or h[7]!=4:raise ValueError('Media session')
                msid=struct.unpack('<I',read(media,4,deadline))[0]
                status,_=s.request(200,1<<(ch-1),xml('open_channel_request',dict(socket=str(msid&65535),stream=str(index))))
                if status:raise ValueError('Stream open')
                started=time.monotonic();end=started+seconds;controlbuf=bytearray()
                while time.monotonic()<end:
                    ready,_,_=select.select([control,media],[],[],max(0,min(.5,end-time.monotonic())))
                    for p in ready:
                        p.settimeout(1);data=p.recv(65536)
                        if not data:raise EOFError()
                        if p is media:m.feed(data)
                        else:
                            controlbuf.extend(data)
                            while len(controlbuf)>=H.size:
                                h=H.unpack_from(controlbuf)
                                if h[0]!=MAGIC or h[7]>65536:raise ValueError('Control header')
                                if len(controlbuf)<H.size+h[7]:break
                                del controlbuf[:H.size+h[7]]
                                if h[2]==801 and h[3]==0:s.ack(h)
                result=m.report(time.monotonic()-started)
                result['status']='ok' if m.video else 'no_video'
                return result
    except (OSError,ValueError,EOFError,KeyError,ET.ParseError) as e:
        result=m.report(time.monotonic()-started if started else 0)
        result.update(status='incomplete',error=type(e).__name__)
        return result

def collect(connect,host,user,pw,channels,seconds):
    report=dict(version='1.0',configuration_read_only=True,configuration=[],streams=[])
    for ch in channels:
        # IPC getter gets a separate connection, allowing further probes even if unsupported.
        for cmd in (1100,1107,1108,1016,1026):
            if ch!=channels[0] and cmd in (1100,1107):continue
            try:
                with connect((host,6001),timeout=8) as sock:
                    s=Session(sock);s.login(user,pw)
                    status,b=s.request(cmd,0 if cmd in (1100,1107) else 1<<(ch-1))
                    result=inventory(cmd,status,b)
            except PermissionError:
                report['error']='login_rejected';return report
            except (OSError,ValueError,EOFError,KeyError,ET.ParseError) as e:
                result=dict(command=cmd,error=type(e).__name__)
            result['channel']=None if cmd in (1100,1107) else ch
            report['configuration'].append(result)
        if seconds:
            for index in (0,1):
                result=sample(connect,host,user,pw,ch,index,seconds)
                result.update(channel=ch,stream_index=index)
                report['streams'].append(result)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',required=True);p.add_argument('--user',default='admin')
    p.add_argument('--channels',default='1');p.add_argument('--seconds',type=int,choices=(0,10,20,30),default=20,help='0 = nur Konfiguration')
    a=p.parse_args()
    try:channels=list(dict.fromkeys(int(n) for n in a.channels.split(',')))
    except ValueError:p.error('Kanäle 1–4')
    if not channels or any(c not in range(1,5) for c in channels):p.error('Kanäle 1–4')
    print(json.dumps(collect(socket.create_connection,a.host,a.user,getpass.getpass('Receiver-Passwort: '),channels,a.seconds),indent=2))
if __name__=='__main__':main()
