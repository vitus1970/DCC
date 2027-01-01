#!/usr/bin/env python3
"""DCC Schreibdiagnose V4.0: Aufnahmeplan eines Kanals identisch zurückschreiben."""
import argparse
import getpass
import json
import re
import socket
import struct
import sys
import time
import xml.etree.ElementTree as ET

H = struct.Struct('<8I')
MAGIC = 0x55AA5A5A
DAYS = tuple('week_day'+str(i) for i in range(7))
FIELDS = ('channel', *DAYS, 'pre_time', 'delay_time', 'stream_type')
READ = {1100:'dev_info', 1010:'ch_basic_cfg', 1014:'rec_schdl_cfg', 1016:'rec_qlty_cfg'}


class Rejected(Exception):
    def __init__(self, status):
        self.status = status


def pack_xml(tag, attrs, child=None):
    root = ET.Element('Message', Version='1')
    el = ET.SubElement(ET.SubElement(root, 'Header'), tag, attrs)
    if child is not None:
        ET.SubElement(el, 'cfg1', child)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root, encoding='utf-8')+b'\0'


def parse(body, tag):
    if b'<!' in body or len(body)>65536:
        raise ValueError('XML unzulässig')
    root = ET.fromstring(body.rstrip(b'\0'))
    found = root.findall('Header/'+tag)
    if root.tag!='Message' or len(found)!=1:
        raise ValueError('Unerwartetes XML-Schema')
    return root, found[0]


def schedule(body, channel):
    root, el = parse(body, 'rec_schdl_cfg')
    # Strict exact known one-channel schema. No partial payload or unknown fields.
    header=root[0] if len(root)==1 else None
    if (root.attrib != {'Version':'1'} or header is None or header.tag!='Header'
        or header.attrib or len(header)!=1 or el.attrib!={'ch_cnt':'1'}
        or len(el)!=1 or el[0].tag!='cfg1' or len(el[0])
        or any((n.text or '').strip() or (n.tail or '').strip() for n in root.iter())):
        raise ValueError('Aufnahmeplan-Schema nicht bekannt')
    attrs=dict(el[0].attrib)
    if set(attrs)!=set(FIELDS) or attrs['channel']!=str(channel-1):
        raise ValueError('Felder oder Kanal stimmen nicht')
    if not all(re.fullmatch(r'(?:[0-9A-Fa-f]{2},){24}', attrs[k]) for k in DAYS):
        raise ValueError('Unbekanntes Wochenraster')
    if not all(re.fullmatch(r'[0-9]{1,5}',attrs[k]) for k in ('pre_time','delay_time','stream_type')):
        raise ValueError('Unbekannte Zahlenfelder')
    return {k:attrs[k] for k in FIELDS}


def eligible(attrs):
    return (all(attrs[d]=='02,'*24 for d in DAYS) and
            attrs['pre_time']==attrs['delay_time']=='10' and attrs['stream_type']=='1')


def canonical(node):
    # Other configuration data is compared in memory only, never exported.
    return (node.tag, tuple(sorted(node.attrib.items())), (node.text or '').strip(),
            tuple(canonical(c) for c in node))


def recv(sock, n, deadline):
    out=bytearray()
    while len(out)<n:
        remaining=deadline-time.monotonic()
        if remaining<=0: raise TimeoutError()
        sock.settimeout(remaining)
        part=sock.recv(n-len(out))
        if not part: raise EOFError()
        out.extend(part)
    return bytes(out)


class Session:
    def __init__(self,sock):
        self.sock=sock
        self.seq=self.sid=0
        self.attempted=False
        self.plans={}

    def _send(self,seq,cmd,typ,mask,body):
        self.sock.settimeout(8)
        self.sock.sendall(H.pack(MAGIC,seq,cmd,typ,self.sid,mask,0,len(body))+body)

    def _request(self,cmd,mask=0,body=b'',timeout=8):
        seq=self.seq; self.seq+=1
        self._send(seq,cmd,0,mask,body)
        deadline=time.monotonic()+timeout
        for _ in range(64):
            h=H.unpack(recv(self.sock,H.size,deadline))
            if h[0]!=MAGIC or h[7]>65536: raise ValueError('Protokollheader')
            payload=recv(self.sock,h[7],deadline)
            if (h[1],h[2],h[3])==(seq,cmd,1): return h[6],payload
            if h[2]==801 and h[3]==0: self._send(h[1],801,1,0,b'')
        raise TimeoutError()

    def login(self,user,password):
        if any(len(v.encode('utf-8'))>31 or any(ord(c)<32 for c in v) for v in (user,password)):
            raise ValueError('Zugangsdaten')
        status,body=self._request(100,body=pack_xml('login_request',{'username':user,'password':password}))
        if status: raise Rejected(status)
        self.sid=int(parse(body,'login_reply')[1].attrib['login_id'])
        if not 0<=self.sid<=0xffffffff: raise ValueError('Sitzung')

    def read(self,cmd,channel=None):
        if cmd not in READ or (cmd==1100 and channel is not None) or (cmd!=1100 and channel not in range(1,5)):
            raise ValueError('Abfrage nicht freigegeben')
        status,body=self._request(cmd,0 if channel is None else 1<<(channel-1))
        if status: raise Rejected(status)
        root,el=parse(body,READ[cmd])
        if cmd==1100:
            # First diagnostic deliberately restricted to the known four-channel receiver.
            counts=tuple(int(el.attrib[k]) for k in ('analog_ch_cnt','digital_ch_cnt'))
            if counts != (0,4): raise ValueError('Gerät außerhalb des Diagnosebereichs')
            return counts
        if cmd==1014:
            value=schedule(body,channel); self.plans[channel]=value.copy(); return value
        if el.attrib.get('ch_cnt')!='1' or len(el)!=1 or el[0].tag!='cfg1' or el[0].attrib.get('channel')!=str(channel-1):
            raise ValueError('Kanalantwort stimmt nicht')
        return canonical(el)

    def snapshot(self):
        counts=self.read(1100)
        return {'counts':counts,'plans':{ch:self.read(1014,ch) for ch in range(1,5)},
                'basic':{ch:self.read(1010,ch) for ch in range(1,5)},
                'quality':{ch:self.read(1016,ch) for ch in range(1,5)}}

    def write_identical(self,ch,confirmation):
        if self.attempted or ch not in range(1,5) or confirmation != phrase(ch):
            raise ValueError('Schreibschutz')
        if set(self.plans)!=set(range(1,5)) or not eligible(self.plans[ch]):
            raise ValueError('Unbekannter Ausgangszustand')
        body=pack_xml('rec_schdl_cfg',{'ch_cnt':'1'},self.plans[ch])
        self.attempted=True
        status,reply=self._request(1015,1<<(ch-1),body,timeout=30)
        return {'command':1015,'channel_mask':1<<(ch-1),'result':status,'payload_bytes':len(reply)}


