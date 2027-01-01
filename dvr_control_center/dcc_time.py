#!/usr/bin/env python3
"""Restricted receiver time configuration, based on the V3.0/V3.1 diagnostics."""
import datetime as dt
import json
import hashlib
import hmac
import os
import secrets
import threading
import ipaddress
import re
import socket
import struct
import time
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

H = struct.Struct('<8I')
MAGIC = 0x55AA5A5A
READ = {1000: 'dev_cfg', 1002: 'dst_cfg', 1004: 'ntp_cfg'}
NTP = ('ntp_srv', 'ntp_enable', 'interval', 'tz_hour', 'tz_minute')
CLOCK = ('year', 'month', 'day', 'hour', 'minute', 'second')
DST = ('dst_enable', 'adjust_time_len_s', 'begin_month', 'begin_week_index',
       'begin_week_day', 'begin_hour', 'begin_minute', 'begin_second',
       'end_month', 'end_week_index', 'end_week_day', 'end_hour', 'end_minute', 'end_second')
DST_OLD = dict(zip(DST, ('1','3600','2','1','0','2','0','0','10','0','0','2','0','0')))
# The original client maps index 4 to "Fifth"; firmware interpretation as last
# and end-hour convention must be verified separately. Never claim proven DST.
DST_CANDIDATE = dict(DST_OLD, begin_week_index='4', end_month='9',
                     end_week_index='4', end_hour='3')
BERLIN = ZoneInfo('Europe/Berlin')



class Rejected(Exception):
    def __init__(self, status):
        self.status = status


def xml_body(tag, attrs):
    root = ET.Element('Message', Version='1')
    ET.SubElement(ET.SubElement(root, 'Header'), tag, attrs)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding='utf-8') + b'\0'


def parse(body, tag):
    if b'<!' in body or len(body) > 65536:
        raise ValueError('XML unzulässig')
    root = ET.fromstring(body.rstrip(b'\0'))
    found = root.findall('Header/' + tag)
    if root.tag != 'Message' or len(found) != 1 or len(found[0]):
        raise ValueError('Unerwartete Antwortstruktur')
    return dict(found[0].attrib)


def integer(value, low, high):
    if not re.fullmatch(r'-?[0-9]{1,10}', value):
        raise ValueError('Ungültiger Zahlenwert')
    n = int(value)
    if not low <= n <= high:
        raise ValueError('Zahlenwert außerhalb des Diagnosebereichs')
    return n


def validate_ntp(attrs):
    # All five attributes are mandatory. Never omit or guess a field.
    if set(attrs) != set(NTP):
        raise ValueError('NTP-Schema nicht vollständig bekannt')
    server = attrs['ntp_srv']
    if not re.fullmatch(r'[A-Za-z0-9.:-]{0,255}', server):
        raise ValueError('NTP-Server außerhalb des Diagnosebereichs')
    enabled = integer(attrs['ntp_enable'], 0, 1)
    if enabled and not server:
        raise ValueError('Aktives NTP ohne Server')
    integer(attrs['interval'], 1, 2147483647)
    integer(attrs['tz_hour'], -14, 14)
    integer(attrs['tz_minute'], -59, 59)
    return {key: attrs[key] for key in NTP}


def safe_ntp(attrs):
    return {**{k: int(attrs[k]) for k in NTP[1:]},
            'ntp_srv_configured': bool(attrs['ntp_srv'])}


def recv_exact(sock, n, deadline):
    out = bytearray()
    while len(out) < n:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        sock.settimeout(remaining)
        part = sock.recv(n - len(out))
        if not part:
            raise EOFError()
        out.extend(part)
    return bytes(out)


