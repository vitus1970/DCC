#!/usr/bin/env python3
"""Experimental local login probe for the supplied DVR client protocol."""
import argparse
import signal
import secrets
from http.cookies import SimpleCookie
from urllib.parse import parse_qs
import getpass
import socket
import struct
import sys
import time
import select
import os
import re
from pathlib import Path
import xml.etree.ElementTree as ET

HOST = '192.0.2.10'
PORT = 6001
MAGIC = 0x55AA5A5A
HEADER = struct.Struct('<8I')

def packet(user, password):
    for value in (user, password):
        if len(value.encode('utf-8')) > 31 or any(ord(c) < 32 for c in value):
            raise ValueError('Zugangsdaten zu lang oder enthalten Steuerzeichen.')
    root = ET.Element('Message', Version='1')
    header = ET.SubElement(root, 'Header')
    ET.SubElement(header, 'login_request', username=user, password=password)
    body = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding='utf-8') + b'\0'
    return HEADER.pack(MAGIC, 0, 100, 0, 0, 0, 0, len(body)) + body

def receive(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size-len(data))
        if not part:
            raise EOFError(f'Verbindung beendet ({len(data)}/{size} Bytes).')
        data.extend(part)
    return bytes(data)

def acknowledge(sock, h, sid):
    if h[2] == 801 and h[3] == 0:
        sock.sendall(HEADER.pack(MAGIC,h[1],801,1,sid,0,0,0))
        print("Keepalive 801 beantwortet", flush=True)
        return True
    return False

def keepalive(sock):
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
    for name,value in (("TCP_KEEPIDLE",3),("TCP_KEEPALIVE",3),("TCP_KEEPINTVL",5)):
        option=getattr(socket,name,None)
        if option is not None:
            try: sock.setsockopt(socket.IPPROTO_TCP,option,value)
            except OSError: pass

def reply(sock, command, seq, sid=0):
    import time
    deadline = time.monotonic() + 8
    for _ in range(32):
        sock.settimeout(max(0.01, deadline-time.monotonic()))
        h = HEADER.unpack(receive(sock, HEADER.size))
        if h[0] != MAGIC:
            raise ValueError('magic')
        if h[7] > 2_000_000:
            raise ValueError('size')
        body = receive(sock, h[7])
        print(f'Header: Befehl={h[2]}, Sequenz={h[1]}, Typ={h[3]}, Nutzdaten={h[7]}')
        if (h[2], h[1], h[3]) == (command, seq, 1):
            print(f'Passende Antwort: Ergebnis={h[6]}')
            return h[6], body
        if not acknowledge(sock,h,sid): print('Zwischennachricht:',h[2])
        if time.monotonic() >= deadline:
            break
    raise ValueError('header')

def session(body):
    node = ET.fromstring(body.rstrip(b'\0')).find('Header/login_reply')
    if node is None:
        raise ValueError('login_reply fehlt.')
    sid = int(node.attrib['login_id'], 10)
    if not 0 <= sid <= 0xffffffff:
        raise ValueError('Ungueltige Sitzungskennung.')
    return sid

def config_packet(sid):
    return HEADER.pack(MAGIC, 1, 1100, 0, sid, 0, 0, 0)

def describe(body):
    try:
        root = ET.fromstring(body.rstrip(b'\0'))
    except ET.ParseError:
        print('Keine lesbare XML-Antwort; Rohdaten bleiben verborgen.')
        return
    print('XML-Struktur (nur Namen, keine Werte):')
    for node in list(root.iter())[:100]:
        print('Element:', node.tag, '| Attribute:', ', '.join(node.attrib))

def media_port(body):
    node = ET.fromstring(body.rstrip(b'\0')).find('Header/login_reply')
    value = node.get('data_port') if node is not None else None
    if value is None:
        return None
    port = int(value)
    if not 1 <= port <= 65535:
        return None
    return port

def query_packet(sid, seq, command, mask=0):
    return HEADER.pack(MAGIC, seq, command, 0, sid, mask, 0, 0)

def media_session(sock):
    h = HEADER.unpack(receive(sock, 32))
    print(f'Medienheader: Befehl={h[2]}, Typ={h[3]}, Nutzdaten={h[7]}')
    if h[0] != MAGIC or h[2] != 800 or h[6] != 0 or h[7] != 4:
        raise ValueError('Unerwarteter Medienheader.')
    return struct.unpack('<I', receive(sock, 4))[0]

def profiles(body, channel=0):
    node = ET.fromstring(body.rstrip(b'\0')).find('Header/stream_ch')
    if node is None:
        raise ValueError('Streamprofile fehlen')
    result = []
    prefix = f'stream{channel}' if f'stream{channel}_cnt' in node.attrib else 'stream0'
    for i in range(min(int(node.get(prefix+'_cnt', '0')), 32)):
        idx, typ, w, h = (int(node.attrib[f'{prefix}_{key}{i}']) for key in ('index','type','width','height'))
        if 0 <= idx <= 0xffffffff and w > 0 and h > 0:
            result.append((idx, typ, w, h))
    if not result:
        raise ValueError('Keine gueltigen Streamprofile')
    return result

def open_packet(sid, seq, msid, index, channel=0):
    root = ET.Element('Message', Version='1')
    ET.SubElement(ET.SubElement(root, 'Header'), 'open_channel_request', socket=str(msid & 0xffff), stream=str(index))
    body = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding='utf-8') + b'\0'
    return HEADER.pack(MAGIC,seq,200,0,sid,1<<channel,0,len(body))+body

import subprocess
import threading
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MEDIA = struct.Struct('<11I')

def frames(chunks):
    buf = bytearray()
    for chunk in chunks:
        buf.extend(chunk)
        while len(buf) >= MEDIA.size:
            h = MEDIA.unpack_from(buf)
            if h[0] != MAGIC or not 0 < h[10] <= 16*1024*1024:
                raise ValueError('Unbekannter Medienheader')
            end = MEDIA.size + h[10]
            if len(buf) < end: break
            yield h, bytes(buf[MEDIA.size:end])
            del buf[:end]
    if buf: raise EOFError('Unvollstaendiges Medienpaket')

class State:
    def __init__(self, channel=0, name="Kamera 1"):
        self.channel=channel; self.name=name
        self.profile='hd'; self.mime=None; self.output_resolution=None; self.transcoded=False; self.desired=1; self.active=None; self.codec=None; self.resolution=None; self.rate=0; self.fallback=False; self.changed=threading.Event(); self.cv = threading.Condition(); self.jpeg = None; self.seq = 0
        self.transport='mp4'; self.transport_reason='MP4 bevorzugt'; self.retry_at=0; self.mp4_failures=0; self.generation=0; self.init=None; self.fragments=deque(maxlen=24); self.fragment_seq=0; self.output_bytes=0
        self.last_input=None; self.input_bytes=0; self.http_bytes=0; self.errors=0; self.pid=None
        self.status = 'Warte auf Videobilder'; self.stop = threading.Event(); self.started=time.monotonic(); self.last_frame=None
    def update(self, status):
        with self.cv:
            self.status = status; self.cv.notify_all()
    def publish(self, jpeg):
        with self.cv:
            self.jpeg = jpeg; self.seq += 1; self.last_frame=time.monotonic(); self.status = 'Live'; self.cv.notify_all()

