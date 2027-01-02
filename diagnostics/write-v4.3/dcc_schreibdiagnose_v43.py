#!/usr/bin/env python3
"""DCC Schreibdiagnose V4.3: Wochenplan Kanal 1, Sonntag 12–13 Uhr, 02 → 00 → 02."""
import argparse
import copy
import datetime as dt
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
READ = {1000:'dev_cfg', 1100:'dev_info', 1010:'ch_basic_cfg', 1014:'rec_schdl_cfg', 1016:'rec_qlty_cfg'}
CHANNEL = 1
DAY = 'week_day0'
HOUR = 12
STEPS = {'apply': ('02', '00'), 'restore': ('00', '02')}
CONFIRM = {'apply': 'KANAL 1 SONNTAG 12 KEINE SPEICHERN',
           'restore': 'KANAL 1 SONNTAG 12 EREIGNIS WIEDERHERSTELLEN'}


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


def known_plan(ch, code='02'):
    plan = {'channel':str(ch-1), **{d:'02,'*24 for d in DAYS},
            'pre_time':'10', 'delay_time':'10', 'stream_type':'1'}
    if ch == CHANNEL:
        return change_slot(plan, code)
    return plan


def change_slot(plan, code):
    if code not in ('00','02'):
        raise ValueError('Nicht freigegebener Aufnahmecode')
    result = dict(plan)
    slots = result[DAY].split(',')
    if len(slots)!=25 or slots[-1]!='' or slots[HOUR] not in ('00','02'):
        raise ValueError('Ungültiger Stundenwert')
    slots[HOUR] = code
    result[DAY] = ','.join(slots)
    return result


def known_plans(code='02'):
    return {ch:known_plan(ch,code if ch==CHANNEL else '02') for ch in range(1,5)}


def eligible(plans, mode):
    return mode in STEPS and plans == known_plans(STEPS[mode][0])


def safe_apply_time(receiver):
    # Sunday is week_day0. Reject active slot and the preceding three hours.
    sunday = receiver.replace(hour=HOUR,minute=0,second=0,microsecond=0)-dt.timedelta(days=(receiver.weekday()+1)%7)
    if sunday <= receiver < sunday+dt.timedelta(hours=1):
        return False
    if sunday < receiver:
        sunday += dt.timedelta(days=7)
    return sunday-receiver >= dt.timedelta(hours=3)


def change_description(old, target):
    return {'field':DAY,'hour_index':HOUR,'weekday':'Sonntag',
            'time_window':'12:00–13:00','from':old,'to':target}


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
        self.complete_snapshot=False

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
        if cmd not in READ or (cmd in (1000,1100) and channel is not None) or (cmd not in (1000,1100) and channel not in range(1,5)):
            raise ValueError('Abfrage nicht freigegeben')
        status,body=self._request(cmd,0 if channel is None else 1<<(channel-1))
        if status: raise Rejected(status)
        root,el=parse(body,READ[cmd])
        if cmd==1000:
            parts=[int(el.attrib[k]) for k in ('year','month','day','hour','minute','second')]
            parts[1]+=1  # verified zero-based month on this receiver
            return dt.datetime(*parts)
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
        self.complete_snapshot=False
        counts=self.read(1100)
        data={'clock':self.read(1000),'counts':counts,'plans':{ch:self.read(1014,ch) for ch in range(1,5)},
              'basic':{ch:self.read(1010,ch) for ch in range(1,5)},
              'quality':{ch:self.read(1016,ch) for ch in range(1,5)}}
        self.complete_snapshot=True
        return data

    def write_slot(self,mode,confirmation):
        if (self.attempted or not self.complete_snapshot or mode not in STEPS
                or confirmation != CONFIRM[mode]):
            raise ValueError('Schreibschutz')
        if not eligible(self.plans,mode):
            raise ValueError('Unbekannter Ausgangszustand')
        if mode=='apply' and not safe_apply_time(self.read(1000)):
            raise ValueError('Testfeld aktiv oder weniger als drei Stunden entfernt')
        target=change_slot(self.plans[CHANNEL],STEPS[mode][1])
        body=pack_xml('rec_schdl_cfg',{'ch_cnt':'1'},target)
        self.attempted=True
        status,reply=self._request(1015,1,body,timeout=30)
        return {'command':1015,'channel_mask':1,'result':status,'payload_bytes':len(reply)}