class Session:
    def __init__(self, sock):
        self.sock, self.seq, self.sid = sock, 0, 0
        self.ntp_read = None
        self.dst_read = None
        self.write_attempted = False

    def _send(self, seq, cmd, typ=0, body=b''):
        self.sock.settimeout(8)
        self.sock.sendall(H.pack(MAGIC, seq, cmd, typ, self.sid, 0, 0, len(body)) + body)

    def _request(self, cmd, body=b'', timeout=8):
        seq = self.seq
        self.seq += 1
        self._send(seq, cmd, body=body)
        deadline = time.monotonic() + timeout
        for _ in range(64):
            h = H.unpack(recv_exact(self.sock, H.size, deadline))
            if h[0] != MAGIC or h[7] > 65536:
                raise ValueError('Ungültiger Protokollheader')
            reply = recv_exact(self.sock, h[7], deadline)
            if (h[1], h[2], h[3]) == (seq, cmd, 1):
                return h[6], reply
            if h[2] == 801 and h[3] == 0:
                self._send(h[1], 801, typ=1)
        raise TimeoutError()

    def login(self, user, password):
        if any(len(v.encode('utf-8')) > 31 or any(ord(c) < 32 for c in v)
               for v in (user, password)):
            raise ValueError('Ungültige Zugangsdaten')
        status, body = self._request(100, xml_body('login_request', {
            'username': user, 'password': password}))
        if status:
            raise Rejected(status)
        self.sid = int(parse(body, 'login_reply')['login_id'])
        if not 0 <= self.sid <= 0xffffffff:
            raise ValueError('Ungültige Sitzungskennung')

    def read(self, cmd):
        if cmd not in READ:
            raise ValueError('Nicht freigegebene Leseabfrage')
        status, body = self._request(cmd)
        if status:
            raise Rejected(status)
        attrs = parse(body, READ[cmd])
        if cmd == 1004:
            self.ntp_read = validate_ntp(attrs)
        if cmd == 1002:
            self.dst_read = dict(attrs)
        return attrs

    def write_step(self, current, expected, operation):
        if self.write_attempted or self.dst_read != current['dst'] or self.ntp_read != current['ntp']:
            raise ValueError('Schreibschutz')
        field, value = operation
        if plan(current, field, value) != expected:
            raise ValueError('Schreibschutz')
        if field == 'dst':
            cmd, tag, attrs = 1003, 'dst_cfg', expected['dst']
        else:
            cmd, tag, attrs = 1005, 'ntp_cfg', expected['ntp']
        self.write_attempted = True
        status, body = self._request(cmd, xml_body(tag, attrs), timeout=30)
        return {'command': cmd, 'result': status, 'payload_bytes': len(body)}


def snapshot(session):
    before = dt.datetime.now(dt.timezone.utc)
    t = time.monotonic()
    device = session.read(1000)
    elapsed = time.monotonic() - t
    after = dt.datetime.now(dt.timezone.utc)
    midpoint = before + (after - before) / 2
    local = midpoint.astimezone(BERLIN)
    if abs((after - before).total_seconds() - elapsed) > 1:
        raise ValueError('Lokale Zeit sprang während der Messung')
    fields = [integer(device[k], 0, 9999) for k in CLOCK]
    fields[1] += 1  # V3 real device: December == 11
    wall = dt.datetime(*fields)
    clock = {'receiver_wall_time': wall.isoformat(), 'local_reference': local.isoformat(),
             'offset_seconds': round((wall - local.replace(tzinfo=None)).total_seconds(), 2),
             'rtt_ms': round(elapsed * 1000, 1),
             'system_utc': midpoint.isoformat(),
             'reference_zone': 'Europe/Berlin'}
    dst = session.read(1002)
    if not set(DST) <= set(dst):
        raise ValueError('Sommerzeitfelder fehlen')
    safe_dst = {k: integer(dst[k], -2147483648, 2147483647) for k in DST}
    ntp = validate_ntp(session.read(1004))
    # Other device values are only compared in RAM, not exported.
    raw = {'device': {k: v for k, v in device.items() if k not in CLOCK},
           'dst': dst, 'ntp': ntp}
    public = {'clock': clock, 'dst': safe_dst, 'ntp': safe_ntp(ntp),
              'ntp_server': ntp['ntp_srv'], 'ipc_sync': None}
    return raw, public