import json
from collections import deque
import resource
import base64
import hmac
import secrets
import ipaddress
import platform
from dcc_layout import Layout
from dcc_pages import SETTINGS
from dcc_ui import page as ui_page
from dcc_config_read import receiver_report
from dcc_time import TimeConfig, TimeError, Rejected
from dcc_archive import Archive, ArchiveError, safe_range
ARCHIVE_PAGE=ui_page(Path(__file__).with_name("dcc_archive.html").read_bytes(),"/playback")
PAGE = r'''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DVR Control Center 1.5.0</title><style>
body{background:#10151d;color:#e8edf5;font:16px system-ui;margin:0}main{max-width:1600px;margin:auto;padding:20px}#grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}#grid.single{grid-template-columns:1fr}.cam{background:#19212c;border-radius:12px;padding:12px;min-width:0}.cam img{width:100%;aspect-ratio:16/9;object-fit:contain;background:#080b10;display:block;cursor:pointer}.bar{display:flex;justify-content:space-between;gap:8px;align-items:center;margin:8px 0}button{background:#303c4c;color:white;border:0;border-radius:6px;padding:9px;cursor:pointer}small{color:#aab8ca}.cam:fullscreen{display:flex;flex-direction:column;justify-content:center}.cam:fullscreen img{max-height:85vh}[hidden]{display:none!important}@media(max-width:650px){#grid{grid-template-columns:1fr}}.bar{flex-wrap:wrap}.bar select{max-width:100%;background:#303c4c;color:white;border:0;padding:10px;border-radius:6px}button:disabled{opacity:.42;cursor:not-allowed}video{cursor:pointer}#system{background:#19212c;padding:16px;border-radius:12px;margin:12px 0}#system pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px system-ui}@media(max-width:650px){main{padding:10px}h1{font-size:22px}.cam{padding:8px}button,select{min-height:44px}}*{box-sizing:border-box}body{background:#10151d;color:#e8edf5;font:16px system-ui;margin:0}main{max-width:1600px;margin:auto;padding:20px}.top{margin-bottom:20px;border-bottom:1px solid #344154;padding-bottom:16px}.top h1{font-size:25px;margin:0 0 16px}.top small,small{color:#aab8ca}nav{display:flex;gap:8px;flex-wrap:wrap}nav a,button{background:#303c4c;color:#fff;text-decoration:none;border:0;border-radius:8px;padding:12px;cursor:pointer;font:inherit}nav .active{background:#285487}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.tile,.panel{background:#19212c;border-radius:12px;padding:16px;min-width:0}.tile span{display:block;color:#aab8ca;font-size:13px}.tile strong{display:block;font-size:25px;margin-top:8px;font-variant-numeric:tabular-nums}.panel{margin-top:16px}.line{display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between;border-bottom:1px solid #344154;padding:10px 0}.good{color:#75d9a1}.warn{color:#f5bd71}canvas{width:100%;height:210px;display:block}h2{font-size:19px} @media(max-width:650px){main{padding:10px}.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.tile{padding:10px}.tile strong{font-size:20px}}</style><main><!--DCC_HEADER--><p><button id="back" hidden>Alle Kameras</button> <span id="overall"></span> <select id="layoutSize"><option value="4" selected>4 Kameras</option><option value="8">8 Kameras</option></select> <label id="gridProfileLabel">Übersicht <select id="gridProfile"><option value="sd" selected>SD</option><option value="eco">Datenspar</option><option value="hd">HD</option></select></label> <button id="prev" hidden>Vorherige</button> <button id="next" hidden>Nächste</button></p><button id="sysbtn" hidden>Systemmonitor</button><section id="system" hidden><h2>Systemmonitor</h2><pre id="stats">Warte auf Messwerte</pre><small>CPU: ps-Schätzung, auf alle Kerne normiert. RAM: RSS-Summe, ggf. gemeinsam genutzte Seiten mehrfach. Netzwerk: Medienpakete / Video-HTTP-Nutzdaten ohne Protokoll-Overhead. Alter: letzte Serverausgabe, keine Ende-zu-Ende-Latenz.</small></section><div id="grid"></div><p><small>Nur lokal · Keine Aufzeichnung · H.264 · Profile pro Kamera</small></p></main><script>
const clientId=Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join('-');
const grid=document.querySelector('#grid'),back=document.querySelector('#back'),cards=new Map();let selected=null,viewEpoch=0; const modes=new Map();let order=[],page=0,size=4;const cameraNames=new Map();const visible=()=>order.slice(page*size,(page+1)*size);function navButtons(){let one=selected!==null;document.querySelector('#layoutSize').hidden=one;document.querySelector('#gridProfileLabel').hidden=one;document.querySelector('#overall').hidden=one;let i=selected!==null?order.indexOf(selected):page;for(const [id,d] of [['prev',-1],['next',1]]){let b=document.querySelector('#'+id);const target=order[i+d];b.hidden=!one||target===undefined;b.disabled=target===undefined;if(target!==undefined)b.textContent=(d<0?"‹ ":"")+(cameraNames.get(target)||("Kamera "+target))+(d>0?" ›":"")}}function refreshView(){navButtons();viewEpoch++;modes.clear();for(const [n,c] of cards){c.hidden=selected!==null?n!==selected:!visible().includes(n);c.querySelector(".zoom").hidden=selected!==n;c.state={...c.state,needed:false}}grid.style.gridTemplateColumns=selected!==null?'1fr':size===8&&innerWidth>1000?'repeat(4,minmax(0,1fr))':innerWidth>650?'repeat(2,minmax(0,1fr))':'1fr'}document.querySelector('#layoutSize').onchange=e=>{size=Number(e.target.value);page=0;selected=null;back.hidden=true;refreshView()};document.querySelector('#gridProfile').onchange=()=>{modes.clear();viewEpoch++;for(const c of cards.values())c.state={...c.state,needed:false}};window.addEventListener('resize',()=>{grid.style.gridTemplateColumns=selected!==null?'1fr':size===8&&innerWidth>1000?'repeat(4,minmax(0,1fr))':innerWidth>650?'repeat(2,minmax(0,1fr))':'1fr'});function move(d){if(selected!==null){let i=order.indexOf(selected)+d;if(i>=0&&i<order.length)focus(order[i]);return}if(size===1){page=Math.max(0,Math.min(order.length-1,page+d));refreshView()}}document.querySelector('#prev').onclick=()=>move(-1);document.querySelector('#next').onclick=()=>move(1);
const post=(path,data)=>fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status)});
function focus(id){if(selected===id)return; modes.clear();selected=id;grid.classList.toggle('single',id!==null);back.hidden=id===null;for(const [n,c] of cards)c.hidden=id!==null?n!==id:!visible().includes(n);viewEpoch++; for(const c of cards.values())c.state={...c.state,needed:false};refreshView();}back.onclick=()=>focus(null);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function append(sb,b){return new Promise((ok,no)=>{const done=()=>{clean();ok()},fail=()=>{clean();no(Error('MSE'))},clean=()=>{sb.removeEventListener('updateend',done);sb.removeEventListener('error',fail);sb.removeEventListener('abort',fail)};sb.addEventListener('updateend',done);sb.addEventListener('error',fail);sb.addEventListener('abort',fail);try{sb.appendBuffer(b)}catch(e){clean();no(e)}})}
function add(s){let c=document.createElement('section');c.className='cam';c.innerHTML='<div class="bar"><strong></strong><span class="status"></span></div><video muted autoplay playsinline style="width:100%;aspect-ratio:16/9;background:#080b10;object-fit:contain"></video><img hidden alt="Warte auf Kamerabild"><div class="bar"><small></small><label>Qualität <select class="mode"><option value="hd">HD</option><option value="sd">SD</option><option value="eco">Datenspar</option></select></label><button class="full">Vollbild</button><button class="zoom">Zoom 1×</button><button class="snap">Bild speichern</button></div>';c.querySelector('strong').textContent=s.name;let im=c.querySelector('img'),v=c.querySelector('video');for(let el of [im,v])el.onclick=()=>focus(selected===s.channel?null:s.channel);c.querySelector('.full').onclick=()=>{focus(s.channel);if(c.requestFullscreen)c.requestFullscreen().catch(()=>{});else if(c.webkitRequestFullscreen)c.webkitRequestFullscreen()};c.querySelector('.mode').onchange=e=>{modes.set(s.channel,e.target.value);viewEpoch++;c.state={...c.state,needed:false}};let zoom=1;for(const e of [im,v]){e.style.transformOrigin='center';}c.style.overflow='hidden';c.querySelector('.zoom').onclick=()=>{zoom=zoom===3?1:zoom+1;for(const e of [im,v])e.style.clipPath=zoom===1?'none':`inset(${(1-1/zoom)*50}%)`;for(const e of [im,v])e.style.transform=`scale(${zoom})`;c.querySelector('.zoom').textContent='Zoom '+zoom+'×'};c.querySelector('.snap').onclick=()=>{try{let e=v.hidden?im:v,w=e.videoWidth||e.naturalWidth,h=e.videoHeight||e.naturalHeight;if(!w||!h)throw Error();let canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;canvas.getContext('2d').drawImage(e,0,0,w,h);canvas.toBlob(b=>{if(!b)return;let a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='DCC_Kamera_'+(s.channel+1)+'_'+Date.now()+'.jpg';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)},'image/jpeg',.95)}catch(e){alert('Noch kein Kamerabild verfügbar')}};grid.append(c);cards.set(s.channel,c);c.state=s;c.requestAt=performance.now();c.first=null;c.hidden=selected!==null?selected!==s.channel:!visible().includes(s.channel);
let last=-1,imgurl=null,mediaurl=null,ms=null,sb=null,gen=-1,after=0,failures=0,attemptStart=0,seenGeneration=-1,streamKey=null,playProgress=0,playTime=-1;
function reset(){playProgress=Date.now();playTime=-1;sb=null;ms=null;gen=-1;v.removeAttribute('src');v.load();if(mediaurl)URL.revokeObjectURL(mediaurl);mediaurl=null}
let loopEpoch;async function loop(){while(true){loopEpoch=viewEpoch;try{
 const st=c.state;if(c.hidden||!st.needed){if(ms)reset();await sleep(300);continue}
 if(streamKey!==st.key){reset();streamKey=st.key;failures=0;attemptStart=0;}
 if(!st.mime){await sleep(250);continue}
 const M=[window.ManagedMediaSource,window.MediaSource].find(m=>m&&m.isTypeSupported(st.mime));
 if(!M){c.diag='H.264-MP4 wird vom Browser nicht unterstützt';await sleep(2000);continue}
 const base='/mp4/'+st.key+'/'+st.generation+'/';
 if(gen!==st.generation){reset();const r=await fetch(base+'init');if(r.status!==200){await sleep(250);continue}const init=await r.arrayBuffer();if(loopEpoch!==viewEpoch)continue;after=Number(r.headers.get('X-Frame'));ms=new M();v.disableRemotePlayback=true;v.setAttribute('disableremoteplayback','');v.playsInline=true;v.muted=true;mediaurl=URL.createObjectURL(ms);const opened=new Promise(ok=>ms.addEventListener('sourceopen',ok,{once:true}));v.src=mediaurl;await Promise.race([opened,sleep(5000).then(()=>{throw Error('MSE timeout')})]);sb=ms.addSourceBuffer(st.mime);await append(sb,init);gen=st.generation;attemptStart=Date.now();v.pause();c.diag='Puffert';}
 if(loopEpoch!==viewEpoch)continue;
 const r=await fetch(base+after,{cache:'no-store'});
 if(r.status===409){c.diag='Puffer verloren – Verbindung erneuert';reset();await sleep(500);continue}
 if(r.status===200){const data=await r.arrayBuffer();if(loopEpoch!==viewEpoch)continue;await append(sb,data);after=Number(r.headers.get('X-Frame'))}else if(r.status!==204){throw Error('HTTP '+r.status)}
 if(v.error)throw Error('Video decoder');
 if(sb.buffered.length){
   const end=sb.buffered.end(sb.buffered.length-1),begin=sb.buffered.start(0),target=st.profile==='eco'?4:2;
   if(v.currentTime<begin-.05)v.currentTime=begin;
   c.buffer=Math.max(0,end-v.currentTime);
   // No regular jumping to live edge; modest catch-up only.
   if(v.paused&&c.buffer>=target){v.play().catch(()=>{});}
   if(!v.paused)v.playbackRate=c.buffer>target+3?1.05:1;
   if(v.currentTime-begin>12&&!sb.updating){sb.remove(begin,v.currentTime-5);while(sb.updating)await sleep(30)}
   if(v.readyState>=2&&v.videoWidth>0&&!v.paused){if(c.first==null)c.first=(performance.now()-c.requestAt)/1000;c.diag='H.264 · '+v.videoWidth+'×'+v.videoHeight}
 }
 if(document.hidden||v.currentTime>playTime+.05){playTime=v.currentTime;playProgress=Date.now()}
 else if(!v.paused&&Date.now()-playProgress>25000)throw Error('Keine Wiedergabefortschritte');
 if(Date.now()-attemptStart>30000&&(!sb||!sb.buffered.length))throw Error('Kein MP4-Puffer');
 if(r.status===204)await sleep(250);
 }catch(e){c.diag='Erneuter H.264-Verbindungsversuch: '+e.message;reset();await sleep(1500)}}}loop();return c}
function exitFull(){if(!document.fullscreenElement&&!document.webkitFullscreenElement)focus(null)}document.addEventListener('fullscreenchange',exitFull);document.addEventListener('webkitfullscreenchange',exitFull);
async function poll(){try{if(!order.length){let r=await fetch('/layout');if(!r.ok)throw Error(r.status);const layout=await r.json();order=layout.map(x=>x.channel);for(const x of layout)cameraNames.set(x.channel,x.name);navButtons()}let epoch=viewEpoch;let q=new URLSearchParams({client:clientId,focus:selected===null?'grid':String(selected)});q.set('visible',(selected===null?visible():[selected]).join(','));for(const k of (selected===null?visible():[selected])){q.set('profile_'+k,modes.get(k)||(selected===null?document.querySelector('#gridProfile').value:'hd'))}let response=await fetch('/status?'+q,{cache:'no-store'});if(response.status===401){location.reload();return}let ss=await response.json();if(epoch!==viewEpoch)return;for(let s of ss){let c=cards.get(s.channel)||add(s);if(c.state.key!==s.key||!c.state.needed){c.requestAt=performance.now();c.first=null;c.buffer=null}c.state=s;cameraNames.set(s.channel,s.name);c.querySelector('.mode').value=s.profile;c.querySelector('.snap').disabled=!c.querySelector('video').videoWidth;c.querySelector('.snap').title=c.querySelector('.snap').disabled?'Noch kein Kamerabild verfügbar.':'Bild als JPEG speichern.';c.querySelector('.zoom').hidden=selected!==s.channel;c.querySelector('.zoom').disabled=selected!==s.channel;c.querySelector('.zoom').title=selected!==s.channel?'Zoom nur in der Einzelansicht.':'Digitaler Zoom';c.querySelector('strong').textContent=s.name;c.querySelector('.status').textContent=s.status+(c.diag?' · '+c.diag:'');c.querySelector('small').textContent=(s.profile||'').toUpperCase()+' · Quelle '+(s.codec??'–')+' '+(s.resolution??'–')+' · '+s.rate+' kbit/s · '+(s.transcoded?'Neukodierung':'Stream Copy')+' · Start '+(Number.isFinite(c.first)?c.first.toFixed(2):'–')+' s · Puffer '+(Number.isFinite(c.buffer)?c.buffer.toFixed(2):'–')+' s'}navButtons();if(!grid.dataset.ordered){for(const n of order)if(cards.has(n))grid.append(cards.get(n));grid.dataset.ordered="1";}document.querySelector('#overall').textContent=ss.filter(s=>s.needed&&s.status==='Live'&&s.age<5).length+' / '+ss.filter(s=>s.needed).length+' live'}catch(e){document.querySelector('#overall').textContent='Webserver offline'}finally{setTimeout(poll,1000)}}poll();window.addEventListener('pagehide',()=>{navigator.sendBeacon('/release',JSON.stringify({client:clientId}))});
const panel=document.querySelector('#system'), sysbtn=document.querySelector('#sysbtn');
sysbtn.onclick=()=>{panel.hidden=!panel.hidden;sysbtn.setAttribute('aria-expanded',String(!panel.hidden))};
const mb=x=>x==null?'–':(x/1048576).toFixed(1)+' MiB', val=x=>x==null?'–':x;
async function monitor(){try{if(!panel.hidden){let r=await fetch('/metrics',{cache:'no-store'});if(!r.ok)throw Error(r.status);let m=await r.json();document.querySelector('#stats').textContent=[`Browser: ${navigator.userAgent} | MSE: ${!!window.MediaSource} | MMS: ${!!window.ManagedMediaSource}`,...Array.from(cards.values()).map(c=>c.state.name+': '+(c.diag||'–')),`Laufzeit: ${m.uptime} s | ${m.platform} | ${m.cores} Kerne`,`Python: ${val(m.python_cpu)} % CPU | ${mb(m.python_ram)}`,`FFmpeg: ${val(m.ffmpeg_cpu)} % CPU | ${mb(m.ffmpeg_ram)}`,`Video RX: ${val(m.rx_kbps)} kbit/s | TX: ${val(m.tx_kbps)} kbit/s`,`Aktive FFmpeg: ${m.active} | Browser-Tabs: ${m.clients} | Receiver-Worker: ${m.workers}`,...m.cameras.map(c=>`${c.name} [Stream ${c.desired}, ${c.viewers} Zuschauer]: ${c.healthy?'OK':'Prüfen'} | ${c.transport.toUpperCase()} | Alter ${val(c.age)} s | Fehler ${c.errors} | ${c.status}`)].join('\n')}}catch(e){document.querySelector('#stats').textContent='Messung nicht verfügbar'}finally{setTimeout(monitor,2000)}}monitor();</script></html>'''.encode()

