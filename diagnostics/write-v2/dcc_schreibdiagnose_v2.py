#!/usr/bin/env python3
"""DCC Schreibdiagnose V2 – reversible NTP-Intervallprüfung, standardmäßig nur lesen."""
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
ORIGINAL = '86400'
TARGET = '604800'
CONFIRM = 'NTP INTERVALL TESTEN UND WIEDERHERSTELLEN'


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

    def write_interval(self, expected, target, confirmation):
        """One write per session, only a known interval transition, no other field."""
        if self.write_attempted or confirmation != CONFIRM or self.ntp_read is None:
            raise ValueError('Schreibschutz')
        expected = validate_ntp(expected)
        if expected != self.ntp_read:
            raise ValueError('Schreibschutz: aktueller Datensatz abweichend')
        if (expected['interval'], target) not in ((ORIGINAL, TARGET), (TARGET, ORIGINAL)):
            raise ValueError('Schreibschutz: nur 24 h / 7 Tage')
        attrs = dict(expected, interval=target)
        self.write_attempted = True  # even on send failure; never blindly retry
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


def compare_target(baseline, actual, wanted, base_public, actual_public):
    """Compare every field, including sensitive values in RAM; report only booleans."""
    baseline_ntp = baseline['ntp']
    expect = dict(baseline_ntp, interval=wanted)
    delta = round(actual_public['clock']['offset_seconds'] -
                  base_public['clock']['offset_seconds'], 2)
    return {
        'device_unchanged': baseline['device'] == actual['device'],
        'dst_unchanged': baseline['dst'] == actual['dst'],
        'other_ntp_fields_unchanged': all(actual['ntp'][k] == baseline_ntp[k]
                                         for k in NTP if k != 'interval'),
        'interval_as_expected': actual['ntp']['interval'] == wanted,
        'ntp_matches_expected': actual['ntp'] == expect,
        'clock_offset_change_seconds': delta,
        'clock_stable': abs(delta) <= 5,
    }


def matches(result):
    return all(v for k, v in result.items() if k != 'clock_offset_change_seconds')