def public(snap):
    # Plans have only validated numeric/two-digit fields. Nothing from device info,
    # channel names, basic config, credentials or raw packets is exported.
    return {'channel_count':sum(snap['counts']),'plans':snap['plans']}


def compare(a,b):
    return {group:{str(ch):a[group][ch]==b[group][ch] for ch in range(1,5)}
            for group in ('plans','basic','quality')}


def matches(comp):
    return all(v for g in comp.values() for v in g.values())


def report_plans(report,key):
    # JSON dictionary keys are strings; internal keys are integers.
    snap=report[key]
    if snap['channel_count']!=4 or set(snap['plans'])!={'1','2','3','4'}:
        raise ValueError('Bericht-Kanäle')
    return {int(ch):plan for ch,plan in snap['plans'].items()}


def verified_apply(report):
    """Require the successful local B report before a separate restore."""
    try:
        if (report['version']!='4.3' or report['mode']!='apply'
            or report['channel']!=CHANNEL or report['status']!='slot_change_verified'
            or report['write_attempted'] is not True
            or report['write_ack']['command']!=1015
            or report['write_ack']['channel_mask']!=1
            or report['write_ack']['result']!=0
            or report['changed_slot']!=change_description('02','00')
            or report['planned']!=known_plan(CHANNEL,'00')
            or report_plans(report,'before')!=known_plans('02')
            or report_plans(report,'after')!=known_plans('00')
            or report_plans(report,'after_wait')!=known_plans('00')):
            return False
        for key in ('before_write_comparison','comparison','comparison_after_wait'):
            comp=report[key]
            if set(comp)!={'plans','basic','quality'}:return False
            if any(set(group)!={'1','2','3','4'} or any(v is not True for v in group.values())
                   for group in comp.values()):
                return False
        return True
    except (KeyError,ValueError,TypeError,AttributeError):
        return False