MONITOR = r'''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DCC Systemmonitor</title><style>*{box-sizing:border-box}body{background:#10151d;color:#e8edf5;font:16px system-ui;margin:0}main{max-width:1600px;margin:auto;padding:20px}.top{margin-bottom:20px;border-bottom:1px solid #344154;padding-bottom:16px}.top h1{font-size:25px;margin:0 0 16px}.top small,small{color:#aab8ca}nav{display:flex;gap:8px;flex-wrap:wrap}nav a,button{background:#303c4c;color:#fff;text-decoration:none;border:0;border-radius:8px;padding:12px;cursor:pointer;font:inherit}nav .active{background:#285487}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.tile,.panel{background:#19212c;border-radius:12px;padding:16px;min-width:0}.tile span{display:block;color:#aab8ca;font-size:13px}.tile strong{display:block;font-size:25px;margin-top:8px;font-variant-numeric:tabular-nums}.panel{margin-top:16px}.line{display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between;border-bottom:1px solid #344154;padding:10px 0}.good{color:#75d9a1}.warn{color:#f5bd71}canvas{width:100%;height:210px;display:block}h2{font-size:19px} @media(max-width:650px){main{padding:10px}.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.tile{padding:10px}.tile strong{font-size:20px}}</style><main><!--DCC_HEADER--><div class="line"><h2>Systemübersicht</h2><strong id="state">Warte auf Messwerte</strong></div><p><small id="info">Diese Seite startet keine Kameras.</small></p><div class="tiles" id="tiles"></div><section class="panel"><h2>Kamerastreams</h2><div id="streams"></div></section><section class="panel"><h2>Wiedergabesitzung</h2><div id="playbackDetail">Inaktiv</div></section><section class="panel"><h2>Ressourcenverlauf</h2><div class="line"><label>Anzeige + CSV <select id="hours"><option value="1">1 h</option><option value="6">6 h</option><option value="24" selected>24 h</option><option value="168">7 Tage</option></select></label><label>Messintervall <select id="interval"><option>2</option><option selected>5</option><option>10</option><option>30</option></select> s</label><label>Server-Aufbewahrung <select id="retention"><option value="1">1 h</option><option value="6">6 h</option><option value="24" selected>24 h</option><option value="168">7 Tage</option></select></label><button id="apply">Übernehmen</button></div><p id="historySettingsStatus" role="status" class="muted"></p><p id="historyInfo"></p><div id="charts"></div><p id="summary"></p><button id="clear">Statistik zurücksetzen</button> <button id="export">CSV exportieren</button></section><p><small>RSS/PSS und cgroup-RAM haben unterschiedliche Abrechnungsgrenzen; nicht direkt vergleichbar. CPU auf alle Kerne normiert. Verlauf auf dem Server im RAM, auch ohne Browser. Neustart löscht Verlauf. CSV enthält alle Messpunkte des gewählten Zeitraums; Diagramme sind verdichtet. Netzwerkwerte ohne Protokoll-Overhead, Live und Archiv getrennt. Archiv-CPU/RSS umfasst Wiedergabe- und Exportprozesse. Monitor-Tabs mit 15 s Nachlauf.</small></p></main><script>
let historyData=null;const el=id=>document.getElementById(id), rows=[], token=Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join('-');
const fields=['python_cpu','ffmpeg_cpu','python_ram','ffmpeg_ram','python_pss','ffmpeg_pss','container_ram','rx_kbps','tx_kbps','clients','monitor_clients','workers','active','version','mp4_streams','jpeg_streams','sd_streams','hd_streams','playback_jobs','playback_cached','playback_streams','playback_exports','playback_queue_bytes','playback_cpu','playback_ram'];
const v=x=>x==null?'–':Number(x).toLocaleString('de-DE',{maximumFractionDigits:2}), mb=x=>x==null?'–':v(x/1048576)+' MiB';
const sum=(a,b)=>a==null||b==null?null:a+b;
const specs=[['CPU (%)',[['Python','python_cpu'],['FFmpeg','ffmpeg_cpu']]],['RAM (MiB)',[['Python RSS','python_ram'],['FFmpeg RSS','ffmpeg_ram'],['Container','container_ram']]],['Live-Video (kbit/s)',[['RX','rx_kbps'],['TX','tx_kbps']]],['Archiv (kbit/s)',[['RX','archive_rx_kbps'],['TX','archive_tx_kbps']]]];
const colors=['#75d9a1','#79b8ff','#f5bd71'];
for(const [title,series] of specs){let h=document.createElement('h3');h.textContent=title;el('charts').append(h);let c=document.createElement('canvas');c.setAttribute('aria-label',title);el('charts').append(c);let legend=document.createElement('p');series.forEach(([name],i)=>{let t=document.createElement('span');t.style.color=colors[i];t.textContent='● '+name+'   ';legend.append(t)});el('charts').append(legend)}
function draw(){const now=Date.now(),hours=appliedHours;Array.from(el('charts').querySelectorAll('canvas')).forEach((c,i)=>{const w=c.clientWidth||300,h=210,d=devicePixelRatio||1;c.width=w*d;c.height=h*d;let g=c.getContext('2d');g.scale(d,d);let series=specs[i][1],scale=i===1?1048576:1;let max=Math.max(1,...rows.flatMap(r=>series.map(([,k])=>(r[k]??0)/scale)));max=Math.ceil(max*1.1);let left=54,right=w-12,top=12,bottom=h-28;g.font='11px system-ui';g.fillStyle='#aab8ca';for(let j=0;j<=4;j++){let y=bottom-(bottom-top)*j/4;g.strokeStyle='#344154';g.beginPath();g.moveTo(left,y);g.lineTo(right,y);g.stroke();g.fillText(v(max*j/4),2,y+4)}for(let j=0;j<=3;j++){let x=left+(right-left)*j/3;g.fillText(j===3?'Jetzt':'−'+(hours*(1-j/3)).toFixed(1)+'h',Math.min(x,right-30),h-7)}series.forEach(([,k],n)=>{g.strokeStyle=colors[n];g.lineWidth=2;g.beginPath();let started=false;for(const r of rows){if(r[k]==null){started=false;continue}let x=left+(right-left)*Math.max(0,1-(now-r.time)/(hours*3600000)),y=bottom-(bottom-top)*r[k]/scale/max;if(started)g.lineTo(x,y);else g.moveTo(x,y);started=true}g.stroke()})});let a=rows.map(r=>sum(r.python_cpu,r.ffmpeg_cpu)).filter(x=>x!=null);el('summary').textContent='CPU gesamt: Durchschnitt '+v(historyData?.cpu_avg)+' % · Maximum '+v(historyData?.cpu_max)+' % · '+(historyData?.count??0)+' Messpunkte'}
function render(m){let idle=!m.workers&&!m.active&&!m.clients&&!m.playback_jobs;el('state').textContent=m.playback_jobs?'● Wiedergabe / Export':idle?'● Leerlauf':'● Livebetrieb / Nachlauf';el('state').className=idle?'good':'warn';el('info').textContent=`Laufzeit ${m.uptime} s · ${m.platform} · ${m.cores} Kerne · CPU: ${m.cpu_method}`;let data=[['CPU gesamt',v(sum(m.python_cpu,m.ffmpeg_cpu))+' %'],['PSS gesamt',mb(sum(m.python_pss,m.ffmpeg_pss))],['H.264 / Neukodierung',m.mp4_streams+' / '+m.transcoded_streams],['SD / HD / Spar',m.sd_streams+' / '+m.hd_streams+' / '+m.eco_streams],['Python CPU',v(m.python_cpu)+' %'],['FFmpeg CPU',v(m.ffmpeg_cpu)+' %'],['Python RSS / PSS',mb(m.python_ram)+' / '+mb(m.python_pss)],['FFmpeg RSS / PSS',mb(m.ffmpeg_ram)+' / '+mb(m.ffmpeg_pss)],['Container-RAM',mb(m.container_ram)],['Live-Video RX / TX',v(m.rx_kbps)+' / '+v(m.tx_kbps)+' kbit/s'],['Archiv RX / TX',v(m.archive_rx_kbps)+' / '+v(m.archive_tx_kbps)+' kbit/s'],['Live-Fehler kumuliert',m.live_errors],['Live-Tabs',m.clients],['Monitor-Tabs',m.monitor_clients],['Receiver-Worker',m.workers],['Wiedergabe / Export',m.playback_streams+' / '+m.playback_exports],['Live-Puffer',mb(m.live_buffer_bytes)+' · '+m.live_fragments+' Fragmente'],['Wiedergabe-Puffer',mb(m.playback_queue_bytes)],['Archiv-CPU / RSS',v(m.playback_cpu)+' % / '+mb(m.playback_ram)],['Temporäre Exportclips',m.playback_cached],['FFmpeg/FFprobe-Prozesse',m.active]];el('tiles').replaceChildren();for(const [label,value] of data){let t=document.createElement('div');t.className='tile';let a=document.createElement('span'),b=document.createElement('strong');a.textContent=label;b.textContent=value;t.append(a,b);el('tiles').append(t)}const d=m.playback_detail;el('playbackDetail').textContent=d?d.camera+' · '+(d.paused?'Pausiert':d.state)+' · '+(d.codec||'Verbindet')+' · '+mb(d.received)+' empfangen':'Keine aktive Receiver-Wiedergabe';el('streams').replaceChildren();for(const c of m.camera_names){let r=document.createElement('div');r.className='line';let a=document.createElement('strong'),b=document.createElement('span');a.textContent=c.name;let active=m.cameras.filter(x=>x.channel===c.channel);b.textContent=active.length?active.map(x=>x.profile.toUpperCase()+' '+x.transport.toUpperCase()+' · '+x.viewers+' Zuschauer · '+x.status).join(' / '):'Inaktiv';b.className=active.length?'good':'';r.append(a,b);el('streams').append(r)}}
const postHistory=async(path,data)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});if(!r.ok)throw Error('HTTP '+r.status)};
let initialized=false,historyEpoch=0,appliedHours=24,savedInterval=5,savedRetention=24,dirty=false,applying=false,viewEdited=false;
function syncSettings(){el('hours').value=appliedHours;el('interval').value=savedInterval;el('retention').value=savedRetention}
function settingsUI(){for(const id of ['hours','interval','retention'])el(id).disabled=applying||!initialized;el('apply').disabled=applying||!initialized||!dirty;el('export').disabled=!initialized||applying;el('clear').disabled=applying;el('historySettingsStatus').textContent=applying?'Einstellungen werden übernommen …':dirty?'Noch nicht übernommen · Anzeige und CSV bleiben bei '+appliedHours+' h.':'Aktiv: Anzeige '+appliedHours+' h · Messintervall '+savedInterval+' s · Aufbewahrung '+savedRetention+' h'}
async function loadHistory(){if(applying)return;let e=++historyEpoch;const hours=appliedHours;try{const r=await fetch('/history?hours='+hours,{cache:'no-store'});if(!r.ok)throw Error(r.status);const h=await r.json();if(e!==historyEpoch||applying)return;const initial=!initialized;savedInterval=h.interval;savedRetention=h.retention;if(initial){initialized=true;appliedHours=h.retention;syncSettings();settingsUI();if(hours!==appliedHours)return loadHistory()}else if(!dirty){syncSettings();settingsUI()}else settingsUI();historyData=h;rows.splice(0,rows.length,...h.rows);el('historyInfo').textContent='Server-Aufzeichnung · '+h.count+' Messpunkte · '+h.interval+' s · maximal '+h.effective_hours.toFixed(1)+' h bei aktuellem Intervall'+(h.first?' · seit '+new Date(h.first*1000).toLocaleString('de-DE'):'');draw()}catch(e){if(e===historyEpoch)el('historyInfo').textContent='Verlauf nicht verfügbar'}}
for(const id of ['hours','interval','retention'])el(id).onchange=()=>{if(id==='hours')viewEdited=true;if(id==='retention'&&!viewEdited)el('hours').value=el('retention').value;dirty=true;settingsUI()};
el('apply').onclick=async()=>{if(applying||!dirty)return;const wanted={view:+el('hours').value,interval:+el('interval').value,hours:+el('retention').value};if(wanted.hours<savedRetention&&!confirm('Ältere Messpunkte werden gelöscht. Aufbewahrung verkürzen?'))return;applying=true;++historyEpoch;settingsUI();try{await postHistory('/history/config',{interval:wanted.interval,hours:wanted.hours});appliedHours=wanted.view;savedInterval=wanted.interval;savedRetention=wanted.hours;dirty=false;viewEdited=false;syncSettings();rows.length=0;historyData=null;draw()}catch(e){alert('Einstellung fehlgeschlagen: '+e.message)}finally{applying=false;settingsUI();await loadHistory()}};
settingsUI();
el('clear').onclick=async()=>{if(confirm('Serververlauf für alle Browser löschen?')){try{await postHistory('/history/reset',{});await loadHistory()}catch(e){alert('Reset fehlgeschlagen')}}};
el('export').onclick=async()=>{try{const hours=appliedHours;const r=await fetch('/history.csv?hours='+hours);if(!r.ok)throw Error(r.status);const u=URL.createObjectURL(await r.blob()),a=document.createElement('a');a.href=u;a.download='DCC_1.5.0_Messwerte-'+hours+'h.csv';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}catch(e){alert('Export fehlgeschlagen')}};
async function poll(){try{const r=await fetch('/metrics?monitor='+token,{cache:'no-store'});if(r.status===401){location.reload();return}if(!r.ok)throw Error(r.status);render(await r.json())}catch(e){el('state').textContent='Messung nicht verfügbar';el('state').className='warn'}finally{setTimeout(poll,2000)}}poll();loadHistory();setInterval(loadHistory,10000);window.addEventListener('resize',draw);
</script></html>'''.encode()

