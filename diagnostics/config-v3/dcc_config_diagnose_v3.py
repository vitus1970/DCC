#!/usr/bin/env python3
"""DCC Konfiguration Diagnose V3 – nur Leseabfragen. Python-Standardbibliothek."""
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
    1000: frozenset('year month day hour minute second time_format video_standard'.split()),
    1002: frozenset('dst_enable adjust_time_len_s begin_month begin_week_index begin_week_day begin_hour begin_minute begin_second end_month end_week_index end_week_day end_hour end_minute end_second'.split()),
    1004: frozenset('tz_minute tz_hour interval ntp_enable'.split()),
    1006: frozenset('overwrite'.split()),
    1010: frozenset('ch_cnt motion_en sensitivity bright brightness contrast saturation sharpness channel hue record_mask alarm_out_mask live buzzer mail email mosaic_cnt'.split()),
    1014: frozenset('ch_cnt channel stream_type delay_time pre_time'.split()),
    1016: frozenset('ch_cnt channel stream_type stream_index bitrate resolution framerate evetn_bitrate evetn_resolution evetn_framerate event_bitrate event_resolution event_framerate'.split()),
}
STATUS_CMD = 1101
STATUS_FIELDS = frozenset('ch_cnt channel is_motion is_videolost record_kpbs record_fps record_resolution record_type is_recording'.split())
NUMERIC = re.compile(r'[+-]?[0-9]+')
GRID = re.compile(r'[0-9]+(?:,[0-9]+)*,?')

def scope(cmd, tag):
    if cmd in (1000,1002,1004,1006):return tag==GLOBAL[cmd]
    if cmd==1010:return tag in ('ch_basic_cfg','color','vl','motion','mosaic') or bool(re.fullmatch(r'cfg[0-9]+',tag))
    if cmd in (1014,1016):return tag==CHANNEL[cmd] or bool(re.fullmatch(r'cfg[0-9]+',tag))
    return False

def payload(user, password):
    if any(len(v.encode('utf8')) > 31 or any(ord(c)<32 for c in v) for v in (user,password)):
        raise ValueError('Zugangsdaten zu lang oder ungueltig')
    root=ET.Element('Message',Version='1')
    ET.SubElement(ET.SubElement(root,'Header'),'login_request',username=user,password=password)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root,encoding='utf-8')+b'\0'

def send(sock,seq,cmd,sid=0,mask=0,body=b'',typ=0):
    if cmd not in (100,801,STATUS_CMD) and cmd not in GLOBAL and cmd not in CHANNEL:
        raise ValueError('Befehl nicht freigegeben')
    if cmd==801 and (typ!=1 or body or mask):
        raise ValueError('Nur Keepalive-Antwort erlaubt')
    if (cmd in GLOBAL or cmd in CHANNEL) and (typ!=0 or body or (cmd in GLOBAL and mask!=0) or (cmd in CHANNEL and mask not in (1,2,4,8,16,32,64,128))):
        raise ValueError('Nur bekannte Leseabfrage erlaubt')
    if cmd==STATUS_CMD and (typ!=0 or body or mask not in (1,3,7,15,31,63,127,255)):
        raise ValueError('Nur zusammenhaengende Statusmaske erlaubt')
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
    item=dict(command=cmd,channel=channel,expected_tag=GLOBAL.get(cmd,CHANNEL.get(cmd,'channel_info' if cmd==STATUS_CMD else None)),status=status,payload_bytes=len(body),elements=[],expected_tag_found=False)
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
            if cmd in FIELDS and scope(cmd,tag):
                allowed=(key in FIELDS[cmd] or (cmd==1014 and re.fullmatch(r'week_day\d+',key)) or (cmd==1010 and re.fullmatch(r'row\d+',key)))
                pattern=GRID if re.fullmatch(r'(?:week_day|row)[0-9]+',key) else NUMERIC
                safe=allowed and len(val)<=1024 and bool(pattern.fullmatch(val))
                if key in ('mail','email'):safe=safe and val in ('0','1')
            if cmd==STATUS_CMD and (tag=='channel_info' or re.fullmatch(r'info[0-9]+',tag)):
                safe=key in STATUS_FIELDS and bool(NUMERIC.fullmatch(val))
            if safe and not SECRET.search(key) and len(val)<=1024:vals[key]=val
            if cmd==1004 and tag=='ntp_cfg' and key=='ntp_srv':vals['ntp_srv_configured']=bool(val.strip())
        item['elements'].append(dict(tag=tag,attributes=list(node.attrib),values=vals))
    return item

