#!/usr/bin/env python3
"""DCC Schreibdiagnose V1 – standardmäßig nur lesen; optional NTP unverändert schreiben."""
import argparse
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
READ = {1000: 'dev_cfg', 1002: 'dst_cfg', 1004: 'ntp_cfg'}
NTP = ('ntp_srv', 'ntp_enable', 'interval', 'tz_hour', 'tz_minute')
CLOCK = ('year', 'month', 'day', 'hour', 'minute', 'second')
DST = ('dst_enable', 'adjust_time_len_s', 'begin_month', 'begin_week_index',
       'begin_week_day', 'begin_hour', 'begin_minute', 'begin_second',
       'end_month', 'end_week_index', 'end_week_day', 'end_hour', 'end_minute', 'end_second')
CONFIRM = 'NTP UNVERAENDERT SCHREIBEN'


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
        return attrs

    def write_identical(self, attrs, confirmation):
        if self.write_attempted or confirmation != CONFIRM or self.ntp_read is None:
            raise ValueError('Schreibschutz')
        attrs = validate_ntp(attrs)
        if attrs != self.ntp_read:
            raise ValueError('Schreibschutz: Werte unterscheiden sich')
        self.write_attempted = True  # also if send/response fails: never retry
        status, body = self._request(1005, xml_body('ntp_cfg', attrs), timeout=30)
        return {'result': status, 'payload_bytes': len(body)}


def snapshot(session):
    before = dt.datetime.now(dt.timezone.utc)
    t = time.monotonic()
    device = session.read(1000)
    elapsed = time.monotonic() - t
    after = dt.datetime.now(dt.timezone.utc)
    local = (before + (after - before) / 2).astimezone()
    if abs((after - before).total_seconds() - elapsed) > 1:
        raise ValueError('Lokale Zeit sprang während der Messung')
    fields = [integer(device[k], 0, 9999) for k in CLOCK]
    fields[1] += 1  # V3 real device: December == 11
    wall = dt.datetime(*fields)
    clock = {'receiver_wall_time': wall.isoformat(), 'local_reference': local.isoformat(),
             'offset_seconds': round((wall - local.replace(tzinfo=None)).total_seconds(), 2),
             'rtt_ms': round(elapsed * 1000, 1)}
    dst = session.read(1002)
    if not set(DST) <= set(dst):
        raise ValueError('Sommerzeitfelder fehlen')
    safe_dst = {k: integer(dst[k], -2147483648, 2147483647) for k in DST}
    ntp = validate_ntp(session.read(1004))
    # Other device values are only compared in RAM, not exported.
    raw = {'device': {k: v for k, v in device.items() if k not in CLOCK},
           'dst': dst, 'ntp': ntp}
    public = {'clock': clock, 'dst': safe_dst, 'ntp': safe_ntp(ntp)}
    return raw, public


def comparison(a, b):
    return {key + '_unchanged': a[key] == b[key] for key in ('device', 'dst', 'ntp')}


def diagnose(connect, user, password, write=False, confirm=lambda preview: ''):
    report = {'version': '1.0', 'mode': 'identical_ntp' if write else 'read_only',
              'write_attempted': False, 'write_ack': None, 'status': 'incomplete'}
    stage = 'baseline'
    try:
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            baseline, report['before'] = snapshot(session)
        if not write:
            report['status'] = 'read_only_ok'
            return report
        stage = 'confirmation'
        answer = confirm(report['before'])
        if answer != CONFIRM:
            report['status'] = 'cancelled_no_write'
            return report
        # Reconnect after human input; check that configuration did not change.
        stage = 'pre_write'
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            current, report['immediately_before'] = snapshot(session)
            report['pre_write_comparison'] = comparison(baseline, current)
            if not all(report['pre_write_comparison'].values()):
                report['status'] = 'changed_before_write_no_write'
                return report
            stage = 'write'
            try:
                report['write_ack'] = session.write_identical(current['ntp'], answer)
            finally:
                report['write_attempted'] = session.write_attempted
            # A rejected or ambiguous write never leads to another write.
            if report['write_ack']['result'] != 0:
                report['status'] = 'write_rejected'
            else:
                report['status'] = 'ack_received'
        stage = 'fresh_readback'
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            after, report['after'] = snapshot(session)
        report['comparison'] = comparison(current, after)
        offset_change = round(report['after']['clock']['offset_seconds'] -
                              report['immediately_before']['clock']['offset_seconds'], 2)
        report['clock_offset_change_seconds'] = offset_change
        if not all(report['comparison'].values()) or abs(offset_change) > 5:
            report['status'] = 'readback_warning'
        elif report['status'] == 'ack_received':
            report['status'] = 'ack_and_identical_readback'
        return report
    except (OSError, EOFError, ValueError, KeyError, ET.ParseError, Rejected, KeyboardInterrupt) as exc:
        report['error_stage'] = stage
        report['error_type'] = type(exc).__name__
        if isinstance(exc, Rejected):
            report['error_result'] = exc.status
        report['status'] = ('write_outcome_uncertain' if report['write_attempted']
                            else 'aborted_no_write')
        return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', required=True, help='Lokale Receiver-Adresse')
    p.add_argument('--user', default='admin')
    p.add_argument('--write-ntp-identical', action='store_true',
                   help='Einmaliger NTP-Schreibtest mit identischen Werten und Bestätigung')
    args = p.parse_args()
    if not sys.stdin.isatty():
        p.error('Interaktives Terminal erforderlich (Passwort/Bestätigung)')
    password = getpass.getpass('Receiver-Passwort: ')
    def confirm(preview):
        print(json.dumps(preview, indent=2, ensure_ascii=False), file=sys.stderr)
        print('NTP-Einstellungen wurden vollständig gelesen. Es werden dieselben Werte geschrieben.',
              file=sys.stderr)
        print('Auch ein identischer NTP-Schreibvorgang kann eine neue Zeitsynchronisation auslösen. '
              'Live-/Wiedergabe-/Exporttabs schließen; erst bei ruhigem Receiver fortfahren.', file=sys.stderr)
        print('Zum Bestätigen exakt eingeben: ' + CONFIRM, file=sys.stderr)
        return input()
    report = diagnose(lambda: socket.create_connection((args.host, 6001), timeout=8),
                      args.user, password, args.write_ntp_identical, confirm)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report['status'] in ('read_only_ok', 'ack_and_identical_readback') else 2


if __name__ == '__main__':
    raise SystemExit(main())