PAGE=ui_page(PAGE,"/")
MONITOR=ui_page(MONITOR,"/monitor")

class StreamPool:
    def __init__(self,args,names):
        self.args=args; self.names=names; self.lock=threading.RLock(); self.clients={}; self.states={}; self.workers={}; self.last_used={}; self.closed=False; self.configuring=False
        for ch,name in names.items():
            for n,profile in enumerate(('hd','sd','eco')):
                key=ch*3+n; st=State(ch,name); st.profile=profile; st.desired=0 if profile=='hd' else 1; st.transport_reason='H.264 / '+profile.upper(); st.fixed=True; st.stop.set(); st.status='Inaktiv'; self.states[key]=st
        self.thread=threading.Thread(target=self.sweep,daemon=True); self.thread.start()
    def update(self,token,focus,modes,visible=None):
        with self.lock:
            if self.configuring: return set()
            keys={ch*3+('hd','sd','eco').index(modes.get(ch,'hd' if focus==ch else 'sd')) for ch in self.names if (focus is None or focus==ch) and (visible is None or ch in visible)}
            self.clients[token]=(time.monotonic(),keys); self.reconcile(); return keys
    def release(self,token):
        with self.lock:
            self.clients.pop(token,None); self.reconcile()
    def reconcile(self):
        now=time.monotonic()
        for token,(t,keys) in list(self.clients.items()):
            if now-t>15: del self.clients[token]
        needed=set().union(*(x[1] for x in self.clients.values())) if self.clients else set()
        for key,st in self.states.items():
            worker=self.workers.get(key)
            if worker and not worker.is_alive():
                self.workers.pop(key,None); worker=None
                with st.cv: st.status='Inaktiv'; st.init=None; st.fragments.clear(); st.jpeg=None; st.last_frame=None; st.codec=None; st.mime=None; st.resolution=None; st.output_resolution=None; st.rate=0
            if key in needed and not self.closed:
                self.last_used[key]=now
                if worker is None:
                    with st.cv: st.stop.clear(); st.changed.clear(); st.status='Verbinde'; st.fallback=False
                    worker=threading.Thread(target=run_live,args=(self.args,st),daemon=True); self.workers[key]=worker; worker.start()
            elif worker and (self.closed or now-self.last_used.get(key,now)>=10):
                st.stop.set(); st.changed.set()
    def sweep(self):
        while not self.closed:
            with self.lock: self.reconcile()
            time.sleep(.5)
    def close(self):
        with self.lock:
            self.closed=True; self.reconcile(); workers=list(self.workers.values())
        for w in workers: w.join(timeout=12)
    def viewers(self,key):
        with self.lock: return sum(key in keys for _,keys in self.clients.values())