class TimeError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def hostname(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or not value.isascii():
        raise TimeError('NTP-Server: gültigen DNS-Namen oder IPv4-Adresse angeben.')
    try:
        ipaddress.IPv4Address(value)
        return value
    except ValueError:
        pass
    if re.fullmatch(r'[0-9.]+', value) or not all(
        re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
        for label in value.rstrip('.').split('.')) or value.endswith('..'):
        raise TimeError('NTP-Server: gültigen DNS-Namen oder IPv4-Adresse angeben.')
    return value


def profile(dst):
    return 'candidate' if dst == DST_CANDIDATE else 'original' if dst == DST_OLD else 'unknown'


def plan(raw, field, value):
    """Only proven schema, NTP active, known offsets and DST profiles."""
    ntp = validate_ntp(raw['ntp'])
    if (profile(raw['dst']) == 'unknown' or ntp['ntp_enable'] != '1' or
        ntp['tz_minute'] != '0' or ntp['tz_hour'] not in ('1','2') or
        ntp['interval'] not in ('86400','604800')):
        raise TimeError('Unbekannte Ausgangskonfiguration; nur Lesen erlaubt.',409)
    if field != 'timezone' and ntp['tz_hour'] != '1':
        raise TimeError('Zuerst bestätigte Zeitzone GMT+1 einstellen.',409)
    target = dict(device=dict(raw['device']), dst=dict(raw['dst']), ntp=ntp)
    if field == 'timezone' and value in ('1','2'):
        target['ntp']['tz_hour'] = value
    elif field == 'interval' and value in ('86400','604800'):
        target['ntp']['interval'] = value
    elif field == 'server':
        target['ntp']['ntp_srv'] = hostname(value)
    elif field == 'dst' and value in ('original','candidate'):
        target['dst'] = dict(DST_CANDIDATE if value == 'candidate' else DST_OLD)
    else:
        raise TimeError('Nicht freigegebene Einstellung.')
    if target == raw:
        raise TimeError('Keine Änderung ausgewählt.')
    return target


def check_clock(raw, public, field):
    clock = public['clock']
    local = dt.datetime.fromisoformat(clock['local_reference'])
    if (field in ('dst','timezone') and
        (local.month not in (12,1,2) or local.utcoffset() != dt.timedelta(hours=1))):
        raise TimeError('Zeitzone und Sommerzeit nur im Winter (Dez.–Feb.) änderbar.',409)
    expected = 3600 if raw['ntp']['tz_hour']=='2' and local.utcoffset()==dt.timedelta(hours=1) else 0
    if abs(clock['offset_seconds']-expected)>15:
        raise TimeError('Receiver-Uhr weicht unerwartet ab. Nur lesen und prüfen.',409)


def redact_change(raw, target, field):
    if field == 'server':
        return {'field':field,'before':'Vorhandener Server','after':'Neuer Server'}
    if field == 'dst':
        return {'field':field,'before':profile(raw['dst']),'after':profile(target['dst'])}
    key = 'tz_hour' if field == 'timezone' else 'interval'
    return {'field':field,'before':raw['ntp'][key],'after':target['ntp'][key]}


def display_change(raw, target, field):
    if field == 'server':
        return {'field':field,'before':raw['ntp']['ntp_srv'],'after':target['ntp']['ntp_srv']}
    return redact_change(raw,target,field)


class Audit:
    """Bounded atomic local history. No server names, identifiers or credentials."""
    def __init__(self,path):
        self.path=path
        self.lock=threading.RLock()
    def read(self):
        with self.lock:
            try: rows=json.loads(self.path.read_text())
            except FileNotFoundError: return []
            if not isinstance(rows,list): raise ValueError('Ungültiger Verlauf')
            return rows[-100:]
    def append(self,row):
        with self.lock:
            rows=(self.read()+[row])[-100:]
            tmp=self.path.with_suffix('.tmp')
            try:
                fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
                with os.fdopen(fd,'w') as f:
                    json.dump(rows,f,ensure_ascii=False)
                    f.flush(); os.fsync(f.fileno())
                os.replace(tmp,self.path)
            finally: tmp.unlink(missing_ok=True)


class TimeConfig:
    def __init__(self,args,path,connect=None,sleeper=time.sleep):
        self.args=args
        self.connect=connect or (lambda: socket.create_connection((args.host,6001),timeout=8))
        self.sleeper=sleeper
        self.key=secrets.token_bytes(32)
        self.audit=Audit(path)
        self.plans={}
        self.lock=threading.RLock()

    def revision(self,raw):
        return hmac.new(self.key,json.dumps(raw,sort_keys=True).encode(),hashlib.sha256).hexdigest()

    def logged(self, sock):
        s=Session(sock); s.login(self.args.user,self.args.password); return s

    def read_raw(self):
        with self.connect() as sock:
            return snapshot(self.logged(sock))

    def public(self,raw,pub):
        pub.update(revision=self.revision(raw),dst_profile=profile(raw['dst']),
                   dst_semantics_verified=False,ipc_sync=None)
        return pub

    def read(self):
        raw,pub=self.read_raw()
        return self.public(raw,pub)

    def preview(self,owner,data):
        if set(data)!= {'field','value','revision'} or not all(isinstance(v,str) for v in data.values()):
            raise TimeError('Ungültige Vorschau.')
        raw,pub=self.read_raw()
        if self.revision(raw)!=data['revision']:
            raise TimeError('Ausgangswerte geändert. Neu lesen.',409)
        field,value=data['field'],data['value']
        target=plan(raw,field,value); check_clock(raw,pub,field)
        token=secrets.token_urlsafe(24)
        with self.lock:
            now=time.monotonic()
            self.plans={k:v for k,v in self.plans.items() if v[0]>now and v[1]!=owner}
            if len(self.plans)>=32: self.plans.pop(min(self.plans,key=lambda k:self.plans[k][0]))
            self.plans[token]=(now+120,owner,raw,target,(field,value),pub['clock']['offset_seconds'])
        return dict(token=token,expires_seconds=120,change=display_change(raw,target,field),
                    verification_required=field in ('dst','server'),
                    warning='Zeitabgleich kann die Receiver-Uhr verändern; wichtige Aufnahmen vorher sichern. Sommerzeitregel noch nicht vollständig bestätigt.')

    def apply(self,owner,token,confirmed):
        if confirmed is not True or not isinstance(token,str): raise TimeError('Bestätigung erforderlich.')
        with self.lock:
            entry=self.plans.get(token)
            if not entry or entry[1]!=owner or entry[0]<=time.monotonic():
                raise TimeError('Vorschau abgelaufen oder ungültig. Neu lesen.',409)
            del self.plans[token]
        _,_,original,expected,operation,offset_before=entry
        field,_=operation
        row=dict(id=secrets.token_hex(8),time=dt.datetime.now(dt.timezone.utc).isoformat(),
                 change=redact_change(original,expected,field))
        attempted=False
        result=dict(status='aborted_no_write',write_attempted=False)
        try:
            with self.connect() as sock:
                s=self.logged(sock); current,pub=snapshot(s)
                if current!=original:
                    raise TimeError('Ausgangswerte inzwischen geändert. Neu lesen.',409)
                check_clock(current,pub,field)
                if abs(pub['clock']['offset_seconds']-offset_before)>5:
                    raise TimeError('Uhrzeit hat sich seit Vorschau geändert. Neu lesen.',409)
                # Must persist intent before sending any write.
                self.audit.append(dict(row,status='write_intent'))
                try:
                    result['ack']=s.write_step(current,expected,operation)
                finally:
                    attempted=s.write_attempted
                    result['write_attempted']=attempted
            for i in range(2):
                if i: self.sleeper(5)
                actual,pub=self.read_raw()
                result['snapshot']=self.public(actual,pub)
                comparisons=dict(device_unchanged=actual['device']==expected['device'],
                                 ntp_matches_expected=actual['ntp']==expected['ntp'],
                                 dst_matches_expected=actual['dst']==expected['dst'])
                result['comparison' if not i else 'comparison_after_wait']=comparisons
                if result['ack']['result']!=0:
                    result['status']='rejected'; break
                if not all(comparisons.values()):
                    result['status']='unexpected_readback'; break
                result['status']='saved'
                offset=pub['clock']['offset_seconds']
                if field!='timezone' and (abs(offset-offset_before)>5 or abs(offset)>15):
                    result['status']='saved_clock_warning'; break
            if result['status']=='saved':
                offset=result['snapshot']['clock']['offset_seconds']
                if field=='timezone':
                    wanted=3600 if expected['ntp']['tz_hour']=='2' else 0
                    if abs(offset-wanted)>15:
                        result['status']='saved_clock_pending' if abs(offset-offset_before)<=15 else 'saved_clock_warning'
                elif abs(offset-offset_before)>5 or abs(offset)>15:
                    result['status']='saved_clock_warning'
        except TimeError:
            if not attempted: raise
            result['status']='write_outcome_uncertain'
        except (OSError,ValueError,EOFError,ET.ParseError,KeyError,Rejected):
            if not attempted:
                raise TimeError('Zeitabfrage oder Protokollierung fehlgeschlagen; kein Schreibversuch.',502)
            result['status']='write_outcome_uncertain'
            try:
                actual,pub=self.read_raw()
                result['snapshot']=self.public(actual,pub)
            except (OSError,ValueError,EOFError,ET.ParseError,KeyError,Rejected): pass
        if attempted:
            try: self.audit.append(dict(row,status=result['status'],ack=result.get('ack')))
            except (OSError,ValueError): result['audit_warning']=True
        return result