def clock_sample(item, before, after, elapsed):
    local=(before+(after-before)/2).astimezone()
    result=dict(local_reference=local.isoformat(),rtt_ms=round(elapsed*1000,1),
                receiver_wall_time=None,offset_seconds=None)
    try:
        vals=next(e['values'] for e in item['elements'] if e['tag']=='dev_cfg')
        receiver=dt.datetime(*(int(vals[k]) for k in ('year','month','day','hour','minute','second')))
        if abs((after-before).total_seconds()-elapsed)>0.5:
            raise ValueError('Lokale Uhr sprang waehrend der Abfrage')
        result.update(receiver_wall_time=receiver.isoformat(),offset_seconds=round((receiver-local.replace(tzinfo=None)).total_seconds(),1))
    except (KeyError,ValueError,TypeError,StopIteration,OverflowError):
        result['note']='Keine belastbare Kalenderzeit/Referenz; keine Umrechnung geraten'
    return result

def status_mask(report,channels):
    for item in report['commands']:
        if item['command']==1100:
            for e in item.get('elements',[]):
                if e['tag']=='dev_info':
                    try:
                        a,d=(int(e['values'][k]) for k in ('analog_ch_cnt','digital_ch_cnt'))
                        if a>=0 and d>=0 and 1<=a+d<=8:return (1<<(a+d))-1,'device_channel_count'
                    except (KeyError,ValueError):pass
    return (1<<max(channels))-1,'highest_requested_channel'

def collect(sock,user,password,channels):
    if not channels or any(c not in range(1,9) for c in channels):raise ValueError('Kanalnummern: 1 bis 8')
    send(sock,0,100,body=payload(user,password))
    status,b=reply(sock,0,100)
    if status:raise PermissionError('Login abgelehnt: '+str(status))
    node=parse_xml(b).find('Header/login_reply')
    if node is None:raise ValueError('Login-Antwort fehlt')
    sid=int(node.attrib['login_id'])
    if not 0<=sid<=0xffffffff:raise ValueError('Sitzungskennung ungueltig')
    report=dict(version='3.0',created_local=dt.datetime.now().astimezone().isoformat(),
                commands=[],complete=False,core_complete=False,transport_complete=False,
                read_only=True,clock_samples=[],status_probe='not_attempted')
    queries=[(cmd,0,None) for cmd in GLOBAL]+[(cmd,1<<(c-1),c) for c in channels for cmd in CHANNEL]+[(1000,0,None),(STATUS_CMD,None,None)]
    for seq,(cmd,mask,ch) in enumerate(queries,1):
        if cmd==STATUS_CMD:
            report['core_complete']=all(x.get('status')==0 and x.get('expected_tag_found') for x in report['commands'])
            mask,report['status_mask_source']=status_mask(report,channels)
            report['status_probe']='attempted'
        try:
            before=dt.datetime.now(dt.timezone.utc); t=time.monotonic()
            send(sock,seq,cmd,sid,mask)
            status,b=reply(sock,seq,cmd,sid)
            elapsed=time.monotonic()-t; after=dt.datetime.now(dt.timezone.utc)
            item=inventory(cmd,status,b,ch)
            item.update(sequence=seq,channel_mask=mask,rtt_ms=round(elapsed*1000,1))
            report['commands'].append(item)
            if cmd==1000:
                sample=clock_sample(item,before,after,elapsed)
                sample['sequence']=seq
                report['clock_samples'].append(sample)
            if cmd==STATUS_CMD:
                report['status_probe']='received' if status==0 and item['expected_tag_found'] else 'unsupported_or_unexpected'
        except (OSError,ValueError,EOFError,ET.ParseError) as e:
            report['commands'].append(dict(command=cmd,channel=ch,sequence=seq,channel_mask=mask,error=type(e).__name__))
            if cmd==STATUS_CMD:report['status_probe']='transport_error'
            return report
    report['transport_complete']=True
    report['complete']=report['core_complete'] and report['status_probe']=='received'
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
        print(json.dumps(dict(version='3.0',complete=False,error=type(e).__name__),indent=2))
        return 1
    print(json.dumps(report,indent=2,ensure_ascii=False))
    return 0 if report['complete'] else 2

if __name__=='__main__':raise SystemExit(main())