def handler(pool, credential=None, archive=None):
    states=pool.states
    sessions={}; auth_lock=threading.Lock(); stream_csrf=secrets.token_urlsafe(24)
    time_csrf=secrets.token_urlsafe(32)
    time_config=TimeConfig(pool.args,pool.layout.path.with_name("dcc_time_audit.json")) if hasattr(pool,"layout") else None
    started=time.monotonic(); lock=threading.Lock(); clients={}; previous={}; totals=[0,0,0,0]; last_sample=[None]; cached=[None]
    def metrics():
        with lock:
            now=time.monotonic()
            if cached[0] and now-last_sample[0]<1: return cached[0]
            rows=[]; pids=[os.getpid()]
            for key,st in states.items():
                viewers=pool.viewers(key)
                with st.cv:
                    age=None if st.last_frame is None else round(now-st.last_frame,1)
                    rows.append(dict(name=st.name,channel=st.channel,desired=st.desired,profile=st.profile,codec=st.codec,transcoded=st.transcoded,viewers=viewers,age=age,buffer_bytes=sum(len(f[1]) for f in st.fragments)+len(st.init or b''),buffer_fragments=len(st.fragments),input_age=None if st.last_input is None else round(now-st.last_input,2),status=st.status,transport=st.transport,errors=st.errors,input_bytes=st.input_bytes,http_bytes=st.http_bytes,pid=st.pid,healthy=st.status=='Live' and age is not None and age<15))
                    if st.pid: pids.append(st.pid)
            playback=archive.metrics() if archive else dict(playback_jobs=0,playback_cached=0,playback_pids=[],playback_streams=0,playback_exports=0,playback_queue_bytes=0,playback_detail=None)
            pids.extend(playback["playback_pids"])
            processes={}
            # Separate -o arguments work with BSD/macOS and GNU ps.
            # Individual fallback also handles a child exiting during sampling.
            def sample(ids):
                env=dict(os.environ, LC_ALL='C')
                try:
                    result=subprocess.run(['/bin/ps','-p',','.join(map(str,ids)),
                        '-o','pid=','-o','%cpu=','-o','rss='],
                        capture_output=True,text=True,timeout=2,env=env)
                    for line in result.stdout.splitlines():
                        try:
                            pid,cpu,rss=line.split()
                            processes[int(pid)]=(float(cpu),int(rss)*1024)
                        except ValueError:
                            continue
                except (OSError,subprocess.SubprocessError):
                    pass
            sample(pids)
            for pid in pids:
                if pid not in processes:
                    sample([pid])
            incoming=sum(r['input_bytes'] for r in rows); outgoing=sum(r['http_bytes'] for r in rows)
            archive_rx=playback.get('archive_rx_bytes',0); archive_tx=playback.get('archive_tx_bytes',0)
            elapsed=now-last_sample[0] if last_sample[0] is not None else 0
            rates=[round((v-old)*8/elapsed/1000,1) if elapsed else None for v,old in zip((incoming,outgoing,archive_rx,archive_tx),totals)]
            totals[:]=[incoming,outgoing,archive_rx,archive_tx]; last_sample[0]=now
            for key in list(clients):
                if now-clients[key]>15: del clients[key]
            ff=[processes[x] for x in pids[1:] if x in processes]; py=processes.get(pids[0]); cores=os.cpu_count() or 1
            result=dict(uptime=round(now-started),platform=platform.system(),cores=cores,python_cpu=round(py[0]/cores,2) if py else None,python_ram=py[1] if py else None,ffmpeg_cpu=round(sum(x[0] for x in ff)/cores,2) if len(ff)==len(pids)-1 else None,ffmpeg_ram=sum(x[1] for x in ff) if len(ff)==len(pids)-1 else None,rx_kbps=rates[0],tx_kbps=rates[1],rx_bytes=incoming,tx_bytes=outgoing,archive_rx_bytes=archive_rx,archive_tx_bytes=archive_tx,archive_rx_kbps=rates[2],archive_tx_kbps=rates[3],monitor_clients=len(clients),clients=len(pool.clients),workers=len(pool.workers),active=len(pids)-1,live_buffer_bytes=sum(r['buffer_bytes'] for r in rows),live_fragments=sum(r['buffer_fragments'] for r in rows),cameras=[r for r in rows if r['pid'] or r['viewers']])
            if platform.system()=='Linux':
                current={}; stamp=time.monotonic(); hz=os.sysconf('SC_CLK_TCK')
                for pid in set(pids):
                    try:
                        f=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
                        current[pid]=(int(f[19]),int(f[11])+int(f[12]))
                    except (OSError,ValueError,IndexError): pass
                old=previous.get('cpu'); previous['cpu']=(stamp,current)
                def interval(ids):
                    if not ids: return 0.0
                    if not old or stamp<=old[0]: return None
                    if any(i not in current or i not in old[1] or current[i][0]!=old[1][i][0] for i in ids): return None
                    return round(sum(max(0,current[i][1]-old[1][i][1]) for i in ids)/hz/(stamp-old[0])/cores*100,2)
                result.update(python_cpu=interval(pids[:1]),ffmpeg_cpu=interval(list(set(pids[1:]))),cpu_method='Intervall')
            else: result['cpu_method']='ps-Laufzeitmittel'
            result.update(playback_jobs=playback['playback_jobs'],playback_cached=playback['playback_cached'],version='1.5.0',mp4_streams=sum(bool(r['pid']) and r['transport']=='mp4' for r in rows),jpeg_streams=sum(bool(r['pid']) and r['transport']=='jpeg' for r in rows),sd_streams=sum(bool(r['pid']) and r['profile']=='sd' for r in rows),hd_streams=sum(bool(r['pid']) and r['profile']=='hd' for r in rows))
            result.update(eco_streams=sum(bool(r['pid']) and r['profile']=='eco' for r in rows),transcoded_streams=sum(bool(r['pid']) and r['transcoded'] for r in rows),live_errors=sum(r['errors'] for r in rows),playback_profile=playback.get('playback_profile'),playback_source_codec=playback.get('playback_source_codec'),playback_output_codec=playback.get('playback_output_codec'))
            pp=playback['playback_pids']
            result.update(playback_streams=playback['playback_streams'],playback_exports=playback['playback_exports'],
                          playback_queue_bytes=playback['playback_queue_bytes'],playback_detail=playback['playback_detail'],
                          playback_ram=sum(processes[i][1] for i in pp) if all(i in processes for i in pp) else None,
                          playback_cpu=(interval(pp) if platform.system()=='Linux' else round(sum(processes[i][0] for i in pp)/cores,2) if all(i in processes for i in pp) else None))
            result['camera_names']=[dict(channel=k,name=v) for k,v in pool.names.items()]
            def pss(pid):
                try:
                    for line in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines():
                        if line.startswith('Pss:'): return int(line.split()[1])*1024
                except (OSError,ValueError): pass
                return None
            def cg(*paths):
                for path in paths:
                    try: return int(Path(path).read_text().strip())
                    except (OSError,ValueError): pass
                return None
            ps=[pss(pid) for pid in pids]
            result.update(python_pss=ps[0],ffmpeg_pss=sum(ps[1:]) if all(x is not None for x in ps[1:]) else None,container_ram=cg('/sys/fs/cgroup/memory.current','/sys/fs/cgroup/memory/memory.usage_in_bytes'))
            cached[0]=result; return result

    from dcc_history import History
    history=History(metrics,lambda:pool.closed)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,body,typ='application/json',code=200,seq=None,done=None):
            self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body)))
            if seq is not None: self.send_header('X-Frame',str(seq))
            if done is not None:self.send_header('X-Done','1' if done else '0')
            self.send_header('X-Content-Type-Options','nosniff'); self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError): return
            if archive and self.path.startswith('/archive/stream/') and typ=='video/mp4':archive.record_tx(len(body))
            m=re.match(r'/(?:mp4|image)/(\d+)',self.path)
            if m and int(m[1]) in states:
                st=states[int(m[1])]
                with st.cv: st.http_bytes+=len(body)
        def authorized(self):
            if credential is None: return True
            try:
                cookie=SimpleCookie(self.headers.get('Cookie','')); token=cookie['dcc_session'].value
            except (KeyError, ValueError): return False
            with auth_lock:
                now=time.monotonic()
                if sessions.get(token,0)<now: return False
                sessions[token]=now+43200
                return True
        def login_page(self, failed=False):
            body=('<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DCC Anmeldung</title><style>body{background:#10151d;color:white;font:18px system-ui;max-width:360px;margin:12vh auto;padding:20px}input,button{box-sizing:border-box;width:100%;padding:12px;margin:8px 0;font:inherit}</style><h1>DVR Control Center</h1><p>Lokale Anmeldung</p>'+('Anmeldung fehlgeschlagen' if failed else '')+'<form method="post" action="/login"><label>Benutzername<input name="user" autocomplete="username" required></label><label>Passwort<input name="password" type="password" autocomplete="current-password" required></label><button>Anmelden</button></form></html>').encode()
            self.send(body,'text/html; charset=utf-8',403 if failed else 200)
        def do_POST(self):
            if self.path=='/login':
                if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): self.send_error(403); return
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=4096: raise ValueError()
                    q=parse_qs(self.rfile.read(n).decode()); supplied=b'Basic '+base64.b64encode((q['user'][0]+':'+q['password'][0]).encode())
                except (ValueError,KeyError): self.send_error(400); return
                if credential is not None and not hmac.compare_digest(supplied,credential):
                    time.sleep(0.5); self.login_page(True); return
                token=secrets.token_urlsafe(32)
                with auth_lock:
                    now=time.monotonic()
                    for k in list(sessions):
                        if sessions[k]<now: del sessions[k]
                    if len(sessions)>=256: del sessions[min(sessions,key=sessions.get)]
                    sessions[token]=now+43200
                self.send_response(303); self.send_header('Location','/'); self.send_header('Set-Cookie','dcc_session='+token+'; Path=/; HttpOnly; SameSite=Strict'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length','0'); self.end_headers(); return
            if not self.authorized(): self.send(b'{}',code=401); return
            if self.path in ('/configuration/time/preview','/configuration/time/apply'):
                self.time_post(); return
            if self.path in ('/history/reset','/history/config'):
                if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): self.send_error(403); return
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=1024: raise ValueError()
                    data=json.loads(self.rfile.read(n))
                    if self.path.endswith('/reset'):history.reset()
                    else:history.configure(data['interval'],data['hours'])
                except (ValueError,TypeError,KeyError):self.send_error(400);return
                self.send(b'{}');return
            if self.path.startswith('/archive/'):
                self.archive_post(); return
            if self.path=='/layout':
                if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): self.send_error(403); return
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=8192: raise ValueError()
                    layout=pool.layout.save(json.loads(self.rfile.read(n)))
                    with pool.lock:
                        pool.names.update({x['channel']:x['name'] for x in layout})
                        for st in states.values(): st.name=pool.names[st.channel]
                except (ValueError,TypeError,KeyError,OSError,AttributeError): self.send_error(400); return
                self.send(json.dumps(layout).encode()); return
            if self.path!='/release' or self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): self.send_error(403); return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=256: raise ValueError()
                token=json.loads(self.rfile.read(n))['client']
                if not re.fullmatch(r'[a-zA-Z0-9-]{8,64}',token): raise ValueError()
            except (ValueError,KeyError,TypeError): self.send_error(400); return
            pool.release(token); self.send(b'{}')
        def do_GET(self):
            path=self.path.split('?')[0]
            if not self.authorized():
                if path in ('/','/monitor','/settings','/configuration','/playback'): self.login_page()
                else: self.send(b'{}',code=401)
                return
            if path=='/': self.send(PAGE,'text/html; charset=utf-8'); return
            if path=='/playback': self.send(ARCHIVE_PAGE,'text/html; charset=utf-8'); return
            if path.startswith('/archive/'): self.archive_get(); return
            if path in ('/settings','/configuration'): self.send(SETTINGS,'text/html; charset=utf-8'); return
            if path in ('/configuration/time','/configuration/time/audit'):
                self.time_get(path); return
            if path=='/configuration/read':
                if archive is None or getattr(pool.args,'replay',None):
                    self.send(json.dumps(dict(error='Receiver-Diagnose im Offline-Betrieb nicht verfügbar')).encode(),code=503);return
                if not archive.device.acquire(False):
                    self.send(json.dumps(dict(error='Receiver beschäftigt (Aufzeichnung, Suche oder Export). Bitte später erneut versuchen.')).encode(),code=409);return
                code=200
                try:
                    result=receiver_report(pool.args,[ch+1 for ch in pool.names])
                except (OSError,ValueError,EOFError,ET.ParseError,KeyError) as e:
                    result=dict(error='Receiver-Abfrage fehlgeschlagen: '+type(e).__name__);code=502
                finally: archive.device.release()
                self.send(json.dumps(result,ensure_ascii=False).encode(),code=code)
                return
            if path=='/layout': self.send(json.dumps(pool.layout.read()).encode()); return
            if path=='/monitor': self.send(MONITOR,'text/html; charset=utf-8'); return
            if path=='/status':
                from urllib.parse import parse_qs, urlsplit
                q=parse_qs(urlsplit(self.path).query); token=q.get('client',[''])[0]
                if not re.fullmatch(r'[a-zA-Z0-9-]{8,64}',token): self.send_error(400); return
                try:
                    focus=q.get('focus',['grid'])[0]; focus=None if focus=='grid' else int(focus)
                    if focus is not None and focus not in pool.names: raise ValueError()
                except ValueError: self.send_error(400); return
                modes={ch:q.get('profile_'+str(ch),['hd' if focus==ch else 'sd'])[0] for ch in pool.names}
                if any(v not in ('hd','sd','eco') for v in modes.values()): self.send_error(400); return
                try:
                    visible=set(map(int,q['visible'][0].split(','))) if 'visible' in q else None
                    if visible is not None and not visible.issubset(pool.names): raise ValueError()
                except ValueError: self.send_error(400); return
                keys=pool.update(token,focus,modes,visible); rows=[]
                for ch in pool.names:
                    key=ch*3+('hd','sd','eco').index(modes[ch]); s=states[key]
                    with s.cv: rows.append(dict(key=key,needed=key in keys,channel=ch,name=s.name,status=s.status,age=None if s.last_frame is None else int(time.monotonic()-s.last_frame),desired=s.desired,active=s.active,codec=s.codec,resolution=s.resolution,rate=s.rate,transport=s.transport,transport_reason=s.transport_reason,generation=s.generation,output_bytes=s.output_bytes,profile=s.profile,mime=s.mime,output_resolution=s.output_resolution,transcoded=s.transcoded))
                self.send(json.dumps(rows).encode()); return
            if path in ('/history','/history.csv'):
                from urllib.parse import parse_qs,urlsplit
                try:hours=int(parse_qs(urlsplit(self.path).query).get('hours',['24'])[0])
                except (ValueError,TypeError):self.send_error(400);return
                try:
                    if path=='/history.csv':self.send(history.csv(hours),'text/csv; charset=utf-8')
                    else:self.send(json.dumps(history.data(hours)).encode())
                except ValueError:self.send_error(400)
                return
            if path=='/metrics':
                from urllib.parse import parse_qs,urlsplit
                token=parse_qs(urlsplit(self.path).query).get('monitor',[''])[0]
                with lock:
                    if re.fullmatch(r'[a-zA-Z0-9-]{8,64}',token): clients[token]=time.monotonic()
                    for k in list(clients):
                        if time.monotonic()-clients[k]>15: del clients[k]
                    count=len(clients)
                self.send(json.dumps(dict(history.latest or metrics(),monitor_clients=count)).encode()); return
            m=re.fullmatch(r'/mp4/(\d+)/(\d+)/(init|\d+)',path)
            if m and int(m[1]) in states:
                s=states[int(m[1])]
                with s.cv:
                    if int(m[2])!=s.generation: self.send(b'',code=409); return
                    if m[3]=='init': data=s.init; seq=s.fragments[-1][0]-1 if s.fragments else s.fragment_seq
                    else:
                        after=int(m[3]); data=None; seq=after
                        if s.fragments and after<s.fragments[0][0]-1: self.send(b'',code=409); return
                        for n,b in s.fragments:
                            if n>after: seq,data=n,b; break
                self.send(data or b'','video/mp4',200 if data else 204,seq=seq); return
            m=re.fullmatch(r'/image/(\d+)',path)
            if not m or int(m[1]) not in states: self.send_error(404); return
            s=states[int(m[1])]
            with s.cv: jpeg,seq=s.jpeg,s.seq
            if jpeg is None or self.path.endswith('?after='+str(seq)): self.send(b'',code=204); return
            self.send(jpeg,'image/jpeg',seq=seq)
        def time_error(self,e):
            code=e.status if isinstance(e,TimeError) else 502
            msg=str(e) if isinstance(e,TimeError) else 'Zeitkonfiguration nicht verfügbar: '+type(e).__name__
            self.send(json.dumps(dict(error=msg),ensure_ascii=False).encode(),code=code)
        def time_available(self):
            if time_config is None or archive is None or getattr(pool.args,'replay',None):
                raise TimeError('Receiver-Konfiguration im Offline-Betrieb nicht verfügbar.',503)
        def time_get(self,path):
            try:
                self.time_available()
                if path.endswith('/audit'):
                    self.send(json.dumps(time_config.audit.read(),ensure_ascii=False).encode()); return
                if not archive.device.acquire(False): raise TimeError('Receiver beschäftigt. Bitte später erneut lesen.',409)
                try: result=time_config.read()
                finally: archive.device.release()
                result.update(csrf=time_csrf,write_enabled=credential is not None)
                self.send(json.dumps(result,ensure_ascii=False).encode())
            except (TimeError,OSError,EOFError,ValueError,TypeError,KeyError,ET.ParseError,Rejected) as e:
                self.time_error(e)
        def time_post(self):
            try:
                self.time_available()
                if credential is None: raise TimeError('Schreiben erfordert DCC-Anmeldung.',403)
                if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')):
                    raise TimeError('Unzulässiger Ursprung.',403)
                if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
                    raise TimeError('JSON erforderlich.',400)
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise TimeError('Ungültige Anfrage.')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict) or not isinstance(data.get('csrf'),str) or not hmac.compare_digest(data.pop('csrf'),time_csrf):
                    raise TimeError('Ungültige Bestätigung.',403)
                owner=SimpleCookie(self.headers.get('Cookie',''))['dcc_session'].value
                apply=self.path.endswith('/apply')
                if apply and set(data)!= {'token','confirmed'}: raise TimeError('Ungültige Bestätigung.')
                if not archive.device.acquire(False): raise TimeError('Receiver beschäftigt (Wiedergabe, Suche oder Export).',409)
                guarded=False
                try:
                    if apply:
                        with archive.lock:
                            if any(j.state in ('capture','mux','compat') for j in archive.jobs.values()):
                                raise TimeError('Export läuft. Bitte erst beenden.',409)
                        with pool.lock:
                            if pool.configuring or any(keys for _,keys in pool.clients.values()) or any(w.is_alive() for w in pool.workers.values()):
                                raise TimeError('Alle Liveansichten schließen und ca. 30 Sekunden warten.',409)
                            pool.configuring=True; guarded=True
                        result=time_config.apply(owner,data['token'],data['confirmed'])
                        if result.get('write_attempted'):
                            with archive.lock: archive.cache.clear(); archive.months.clear()
                    else: result=time_config.preview(owner,data)
                finally:
                    if guarded:
                        with pool.lock: pool.configuring=False
                    archive.device.release()
                self.send(json.dumps(result,ensure_ascii=False).encode())
            except (TimeError,OSError,EOFError,ValueError,TypeError,KeyError,ET.ParseError,Rejected) as e:
                self.time_error(e)
        def archive_error(self,e):
            code=e.status if isinstance(e,ArchiveError) else 400 if isinstance(e,(ValueError,TypeError,KeyError)) else 502
            msg=str(e) if isinstance(e,ArchiveError) else 'Ungültige Anfrage oder Receiver-Antwort' if code==400 else 'Receiver-/Archivfehler: '+type(e).__name__
            self.send(json.dumps(dict(error=msg)).encode(),code=code)
        def archive_post(self):
            if archive is None: self.send(b'{}',code=503); return
            if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): self.send(b'{}',code=403); return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise ValueError()
                data=json.loads(self.rfile.read(n))
                if self.path.startswith('/archive/stream/'):
                    if not isinstance(data,dict) or data.get('csrf')!=stream_csrf: self.send(b'{}',code=403);return
                    action=self.path.rsplit('/',1)[1]
                    if action=='start':result=archive.stream_start(data)
                    elif action in ('stop','pause','resume','speed'):
                        j=archive.stream_get(data['id'])
                        if action=='stop':j.stop();result=j.status()
                        elif action=='pause':j.pause();result=j.status()
                        elif action=='speed':j.set_speed(data['speed']);result=j.status()
                        else:
                            can=j.resume();result=dict(j.status(),can_resume=can)
                    else:self.send(b'{}',code=404);return
                elif self.path=='/archive/start': result=archive.start(data)
                elif self.path=='/archive/cancel': result=archive.cancel_job(data['id'])
                elif self.path=='/archive/compat': result=archive.compatibility(data['id'])
                else: self.send(b'{}',code=404); return
                self.send(json.dumps(result).encode())
            except Exception as e: self.archive_error(e)
        def archive_get(self,head=False):
            from urllib.parse import urlsplit,parse_qs
            if archive is None: self.send(b'{}',code=503); return
            url=urlsplit(self.path); q=parse_qs(url.query)
            try:
                m=re.fullmatch(r'/archive/media/([A-Za-z0-9_-]{20,64})/(original|compat)',url.path)
                if m:
                    with archive.open_media(*m.groups()) as f:
                        size=os.fstat(f.fileno()).st_size
                        try: start,end,code=safe_range(self.headers.get('Range'),size)
                        except ValueError:
                            self.send_response(416); self.send_header('Content-Range','bytes */'+str(size)); self.send_header('Content-Length','0'); self.end_headers(); return
                        self.send_response(code); self.send_header('Content-Type','video/mp4')
                        self.send_header('Accept-Ranges','bytes'); self.send_header('Cache-Control','private, no-store'); self.send_header('X-Content-Type-Options','nosniff')
                        self.send_header('Content-Length',str(end-start+1))
                        if code==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                        if q.get('download')==['1']: self.send_header('Content-Disposition','attachment; filename="DCC_Aufzeichnung.mp4"')
                        self.end_headers()
                        if not head:
                            f.seek(start); left=end-start+1
                            while left:
                                chunk=f.read(min(65536,left))
                                if not chunk: break
                                self.wfile.write(chunk); left-=len(chunk); archive.record_tx(len(chunk))
                    return
                if head: self.send_error(404); return
                if url.path=='/archive/stream/config':
                    rows=pool.layout.read()
                    result=dict(channels=[x['channel'] for x in rows],names={x['channel']:x['name'] for x in rows},channel=rows[0]['channel'],fps=None,offline=False,csrf=stream_csrf)
                elif url.path in ('/archive/stream/status','/archive/stream/init','/archive/stream/fragment'):
                    j=archive.stream_get(q['id'][0])
                    if url.path.endswith('/status'):result=j.status()
                    elif url.path.endswith('/init'):
                        with j.queue.cv:data=j.queue.init
                        self.send(data or b'','video/mp4',200 if data else 204);return
                    else:
                        seq=int(q['seq'][0])
                        if seq<0:raise ValueError()
                        data,done=j.queue.get(seq)
                        self.send(data or b'','video/mp4',200 if data else 204,done=done);return
                elif url.path=='/archive/month': result=archive.month(q['date'][0],q.get('refresh')==['1'])
                elif url.path=='/archive/day': result=archive.day(int(q['channel'][0]),q['date'][0],q.get('refresh')==['1'])
                elif url.path=='/archive/status': result=archive.status(q['id'][0])
                else: self.send(b'{}',code=404); return
                self.send(json.dumps(result).encode())
            except (BrokenPipeError,ConnectionResetError): return
            except Exception as e: self.archive_error(e)
        def do_HEAD(self):
            if not self.authorized(): self.send_response(401); self.end_headers(); return
            if self.path.startswith('/archive/media/'): self.archive_get(head=True)
            else: self.send_error(404)
    return Handler

