#!/usr/bin/env python3
"""DCC Konfiguration Diagnose V2 – nur Leseabfragen. Python-Standardbibliothek."""
import argparse
import datetime as dt
import getpass
import json
import re
import socket
import struct
import time
import xml.etree.ElementTree as ET

H = struct.Struct('<8I')
MAGIC = 0x55AA5A5A
DEVICE = frozenset('board_name soft_base_ver soft_main_ver soft_build_date hard_ver hard_build_date analog_ch_cnt digital_ch_cnt spot_cnt audio_enc_cnt voice_cnt alarm_in_cnt alarm_out_cnt enc_resolution enc_analog enc_analog_digital enc_digital is_support_lock_camera net_capability ad_ch_res_type merge_capability'.split())
DISK = frozenset('disk_cnt total_size free_size write_state disk_type'.split())
PROFILE = re.compile(r'^stream(?:_cnt|\d+_(?:stream_index|stream_type|video_width|video_height|support_size|cnt|index\d+|type\d+|width\d+|height\d+))$')
SECRET = re.compile(r'pass|secret|token|key|login|user|serial|mac|address|ip_addr|socket|session', re.I)

# Read commands identified independently in the original client's getter calls.
GLOBAL = {1100:'dev_info',1107:'stream',1000:'dev_cfg',1002:'dst_cfg',1004:'ntp_cfg',1006:'disk_cfg'}
CHANNEL = {1108:'stream_ch',1010:'ch_basic_cfg',1014:'rec_schdl_cfg',1016:'rec_qlty_cfg'}
FIELDS = {
    1000: frozenset(),
    1002: frozenset('dst_enable adjust_time_len_s begin_month begin_week_index begin_week_day begin_hour begin_minute begin_second end_month end_week_index end_week_day end_hour end_minute end_second'.split()),
    1004: frozenset('tz_minute tz_hour interval ntp_enable'.split()),
    1006: frozenset('overwrite'.split()),
    1010: frozenset('ch_cnt motion_en sensitivity bright brightness contrast saturation sharpness'.split()),
    1014: frozenset('ch_cnt stream_type delay_time pre_time'.split()),
    1016: frozenset('ch_cnt stream_type stream_index bitrate resolution framerate evetn_bitrate evetn_resolution evetn_framerate event_bitrate event_resolution event_framerate'.split()),
}
NUMERIC = re.compile(r'^[0-9a-fA-FxX,;:_ /+.-]+$')

def payload(user, password):
    if any(len(v.encode('utf8')) > 31 or any(ord(c)<32 for c in v) for v in (user,password)):
        raise ValueError('Zugangsdaten zu lang oder ungueltig')
    root=ET.Element('Message',Version='1')
    ET.SubElement(ET.SubElement(root,'Header'),'login_request',username=user,password=password)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root,encoding='utf-8')+b'\0'

def send(sock,seq,cmd,sid=0,mask=0,body=b'',typ=0):
    if cmd not in (100,801) and cmd not in GLOBAL and cmd not in CHANNEL:
        raise ValueError('Befehl nicht freigegeben')
    if cmd==801 and (typ!=1 or body or mask):
        raise ValueError('Nur Keepalive-Antwort erlaubt')
    if (cmd in GLOBAL or cmd in CHANNEL) and (typ!=0 or body or (cmd in GLOBAL and mask!=0) or (cmd in CHANNEL and mask not in (1,2,4,8,16,32,64,128))):
        raise ValueError('Nur bekannte Leseabfrage erlaubt')
    sock.sendall(H.pack(MAGIC,seq,cmd,typ,sid,mask,0,len(body))+body)

def read(sock,n,deadline):
    out=bytearray()
    while len(out)<n:
        remaining=deadline-time.monotonic()
        if remaining<=0: raise TimeoutError('Antwortfrist abgelaufen')
        sock.settimeout(remaining)
        part=sock.recv(n-len(out))
        if not part: raise EOFError('Verbindung geschlossen')
        out.extend(part)
    return bytes(out)

def reply(sock,seq,cmd,sid=0):
    deadline=time.monotonic()+8
    for _ in range(64):
        h=H.unpack(read(sock,H.size,deadline))
        if h[0]!=MAGIC or h[7]>2_000_000:raise ValueError('Ungueltiger Header')
        body=read(sock,h[7],deadline)
        if (h[1],h[2],h[3])==(seq,cmd,1):return h[6],body
        if h[2]==801 and h[3]==0:send(sock,h[1],801,sid,typ=1)
    raise TimeoutError('Keine passende Antwort')

