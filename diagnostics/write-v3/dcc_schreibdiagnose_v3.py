#!/usr/bin/env python3
"""DCC Schreibdiagnose V3 – gestufte Zeitkonfiguration, standardmäßig nur lesen."""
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
CONFIRM = {'dst': 'SOMMERZEIT KANDIDAT SPEICHERN',
           'timezone': 'ZEITZONE KORRIGIEREN'}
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

    def write_step(self, mode, expected, confirmation):
        if self.write_attempted or confirmation != CONFIRM.get(mode) or mode not in CONFIRM:
            raise ValueError('Schreibschutz')
        if mode == 'dst':
            if expected != DST_OLD or self.dst_read != expected:
                raise ValueError('Unbekannter DST-Ausgangszustand')
            cmd, tag, attrs = 1003, 'dst_cfg', DST_CANDIDATE
        else:
            expected = validate_ntp(expected)
            if (self.ntp_read != expected or self.dst_read not in (DST_OLD, DST_CANDIDATE) or
                expected['tz_hour'] != '2' or expected['tz_minute'] != '0' or
                expected['ntp_enable'] != '1' or expected['interval'] != '86400'):
                raise ValueError('Unbekannter NTP-Ausgangszustand')
            cmd, tag, attrs = 1005, 'ntp_cfg', dict(expected, tz_hour='1')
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
    local_system = midpoint.astimezone()
    if abs((after - before).total_seconds() - elapsed) > 1:
        raise ValueError('Lokale Zeit sprang während der Messung')
    fields = [integer(device[k], 0, 9999) for k in CLOCK]
    fields[1] += 1  # V3 real device: December == 11
    wall = dt.datetime(*fields)
    clock = {'receiver_wall_time': wall.isoformat(), 'local_reference': local.isoformat(),
             'offset_seconds': round((wall - local.replace(tzinfo=None)).total_seconds(), 2),
             'rtt_ms': round(elapsed * 1000, 1),
             'system_zone_matches_berlin': local.utcoffset() == local_system.utcoffset(),
             'reference_zone': 'Europe/Berlin'}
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


def winter_reference(clock):
    local = dt.datetime.fromisoformat(clock['local_reference'])
    # Only the unambiguous winter period; not near seasonal transition.
    return (clock['system_zone_matches_berlin'] and local.month in (12, 1, 2)
            and local.utcoffset() == dt.timedelta(hours=1))


def near(value, expected, tolerance=10):
    return abs(value - expected) <= tolerance


def eligible(raw, public, mode):
    if not winter_reference(public['clock']):
        return 'winter_reference_required'
    if raw['dst'] not in ((DST_OLD,) if mode == 'dst' else (DST_OLD, DST_CANDIDATE)):
        return 'unexpected_dst_profile'
    ntp = raw['ntp']
    if (ntp['tz_hour'] not in (('1', '2') if mode == 'dst' else ('2',)) or
            (ntp['tz_minute'], ntp['ntp_enable'], ntp['interval']) != ('0', '1', '86400')):
        return 'unexpected_ntp_profile'
    if not near(public['clock']['offset_seconds'], 3600 if ntp['tz_hour'] == '2' else 0, 15):
        return 'unexpected_initial_clock_offset'
    return None


def compare(expected, actual):
    return dict(device_unchanged=expected['device'] == actual['device'],
                dst_matches_expected=expected['dst'] == actual['dst'],
                ntp_matches_expected=expected['ntp'] == actual['ntp'])


def classify_clock(public):
    offset = public['clock']['offset_seconds']
    if not winter_reference(public['clock']):
        return 'reference_changed'
    if near(offset, 0, 10):
        return 'aligned'
    if near(offset, 3600, 15):
        return 'old_offset'
    return 'unexpected_offset'