def jpeg_decoder(state, codec):
    proc=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-threads','2','-f',codec,'-probesize','32768','-analyzeduration','1000000','-i','pipe:0','-an','-c:v','mjpeg','-q:v','3','-threads','1','-f','image2pipe','pipe:1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def read():
        buf=bytearray()
        while True:
            chunk=proc.stdout.read1(65536)
            if not chunk: break
            buf.extend(chunk)
            while True:
                start=buf.find(b'\xff\xd8'); end=buf.find(b'\xff\xd9',start+2) if start>=0 else -1
                if end<0: break
                state.publish(bytes(buf[start:end+2])); del buf[:end+2]
            if len(buf)>8*1024*1024: buf.clear()
    t=threading.Thread(target=read,daemon=True); t.start(); return proc,t

def decoder(state, codec, width, height, fps):
    with state.cv:
        state.generation+=1; state.init=None; state.mime=None; state.fragments.clear(); state.fragment_seq=0
        mode=state.transport
    if mode=='jpeg': return jpeg_decoder(state,codec,h[6],h[7],fps)
    from dcc_quality import video_args
    from dcc_stream import BoundedQueue
    params=video_args(state.profile,codec,width,height,fps,live=True)
    state.transcoded='libx264' in params
    proc=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-f',codec,'-framerate',str(fps),'-i','pipe:0','-an',*params,'-tag:v','avc1','-movflags','+empty_moov+default_base_moof+frag_keyframe','-flush_packets','1','-f','mp4','pipe:1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def read():
        init=bytearray(); pending=bytearray()
        try:
            while True:
                head=proc.stdout.read(8)
                if not head: break
                if len(head)!=8: raise EOFError('MP4 header')
                size,kind=struct.unpack('>I4s',head)
                if not 8<=size<=32*1024*1024: raise ValueError('MP4 box size')
                body=proc.stdout.read(size-8)
                if len(body)!=size-8: raise EOFError('MP4 box')
                box=head+body
                if kind in (b'ftyp',b'moov'):
                    init.extend(box)
                    if kind==b'moov':
                        with state.cv:
                            q=BoundedQueue(state.stop);q.set_init(bytes(init),'h264')
                            state.init=q.init;state.mime=q.mime;state.output_resolution=f'{q.width} × {q.height}'
                elif kind==b'moof': pending=bytearray(box)
                elif kind==b'mdat' and pending:
                    pending.extend(box)
                    with state.cv:
                        state.mp4_failures=0; state.fragment_seq+=1; state.fragments.append((state.fragment_seq,bytes(pending))); state.output_bytes+=len(pending); state.seq+=1; state.last_frame=time.monotonic(); state.status='Live'
                    pending.clear()
        except (OSError,ValueError,EOFError) as e: print('MP4:',e,flush=True)
    t=threading.Thread(target=read,daemon=True); t.start(); return proc,t