def diagnose(connect,user,password,mode='read',apply_report=None,confirm=lambda _: '',
             progress=lambda _:None,sleeper=time.sleep):
    report=dict(version='4.3',mode=mode,channel=CHANNEL if mode!='read' else None,
                write_attempted=False,write_ack=None,status='incomplete')
    stage='baseline'

    def read_new(label):
        with connect() as sock:
            session=Session(sock); session.login(user,password); raw=session.snapshot()
        report[label]=public(raw)
        return raw

    try:
        if mode not in ('read',*STEPS):raise ValueError('Modus')
        if mode=='restore' and not verified_apply(apply_report):
            report['status']='restore_report_invalid_no_write';return report
        before=read_new('before')
        if mode=='read':
            report['status']='read_only_ok';return report
        if not eligible(before['plans'],mode):
            report['status']='unsupported_plan_no_write';return report
        if mode=='restore' and before['plans']!=report_plans(apply_report,'after_wait'):
            report['status']='changed_since_apply_no_write';return report
        old,target=STEPS[mode]
        report['planned']=change_slot(before['plans'][CHANNEL],target)
        report['changed_slot']=change_description(old,target)
        if mode=='apply':
            receiver=before['clock']
            report['receiver_wall_time_before']=receiver.isoformat()
            if not safe_apply_time(receiver):
                report['status']='unsafe_time_no_write';return report
        stage='confirmation'
        answer=confirm({'channel':CHANNEL,'changed_slot':report['changed_slot'],
                        'plan':report['planned'],'confirmation':CONFIRM[mode]})
        if answer!=CONFIRM[mode]:
            report['status']='cancelled_no_write';return report
        stage='pre_write'
        with connect() as sock:
            session=Session(sock);session.login(user,password);current=session.snapshot()
            report['before_write_comparison']=compare(before,current)
            if not matches(report['before_write_comparison']) or not eligible(current['plans'],mode):
                report['status']='changed_before_write_no_write';return report
            expected=copy.deepcopy(current)
            expected['plans'][CHANNEL]=change_slot(current['plans'][CHANNEL],target)
            if mode=='apply' and not safe_apply_time(current['clock']):
                report['status']='unsafe_time_no_write';return report
            stage='write'
            progress('Ein einzelner Schreibversuch 1015; anschließend unabhängiges Rücklesen.')
            try: report['write_ack']=session.write_slot(mode,answer)
            finally: report['write_attempted']=session.attempted
        stage='readback'
        actual=read_new('after')
        report['comparison']=compare(expected,actual)
        if report['write_ack']['result']!=0:
            report['status']='write_rejected';return report
        if not matches(report['comparison']):
            report['status']='unexpected_readback';return report
        stage='delayed_readback'
        sleeper(5)
        actual=read_new('after_wait')
        report['comparison_after_wait']=compare(expected,actual)
        if not matches(report['comparison_after_wait']):
            report['status']='unexpected_delayed_readback';return report
        report['status']='slot_change_verified' if mode=='apply' else 'slot_restore_verified'
        if mode=='restore':
            report['original_plans_restored']=actual['plans']==report_plans(apply_report,'before')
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
    group=p.add_mutually_exclusive_group()
    group.add_argument('--apply-slot',action='store_true',help='Kanal 1: Sonntag 12–13 Uhr Keine Aufnahme (00)')
    group.add_argument('--restore-slot',action='store_true',help='Kanal 1: Sonntag 12–13 Uhr Ereignisaufnahme (02)')
    p.add_argument('--apply-report',help='Erfolgreicher B-Bericht (nur für Wiederherstellung)')
    a=p.parse_args()
    if a.restore_slot != bool(a.apply_report):p.error('--restore-slot und --apply-report gehören zusammen')
    mode='apply' if a.apply_slot else 'restore' if a.restore_slot else 'read'
    apply_report=None
    if a.apply_report:
        try:
            with open(a.apply_report,encoding='utf-8') as f:
                content=f.read(131073)
                if len(content)>131072:raise ValueError("Bericht zu groß")
                apply_report=json.loads(content)
            if not verified_apply(apply_report):raise ValueError('Kein bestätigter B-Bericht')
        except (OSError, ValueError, TypeError):
            p.error('B-Bericht fehlt oder ist nicht als erfolgreich verifiziert')
    password=getpass.getpass('Receiver-Passwort: ')

    def confirm(preview):
        with open('/dev/tty','r',encoding='utf-8') as tty:
            print(json.dumps(preview,indent=2,ensure_ascii=False),file=sys.stderr)
            print('Liveansicht darf offen bleiben. Wiedergabe/Export beenden; lokales Menü verlassen. Wichtige Clips gesichert? Sofort danach wiederherstellen!',file=sys.stderr)
            print('Nur dieses zukünftige Stundenfeld ändern (bei 00 keine Aufzeichnung): '+preview['confirmation']+'\n> ',file=sys.stderr,flush=True)
            return tty.readline().rstrip('\r\n')

    result=diagnose(lambda:socket.create_connection((a.host,6001),timeout=8),
                    a.user,password,mode,apply_report,confirm,
                    lambda msg:print(msg,file=sys.stderr))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['status'] not in ('read_only_ok','slot_change_verified','slot_restore_verified','cancelled_no_write'):
        print('Kein weiterer Schreibversuch; Einstellungen lokal kontrollieren.',file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':sys.exit(main())