def phrase(ch):
    return f'KANAL {ch} UNVERAENDERT SPEICHERN'


def public(snap):
    # Plans have only validated numeric/two-digit fields. Nothing from device info,
    # channel names, basic config, credentials or raw packets is exported.
    return {'channel_count':sum(snap['counts']),'plans':snap['plans']}


def compare(a,b):
    return {group:{str(ch):a[group][ch]==b[group][ch] for ch in range(1,5)}
            for group in ('plans','basic','quality')}


def matches(comp):
    return all(v for g in comp.values() for v in g.values())


def diagnose(connect,user,password,channel=None,write=False,confirm=lambda _: '',
             progress=lambda _:None,sleeper=time.sleep):
    report=dict(version='4.0',mode='identical' if write else 'read',channel=channel,
                write_attempted=False,write_ack=None,status='incomplete')
    stage='baseline'
    def read_new(label):
        with connect() as sock:
            s=Session(sock); s.login(user,password); raw=s.snapshot()
        report[label]=public(raw)
        return raw
    try:
        if write and channel not in range(1,5): raise ValueError('Kanal erforderlich')
        before=read_new('before')
        if not write:
            report['status']='read_only_ok';return report
        if not eligible(before['plans'][channel]):
            report['status']='unsupported_plan_no_write';return report
        report['planned']=before['plans'][channel].copy()
        report['changed_fields']={}
        stage='confirmation'
        answer=confirm({'channel':channel,'plan':report['planned'],'confirmation':phrase(channel)})
        if answer!=phrase(channel):
            report['status']='cancelled_no_write';return report
        stage='pre_write'
        with connect() as sock:
            s=Session(sock);s.login(user,password);current=s.snapshot()
            report['before_write_comparison']=compare(before,current)
            if not matches(report['before_write_comparison']) or not eligible(current['plans'][channel]):
                report['status']='changed_before_write_no_write';return report
            stage='write'
            progress('Ein einzelner Schreibversuch 1015; anschließend unabhängiges Rücklesen.')
            try: report['write_ack']=s.write_identical(channel,answer)
            finally: report['write_attempted']=s.attempted
        stage='readback'
        actual=read_new('after')
        report['comparison']=compare(before,actual)
        if report['write_ack']['result']!=0:
            report['status']='write_rejected';return report
        if not matches(report['comparison']):
            report['status']='unexpected_readback';return report
        stage='delayed_readback'
        sleeper(5)
        actual=read_new('after_wait')
        report['comparison_after_wait']=compare(before,actual)
        report['status']='identical_write_verified' if matches(report['comparison_after_wait']) else 'unexpected_delayed_readback'
    except (OSError, EOFError, ValueError, KeyError, TypeError, ET.ParseError, Rejected, KeyboardInterrupt) as e:
        report.update(status='write_outcome_uncertain' if report['write_attempted'] else 'aborted_no_write',
                      error_stage=stage,error_type=type(e).__name__)
        if isinstance(e,Rejected):report['error_result']=e.status
        if report['write_attempted']:
            try:read_new('after_error_read_only')
            except (OSError,EOFError,ValueError,KeyError,TypeError,ET.ParseError,Rejected,KeyboardInterrupt) as e:
                report['error_readback_type']=type(e).__name__
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',required=True)
    p.add_argument('--user',default='admin')
    p.add_argument('--channel',type=int,choices=range(1,5))
    p.add_argument('--write-identical',action='store_true')
    a=p.parse_args()
    if a.write_identical and a.channel is None:p.error('--write-identical benötigt --channel')
    password=getpass.getpass('Receiver-Passwort: ')
    def confirm(preview):
        # If no interactive terminal is available, no write.
        with open('/dev/tty','r',encoding='utf-8') as tty:
            print(json.dumps(preview,indent=2,ensure_ascii=False),file=sys.stderr)
            print('DCC-Tabs/Receiver-Menü geschlossen? Wichtige Aufnahmen gesichert?',file=sys.stderr)
            print('Nur unveränderten Plan speichern: '+preview['confirmation']+'\n> ',file=sys.stderr,flush=True)
            return tty.readline().rstrip('\r\n')
    result=diagnose(lambda:socket.create_connection((a.host,6001),timeout=8),
                    a.user,password,a.channel,a.write_identical,confirm,
                    lambda msg:print(msg,file=sys.stderr))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['status'] not in ('read_only_ok','identical_write_verified','cancelled_no_write'):
        print('Kein weiterer Schreibversuch; Einstellungen lokal kontrollieren.',file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':sys.exit(main())