def live_chunks(control, media, state, sid):
    buf=bytearray()
    last_media=time.monotonic()
    while not state.stop.is_set() and not state.changed.is_set():
        with state.cv:
            if state.transport=='jpeg' and state.retry_at and time.monotonic()>=state.retry_at:
                state.transport='mp4'; state.transport_reason='Automatischer MP4-Neuversuch'; state.retry_at=0; state.changed.set(); return
        if time.monotonic()-last_media>15: raise TimeoutError("Medien: 15 s ohne Daten")
        ready,_,_=select.select([control,media],[],[],1)
        for peer in ready:
            label='Medien' if peer is media else 'Steuerung'
            try: data=peer.recv(65536)
            except OSError as e: raise OSError(f'{label}: {type(e).__name__} (errno={e.errno})') from e
            if not data: raise EOFError(label+': Receiver hat Verbindung beendet')
            if peer is media:
                last_media=time.monotonic(); yield data
            else:
                buf.extend(data)
                while len(buf)>=32:
                    h=HEADER.unpack_from(buf)
                    if h[0]!=MAGIC or h[7]>2_000_000: raise ValueError('Steuerheader ungueltig')
                    if len(buf)<32+h[7]: break
                    acknowledge(control,h,sid)
                    del buf[:32+h[7]]