def parse_xml(body):
    if b'<!DOCTYPE' in body.upper() or b'<!ENTITY' in body.upper():
        raise ValueError('XML-Deklaration nicht zugelassen')
    return ET.fromstring(body.rstrip(b'\0'))

def inventory(cmd,status,body,channel=None):
    item=dict(command=cmd,channel=channel,expected_tag=GLOBAL.get(cmd,CHANNEL.get(cmd)),status=status,payload_bytes=len(body),elements=[],expected_tag_found=False)
    if status or not body:return item
    try:root=parse_xml(body)
    except (ValueError,ET.ParseError):
        item['note']='Keine lesbare XML-Antwort; Rohdaten nicht exportiert'
        return item
    item['expected_tag_found']=any(n.tag==item['expected_tag'] for n in root.iter())
    for node in list(root.iter())[:1000]:
        tag=node.tag
        # only known, non-sensitive fields are copied. Other values and all free text omitted.
        vals={}
        for key,val in node.attrib.items():
            safe=(cmd==1100 and ((tag=='dev_info' and key in DEVICE) or (re.fullmatch(r'disk\d*',tag) and key in DISK))) or (cmd in (1107,1108) and tag in ('stream','stream_ch') and (key=='ch_cnt' or PROFILE.fullmatch(key)))
            if cmd in FIELDS:
                allowed=(key in FIELDS[cmd] or (cmd==1014 and re.fullmatch(r'week_day\d+',key)) or (cmd==1010 and re.fullmatch(r'row\d+',key)))
                safe=allowed and len(val)<=1024 and bool(NUMERIC.fullmatch(val))
            if safe and not SECRET.search(key) and len(val)<=1024:vals[key]=val
            if cmd==1004 and tag=='ntp_cfg' and key=='ntp_srv':vals['ntp_srv_configured']=bool(val.strip())
        item['elements'].append(dict(tag=tag,attributes=list(node.attrib),values=vals))
    return item

def collect(sock,user,password,channels):
    send(sock,0,100,body=payload(user,password))
    status,b=reply(sock,0,100)
    if status:raise PermissionError('Login abgelehnt: '+str(status))
    node=parse_xml(b).find('Header/login_reply')
    if node is None:raise ValueError('Login-Antwort fehlt')
    sid=int(node.attrib['login_id'])
    if not 0<=sid<=0xffffffff:raise ValueError('Sitzungskennung ungueltig')
    # Never export login reply, credentials, device address or session ID.
    report=dict(version='2.0',created_local=dt.datetime.now().astimezone().isoformat(),commands=[],complete=False,transport_complete=False,read_only=True)
    for seq,(cmd,mask,ch) in enumerate([(cmd,0,None) for cmd in GLOBAL]+[(cmd,1<<(c-1),c) for c in channels for cmd in CHANNEL],1):
        try:
            send(sock,seq,cmd,sid,mask)
            status,b=reply(sock,seq,cmd,sid)
            report['commands'].append(inventory(cmd,status,b,ch))
        except (OSError,ValueError,EOFError,ET.ParseError) as e:
            report['commands'].append(dict(command=cmd,channel=ch,error=type(e).__name__))
            return report
    report['transport_complete']=True
    report['complete']=all(x.get('status')==0 and x.get('expected_tag_found') for x in report['commands'])
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default='192.0.2.10');p.add_argument('--user',default='admin')
    p.add_argument('--channels',default='1,2,3,4',help='Bekannte Kameranummern, kommasepariert')
    a=p.parse_args()
    try:channels=list(dict.fromkeys(int(n) for n in a.channels.split(',')))
    except ValueError:p.error('Kanalnummern muessen ganzzahlig sein')
    if not channels or any(c<1 or c>8 for c in channels):p.error('Kanalnummern: 1 bis 8')
    password=getpass.getpass('Receiver-Passwort: ')
    try:
        with socket.create_connection((a.host,6001),timeout=8) as sock:
            report=collect(sock,a.user,password,channels)
    except (OSError,ValueError,EOFError,ET.ParseError,KeyError) as e:
        print(json.dumps(dict(version='2.0',complete=False,error=type(e).__name__),indent=2))
        return 1
    print(json.dumps(report,indent=2,ensure_ascii=False))
    return 0 if report['complete'] else 2

if __name__=='__main__':raise SystemExit(main())