def diagnose(connect, user, password, write=False, confirm=lambda preview: '',
             progress=lambda message: None):
    report = {
        'version': '2.0', 'mode': 'reversible_interval' if write else 'read_only',
        'original_interval_seconds': int(ORIGINAL),
        'test_interval_seconds': int(TARGET),
        'change_attempted': False, 'change_ack': None,
        'restore_attempted': False, 'restore_ack': None,
        'original_verified': False, 'manual_check_required': False,
        'status': 'incomplete',
    }
    stage = 'baseline'

    def read_new(label):
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            raw, public = snapshot(session)
            report[label] = public
            return raw, public

    def send_once(session, attrs, value, kind):
        try:
            report[kind + '_ack'] = session.write_interval(attrs, value, answer)
        finally:
            report[kind + '_attempted'] = session.write_attempted
            if session.write_attempted:
                report['manual_check_required'] = True
                report['original_verified'] = False

    def verify_original(raw, public):
        result = compare_target(current, raw, ORIGINAL, report['immediately_before'], public)
        report['comparison_original'] = result
        # Original settings can be verified even if a clock jump needs investigation.
        report['original_verified'] = all(result[k] for k in (
            'device_unchanged', 'dst_unchanged', 'ntp_matches_expected'))
        report['manual_check_required'] = not matches(result)
        return result

    try:
        baseline, preview = read_new('before')
        if not write:
            report['status'] = 'read_only_ok'
            return report
        if baseline['ntp']['interval'] != ORIGINAL:
            report['status'] = 'unexpected_initial_interval_no_write'
            return report
        stage = 'confirmation'
        answer = confirm(preview)
        if answer != CONFIRM:
            report['status'] = 'cancelled_no_write'
            return report

        stage = 'pre_write'
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            current, report['immediately_before'] = snapshot(session)
            report['pre_write_comparison'] = compare_target(
                baseline, current, ORIGINAL, preview, report['immediately_before'])
            if not matches(report['pre_write_comparison']):
                report['status'] = 'changed_before_write_no_write'
                return report
            stage = 'change'
            progress('Schritt 1: Intervall 24 h → 7 Tage; genau ein Schreibversuch.')
            send_once(session, current['ntp'], TARGET, 'change')

        # On a negative ACK: verify by reading, never proceed to another write.
        if report['change_ack']['result'] != 0:
            stage = 'readback_after_rejection'
            raw, public = read_new('after_change')
            verify_original(raw, public)
            report['status'] = 'change_rejected'
            return report

        stage = 'readback_change'
        # Fresh connection proves that we are not reading the old session cache.
        # Read all fields and restore on the same connection only after exact match.
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            changed, report['after_change'] = snapshot(session)
            report['comparison_change'] = compare_target(
                current, changed, TARGET, report['immediately_before'], report['after_change'])
            if not matches(report['comparison_change']):
                check = verify_original(changed, report['after_change'])
                report['status'] = ('change_not_applied' if matches(check)
                                    else 'unexpected_change_readback')
                return report

            stage = 'restore'
            progress('Schritt 2: 7 Tage bestätigt; ursprüngliche 24 h wiederherstellen.')
            send_once(session, changed['ntp'], ORIGINAL, 'restore')

        stage = 'readback_restore'
        final, public = read_new('after_restore')
        check = verify_original(final, public)
        if report['restore_ack']['result'] != 0:
            report['status'] = 'restore_rejected'
        elif not matches(check):
            report['status'] = 'restore_readback_warning'
        else:
            report['status'] = 'change_and_restore_verified'
        return report

    except (OSError, EOFError, ValueError, KeyError, ET.ParseError,
            Rejected, KeyboardInterrupt) as exc:
        report['error_stage'] = stage
        report['error_type'] = type(exc).__name__
        if isinstance(exc, Rejected):
            report['error_result'] = exc.status
        if not report['change_attempted']:
            report['status'] = 'aborted_no_write'
            return report

        # A lost ACK is not evidence that the write failed. Use at most one
        # fresh read-only check, never another write, even on Ctrl-C.
        report['status'] = 'write_outcome_uncertain'
        report['manual_check_required'] = True
        try:
            raw, public = read_new('after_error_read_only')
            verify_original(raw, public)
        except (OSError, EOFError, ValueError, KeyError, ET.ParseError,
                Rejected, KeyboardInterrupt) as read_exc:
            report['error_readback_type'] = type(read_exc).__name__
        return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', required=True, help='Lokale Receiver-Adresse')
    p.add_argument('--user', default='admin')
    p.add_argument('--test-interval', action='store_true',
                   help='24 h → 7 Tage → 24 h; explizite Bestätigung beider Schritte')
    args = p.parse_args()
    if not sys.stdin.isatty():
        p.error('Interaktives Terminal erforderlich (Passwort/Bestätigung)')
    password = getpass.getpass('Receiver-Passwort: ')

    def confirm(preview):
        print(json.dumps(preview, indent=2, ensure_ascii=False), file=sys.stderr)
        print('Test: 86400 → 604800 → 86400 Sekunden. Nur das Intervall wird geändert.',
              file=sys.stderr)
        print('Beide Schreibschritte werden mit dieser Bestätigung freigegeben. '
              'NTP kann sich dabei neu synchronisieren; keine parallelen Receiver-Zugriffe. '
              'Terminal und Netzwerk bis zum Ende offen lassen.', file=sys.stderr)
        print('Zum Bestätigen exakt eingeben: ' + CONFIRM, file=sys.stderr)
        return input()

    report = diagnose(lambda: socket.create_connection((args.host, 6001), timeout=8),
                      args.user, password, args.test_interval, confirm,
                      lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    print('Ergebnis: ' + report['status'], file=sys.stderr)
    if report['manual_check_required']:
        print('ACHTUNG: Testzustand nicht vollständig geklärt. Nur lesend prüfen; '
              'ggf. ursprüngliches 24-h-Intervall am lokalen Receiver-Menü wiederherstellen. '
              'Den Schreibtest nicht erneut starten.', file=sys.stderr)
    return 0 if report['status'] in ('read_only_ok', 'change_and_restore_verified') else 2


if __name__ == '__main__':
    raise SystemExit(main())