def feed(args,state,chunks,index):
    proc=reader=None; start=time.monotonic(); total=0; initial=state.seq
    try:
        import itertools, statistics
        source=iter(frames(chunks)); prime=[]
        for item in source:
            prime.append(item)
            if len(prime)>=6 or sum(len(x[1]) for x in prime)>=2*1024*1024 or state.stop.is_set():break
        stamps=[x[0][8]*1000000+x[0][9] for x in prime]
        steps=[b-a for a,b in zip(stamps,stamps[1:]) if 0<b-a<=1000000]
        fps=5
        if steps:
            measured=1000000/statistics.median(steps)
            if 1<=measured<=60:fps=min((1,2,3,5,6,8,10,12,15,20,24,25,30,50,60),key=lambda f:abs(f-measured))
        for h,frame in itertools.chain(prime,source):
            if state.stop.is_set() or state.changed.is_set(): break
            codec={1:'h264',2:'hevc'}.get(h[4])
            if codec is None: raise ValueError('Unbekannte Codec-Kennung')
            if proc is None:
                proc,reader=decoder(state,codec,h[6],h[7],fps)
                with state.cv: state.pid=proc.pid; state.active=index; state.codec=codec; state.resolution=f'{h[6]} × {h[7]}'
                print(f'Kamera {state.channel+1}: Stream {index}, {codec}, {state.resolution}',flush=True)
            elif codec!=state.codec: raise ValueError('Codecwechsel im Stream')
            total+=len(frame)+44
            with state.cv: state.last_input=time.monotonic(); state.input_bytes+=len(frame)+44; state.rate=round(total*8/max(.1,time.monotonic()-start)/1000)
            if proc.poll() is not None: raise OSError('Decoder beendet')
            proc.stdin.write(frame); proc.stdin.flush()
            if not args.replay and time.monotonic()-start>15 and (state.seq==initial or time.monotonic()-state.last_frame>15): raise TimeoutError('Keine neuen Decoderbilder')
    finally:
        if proc:
            try: proc.stdin.close()
            except OSError: pass
            try: proc.wait(timeout=4)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            reader.join(timeout=2)
            if proc.stdout:proc.stdout.close()
            with state.cv: state.pid=None; state.active=None

def run_once(args,state,index):
    if args.replay:
        def chunks():
            with open(args.replay,'rb') as f:
                while not state.stop.is_set():
                    b=f.read(4096)
                    if not b: break
                    yield b
        feed(args,state,chunks(),index); return
    with socket.create_connection((args.host,PORT),timeout=5) as control:
        keepalive(control); control.sendall(packet(args.user,args.password)); code,body=reply(control,100,0)
        if code: raise PermissionError('Login abgelehnt: '+str(code))
        sid=session(body); port=media_port(body)
        if port is None: raise ValueError('data_port fehlt')
        for seq,cmd,mask in [(1,1100,0),(2,1107,0),(3,1108,1<<state.channel)]:
            control.sendall(query_packet(sid,seq,cmd,mask)); code,body=reply(control,cmd,seq,sid)
            if code: raise ValueError('Abfrage abgelehnt: '+str(cmd))
        with socket.create_connection((args.host,port),timeout=8) as media:
            keepalive(media); msid=media_session(media); control.sendall(open_packet(sid,4,msid,index,state.channel)); code,_=reply(control,200,4,sid)
            if code: raise ValueError('Stream abgelehnt: '+str(code))
            feed(args,state,live_chunks(control,media,state,sid),index)

def run_live(args,state):
    while not state.stop.is_set():
        with state.cv:
            state.changed.clear(); index=1-state.desired if state.fallback else state.desired
        state.update('Verbinde / wechsle Stream '+str(index))
        try: run_once(args,state,index)
        except PermissionError: state.update('Login abgelehnt'); return
        except (OSError,ValueError,EOFError,KeyError,ET.ParseError) as e:
            if not state.stop.is_set() and not state.changed.is_set():
                print(f'Kamera {state.channel+1}: {type(e).__name__}: {e}',flush=True)
                with state.cv: 
                    state.errors+=1
                    if getattr(state,'fixed',False):
                        state.transport_reason='Wiederverbindung: '+type(e).__name__
                    elif state.transport=='mp4':
                        state.mp4_failures+=1
                        state.transport_reason=f'MP4-Neuversuch {state.mp4_failures}/3: {type(e).__name__}'
                        if state.mp4_failures>=3:
                            state.transport='jpeg'; state.transport_reason='Server: '+str(e)[:80]; state.retry_at=time.monotonic()+30; state.mp4_failures=0
                    else: state.fallback=not state.fallback
        if args.replay or state.stop.is_set(): break
        if not state.changed.is_set():
            state.update('Wiederverbindung / Ersatzstream'); state.changed.wait(3)
    state.update('Beendet')

def main():
    p=argparse.ArgumentParser(description='DVR Webplayer 1.5.0'); p.add_argument('--jpeg',action='store_true'); p.add_argument('--host',default=HOST); p.add_argument('--port',type=int,default=8080); p.add_argument('--replay',type=Path); p.add_argument('--self-test',type=Path,metavar='BIN'); p.add_argument("--channels",default="1,2,3,4"); p.add_argument("--names",default="Kamera 1,Kamera 2,Kamera 3,Kamera 4"); p.add_argument("--width",type=int,default=960); p.add_argument("--fps",type=int,default=8); p.add_argument('--listen',default='127.0.0.1',help='Lokale Bind-Adresse; LAN erfordert Web-Passwort'); p.add_argument('--web-user',default='viewer'); p.add_argument('--ha-options',type=Path); args=p.parse_args()
    config=None
    if args.ha_options:
        try:
            config=json.loads(args.ha_options.read_text())
            args.host=str(ipaddress.IPv4Address(config['dvr_host']))
            args.listen='0.0.0.0'
            args.web_user=config['web_user']; args.channels=config['channels']; args.names=config['names']
            args.width=int(config['jpeg_width']); args.fps=int(config['jpeg_fps'])
            if not config['dvr_user'] or not config['dvr_password']: raise ValueError()
            packet(config['dvr_user'],config['dvr_password'])
        except (OSError,ValueError,KeyError,TypeError): p.error('Ungueltige App-Konfiguration: DVR-IP, Zugangsdaten und Optionen pruefen')
    try: bind=ipaddress.IPv4Address(args.listen)
    except ValueError: p.error('--listen erwartet IPv4-Adresse')
    credential=None
    if not bind.is_loopback and not args.self_test:
        if ':' in args.web_user or not args.web_user: p.error('Web-Benutzer ungueltig')
        pw=config['web_password'] if config is not None else getpass.getpass('Separates Web-Passwort (mind. 12 Zeichen): ')
        if len(pw)<12: p.error('Web-Passwort zu kurz')
        credential=b'Basic '+base64.b64encode((args.web_user+':'+pw).encode())
        print('WARNUNG: HTTP ohne TLS; nur im vertrauenswuerdigen LAN verwenden, keine Portfreigabe.')
    try: channels=list(dict.fromkeys(int(x)-1 for x in args.channels.split(",")))
    except ValueError: p.error("Ungueltige Kanaele")
    if not channels or any(c<0 or c>7 for c in channels) or not 160<=args.width<=1920 or args.width%2 or not 1<=args.fps<=25: p.error("Kanaele 1–8, gerade Breite 160–1920, FPS 1–25")
    if not shutil.which('ffmpeg'): p.error('FFmpeg fehlt. Installation: brew install ffmpeg')
    if args.self_test:
        data=args.self_test.read_bytes(); state=State(); args.replay=args.self_test
        state.transport='jpeg' if args.jpeg else 'mp4'
        feed(args,state,(data[i:i+137] for i in range(0,len(data),137)),0)
        print('Ausgabeeinheiten:',state.seq,'Codec:',state.codec,'Auflösung:',state.resolution); return 0 if state.seq else 1
    if not args.replay:
        if config is not None: args.user=config['dvr_user']; args.password=config['dvr_password']
        else: args.user=input('Benutzername [admin]: ').strip() or 'admin'; args.password=getpass.getpass('Receiver-Passwort: ')
    names=args.names.split(',')
    pool=StreamPool(args,{c:names[i].strip() if i<len(names) and names[i].strip() else f'Kamera {c+1}' for i,c in enumerate(channels)})
    pool.layout=Layout(pool.names, args.ha_options.parent/'dcc_layout.json' if args.ha_options else Path.home()/'.dcc_layout.json')
    pool.names.update({x['channel']:x['name'] for x in pool.layout.read()})
    for st in pool.states.values(): st.name=pool.names[st.channel]
    archive=Archive(args,pool.names)
    server=ThreadingHTTPServer((args.listen,args.port),handler(pool,credential,archive))
    print(f'Browser: http://{args.listen}:{args.port} | Ctrl+C beendet',flush=True)
    def terminate(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,terminate)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        archive.close()
        pool.close()
        print('Webplayer beendet.',flush=True)
    return 0

if __name__=='__main__': sys.exit(main())