def diagnose(connect, user, password, mode='read', confirm=lambda preview: '',
             progress=lambda message: None, poll_seconds=30, sleeper=time.sleep):
    report = dict(version='3.0', mode=mode, write_attempted=False, write_ack=None,
                  status='incomplete', manual_check_required=False,
                  dst_last_semantics_verified=False, clock_set_command_used=False)
    stage = 'baseline'

    def read_new(label):
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            raw, public = snapshot(session)
            report[label] = public
            return raw, public

    try:
        baseline, preview = read_new('before')
        report['clock_state_before'] = classify_clock(preview)
        report['dst_candidate_matches_before'] = baseline['dst'] == DST_CANDIDATE
        report['timezone_target_matches_before'] = (
            baseline['ntp']['tz_hour'], baseline['ntp']['tz_minute']) == ('1', '0')
        if mode == 'read':
            report['status'] = 'read_only_ok'
            return report
        if mode not in CONFIRM:
            raise ValueError('Unbekannter Modus')
        check = eligible(baseline, preview, mode)
        if check:
            report.update(status='precondition_failed_no_write', reason=check)
            return report
        report['planned'] = (dict(dst={k: int(v) for k, v in DST_CANDIDATE.items()})
                             if mode == 'dst' else
                             dict(ntp=safe_ntp(dict(baseline['ntp'], tz_hour='1'))))
        stage = 'confirmation'
        answer = confirm({'before': preview, 'planned': report['planned']})
        if answer != CONFIRM[mode]:
            report['status'] = 'cancelled_no_write'
            return report

        stage = 'pre_write'
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            current, report['immediately_before'] = snapshot(session)
            report['pre_write_comparison'] = compare(baseline, current)
            if (not all(report['pre_write_comparison'].values()) or
                eligible(current, report['immediately_before'], mode) or
                not near(report['immediately_before']['clock']['offset_seconds'],
                         preview['clock']['offset_seconds'], 5)):
                report['status'] = 'changed_before_write_no_write'
                return report
            expected = dict(current)
            if mode == 'dst':
                expected['dst'] = dict(DST_CANDIDATE)
            else:
                expected['ntp'] = dict(current['ntp'], tz_hour='1')
            stage = 'write'
            progress('Ein Schreibversuch; danach unabhängiges Rücklesen.')
            try:
                report['write_sent_reference'] = dt.datetime.now(BERLIN).isoformat()
                report['write_ack'] = session.write_step(mode, current['dst' if mode == 'dst' else 'ntp'], answer)
            finally:
                report['write_attempted'] = session.write_attempted
                report['manual_check_required'] = session.write_attempted

        stage = 'readback'
        actual, public = read_new('after')
        report['comparison'] = compare(expected, actual)
        report['clock_state_after'] = classify_clock(public)
        report['clock_offset_change_seconds'] = round(public['clock']['offset_seconds'] -
            report['immediately_before']['clock']['offset_seconds'], 2)
        if report['write_ack']['result'] != 0:
            report['status'] = 'write_rejected'
            return report
        if not all(report['comparison'].values()):
            report['status'] = 'unexpected_readback'
            return report
        if mode == 'dst':
            if (report['clock_state_after'] != classify_clock(report['immediately_before']) or
                    abs(report['clock_offset_change_seconds']) > 5):
                report['status'] = 'dst_saved_clock_warning'
                return report
            report.update(status='dst_candidate_saved', manual_check_required=True)
            return report

        # NTP may adjust the wall clock asynchronously. Read only, no extra
        # setter, never roll the clock backwards ourselves.
        stage = 'observe_clock'
        report['clock_observations'] = [public['clock']]
        deadline = time.monotonic() + poll_seconds
        # bounded number of polls also when running with an injected test clock
        for i in range(6):
            if report['clock_state_after'] != 'old_offset' or time.monotonic() >= deadline:
                break
            progress('Zeitzone gespeichert; warte auf eigenständigen Zeitabgleich.')
            sleeper(min(5, max(0, deadline - time.monotonic())))
            actual, public = read_new('after')
            report['clock_observations'].append(public['clock'])
            report['comparison'] = compare(expected, actual)
            report['clock_state_after'] = classify_clock(public)
            report['clock_offset_change_seconds'] = round(public['clock']['offset_seconds'] -
                report['immediately_before']['clock']['offset_seconds'], 2)
            if not all(report['comparison'].values()):
                report['status'] = 'unexpected_readback'
                return report
        state = report['clock_state_after']
        if state == 'aligned':
            report.update(status='timezone_saved_clock_aligned', manual_check_required=False)
        elif state == 'old_offset':
            report.update(status='timezone_saved_clock_pending', manual_check_required=True)
        else:
            report['status'] = 'timezone_saved_clock_warning'
        return report
    except (OSError, EOFError, ValueError, KeyError, ET.ParseError,
            Rejected, KeyboardInterrupt) as exc:
        report['error_stage'] = stage
        report['error_type'] = type(exc).__name__
        if isinstance(exc, Rejected):
            report['error_result'] = exc.status
        report['status'] = ('write_outcome_uncertain' if report['write_attempted']
                            else 'aborted_no_write')
        if report['write_attempted']:
            report['manual_check_required'] = True
            try:
                read_new('after_error_read_only')
            except (OSError, EOFError, ValueError, KeyError, ET.ParseError,
                    Rejected, KeyboardInterrupt) as e:
                report['error_readback_type'] = type(e).__name__
        return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', required=True, help='Lokale Receiver-Adresse')
    p.add_argument('--user', default='admin')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--apply-dst', action='store_true', help='Sommerzeit-Kandidat speichern')
    group.add_argument('--apply-timezone', action='store_true', help='NTP-Zeitzone GMT+1 speichern')
    args = p.parse_args()
    mode = 'dst' if args.apply_dst else 'timezone' if args.apply_timezone else 'read'
    if not sys.stdin.isatty():
        p.error('Interaktives Terminal erforderlich')
    password = getpass.getpass('Receiver-Passwort: ')

    def confirm(preview):
        print(json.dumps(preview, indent=2, ensure_ascii=False), file=sys.stderr)
        if mode == 'dst':
            print('Kandidat: letzte Sonntage März/Oktober, Index 4 = Fifth im Client. '
                  'Ob die Firmware damit wirklich den letzten Sonntag berechnet und '
                  '03:00 als Sommerzeit-Ende interpretiert, ist noch nicht bestätigt.', file=sys.stderr)
        else:
            print('Achtung: Eine automatische Zeitkorrektur kann die Uhr um eine Stunde '
                  'zurücksetzen. Aufzeichnungen können überlappende Zeitangaben haben. '
                  'Wichtige Clips vorher exportieren; Live/Archiv/Export und andere '
                  'Konfigurationszugriffe schließen.', file=sys.stderr)
        print('Änderung bleibt gespeichert. Kein automatischer Rückschreibversuch. '
              'Bestätigen nur mit: ' + CONFIRM[mode], file=sys.stderr)
        return input()

    report = diagnose(lambda: socket.create_connection((args.host, 6001), timeout=8),
                      args.user, password, mode, confirm,
                      lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    print('Ergebnis: ' + report['status'], file=sys.stderr)
    if report['status'] == 'dst_candidate_saved':
        print('Sommerzeit-Kandidat gespeichert; tatsächliche Umschaltregel bleibt unbewiesen.', file=sys.stderr)
    elif report['manual_check_required']:
        print('Nur lesend kontrollieren. Kein weiterer Schreibversuch und keine '
              'erzwungene Uhrzeitkorrektur.', file=sys.stderr)
    return 0 if report['status'] in ('read_only_ok', 'dst_candidate_saved',
                                     'timezone_saved_clock_aligned') else 2


if __name__ == '__main__':
    raise SystemExit(main())
