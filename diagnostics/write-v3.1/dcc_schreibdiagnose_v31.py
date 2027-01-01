#!/usr/bin/env python3
"""DCC Schreibdiagnose V3.1 – Sommerzeit-Kandidat, standardmäßig nur lesen."""
import argparse
import calendar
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
CONFIRM = {'apply': 'SOMMERZEIT KANDIDAT SPEICHERN',
           'restore': 'SOMMERZEIT ORIGINAL WIEDERHERSTELLEN'}
PROFILES = {'apply': (DST_OLD, DST_CANDIDATE),
            'restore': (DST_CANDIDATE, DST_OLD)}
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

    def write_step(self, mode, confirmation):
        if self.write_attempted or mode not in PROFILES or confirmation != CONFIRM[mode]:
            raise ValueError('Schreibschutz')
        old, target = PROFILES[mode]
        if self.dst_read != old or not fixed_ntp(self.ntp_read):
            raise ValueError('Unbekannter Ausgangszustand')
        self.write_attempted = True
        status, body = self._request(1003, xml_body('dst_cfg', target), timeout=30)
        return {'command': 1003, 'result': status, 'payload_bytes': len(body)}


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


def compare(expected, actual):
    return dict(device_unchanged=expected['device'] == actual['device'],
                dst_matches_expected=expected['dst'] == actual['dst'],
                ntp_matches_expected=expected['ntp'] == actual['ntp'])


def fixed_ntp(ntp):
    return bool(ntp and ntp.get('ntp_srv') and
                (ntp.get('tz_hour'), ntp.get('tz_minute'), ntp.get('ntp_enable'),
                 ntp.get('interval')) == ('1', '0', '1', '86400'))


def eligible(raw, public, mode):
    if not winter_reference(public['clock']):
        return 'winter_reference_required'
    if raw['dst'] != PROFILES[mode][0]:
        return 'unexpected_dst_profile'
    if not fixed_ntp(raw['ntp']):
        return 'unexpected_ntp_profile'
    if not near(public['clock']['offset_seconds'], 0):
        return 'unexpected_initial_clock_offset'
    return None


def profile_name(raw):
    if raw['dst'] == DST_OLD:
        return 'original'
    if raw['dst'] == DST_CANDIDATE:
        return 'candidate'
    return 'unknown'


def transition_reference(year, month):
    """Compare the literal fifth Sunday and the last Sunday; NOT firmware emulation."""
    sundays = [day for day in range(1, calendar.monthrange(year, month)[1] + 1)
               if dt.date(year, month, day).weekday() == 6]
    last = dt.date(year, month, sundays[-1])
    # Locate the actual transition in the local tzdata (hourly UTC scan).
    start = dt.datetime(year, month, 1, tzinfo=dt.timezone.utc)
    end = start + dt.timedelta(days=calendar.monthrange(year, month)[1])
    cursor = start
    prev = cursor.astimezone(BERLIN).utcoffset()
    changes = []
    while cursor < end:
        cursor += dt.timedelta(hours=1)
        offset = cursor.astimezone(BERLIN).utcoffset()
        if offset != prev:
            before = (cursor - dt.timedelta(seconds=1)).astimezone(BERLIN)
            after = cursor.astimezone(BERLIN)
            changes.append(dict(utc=cursor.isoformat(), before=before.isoformat(),
                                after=after.isoformat()))
        prev = offset
    return dict(last_sunday=last.isoformat(), sunday_count=len(sundays),
                literal_fifth_sunday=(last.isoformat() if len(sundays) == 5 else None),
                berlin_tzdata_transitions=changes)


def calendar_report(year):
    if not 2000 <= year <= 2096:
        raise ValueError('Jahr außerhalb des Diagnosebereichs (2000–2096)')
    return dict(reference_zone='Europe/Berlin', firmware_semantics_verified=False,
                years=[dict(year=y, march=transition_reference(y, 3),
                            october=transition_reference(y, 10))
                       for y in range(year, year + 4)])


def diagnose(connect, user, password, mode='read', confirm=lambda p: '',
             progress=lambda message: None, sleeper=time.sleep):
    report = dict(version='3.1', mode=mode, write_attempted=False, write_ack=None,
                  status='incomplete', manual_check_required=False,
                  dst_last_semantics_verified=False, dst_end_time_basis_verified=False,
                  clock_set_command_used=False)
    stage = 'baseline'

    def read_new(label):
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            raw, public = snapshot(session)
            report[label] = public
            return raw, public

    def aligned(public):
        c = public['clock']
        return c['system_zone_matches_berlin'] and near(c['offset_seconds'], 0)

    try:
        baseline, preview = read_new('before')
        report['dst_profile_before'] = profile_name(baseline)
        report['clock_aligned_before'] = aligned(preview)
        report['ntp_fixed_profile_before'] = fixed_ntp(baseline['ntp'])
        year = dt.datetime.fromisoformat(preview['clock']['local_reference']).year
        if 2000 <= year <= 2096:
            report['calendar_reference'] = calendar_report(year)
        if mode == 'read':
            report['status'] = 'read_only_ok'
            return report
        if mode not in PROFILES:
            raise ValueError('Unbekannter Modus')
        check = eligible(baseline, preview, mode)
        if check:
            report.update(status='precondition_failed_no_write', reason=check)
            return report
        target = PROFILES[mode][1]
        report['planned'] = dict(dst={k: int(v) for k, v in target.items()})
        report['changed_fields'] = {k: {'from': int(baseline['dst'][k]), 'to': int(target[k])}
                                    for k in DST if baseline['dst'][k] != target[k]}
        stage = 'confirmation'
        answer = confirm({'before': preview, 'planned': report['planned'],
                          'changed_fields': report['changed_fields'],
                          'calendar_reference': report.get('calendar_reference')})
        if answer != CONFIRM[mode]:
            report['status'] = 'cancelled_no_write'
            return report
        stage = 'pre_write'
        with connect() as sock:
            session = Session(sock)
            session.login(user, password)
            current, immediately_before = snapshot(session)
            report['immediately_before'] = immediately_before
            report['pre_write_comparison'] = compare(baseline, current)
            if (not all(report['pre_write_comparison'].values()) or
                eligible(current, immediately_before, mode) or
                not near(immediately_before['clock']['offset_seconds'],
                         preview['clock']['offset_seconds'], 5)):
                report['status'] = 'changed_before_write_no_write'
                return report
            expected = dict(current, dst=dict(target))
            stage = 'write'
            progress('Ein Schreibversuch (1003); anschließend zwei unabhängige Leseabfragen.')
            try:
                report['write_sent_reference'] = dt.datetime.now(BERLIN).isoformat()
                report['write_ack'] = session.write_step(mode, answer)
            finally:
                report['write_attempted'] = session.write_attempted
                report['manual_check_required'] = session.write_attempted

        stage = 'readback'
        actual, public = read_new('after')
        report['comparison'] = compare(expected, actual)
        report['dst_profile_after'] = profile_name(actual)
        report['clock_offset_change_seconds'] = round(public['clock']['offset_seconds'] -
            immediately_before['clock']['offset_seconds'], 2)
        if report['write_ack']['result'] != 0:
            report['status'] = 'write_rejected'
            return report
        if not all(report['comparison'].values()):
            report['status'] = 'unexpected_readback'
            return report
        if (not aligned(public) or not winter_reference(public['clock']) or
                abs(report['clock_offset_change_seconds']) > 5):
            report['status'] = 'dst_saved_clock_warning'
            return report
        stage = 'delayed_readback'
        sleeper(5)
        actual, public = read_new('after_wait')
        report['comparison_after_wait'] = compare(expected, actual)
        report['dst_profile_after_wait'] = profile_name(actual)
        report['clock_offset_change_after_wait_seconds'] = round(public['clock']['offset_seconds'] -
            immediately_before['clock']['offset_seconds'], 2)
        if not all(report['comparison_after_wait'].values()):
            report['status'] = 'unexpected_delayed_readback'
            return report
        if (not aligned(public) or not winter_reference(public['clock']) or
                abs(report['clock_offset_change_after_wait_seconds']) > 5):
            report['status'] = 'dst_saved_clock_warning'
            return report
        if mode == 'apply':
            report.update(status='dst_candidate_saved', manual_check_required=True)
        else:
            report.update(status='dst_original_restored', manual_check_required=False)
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
    p.add_argument('--host', help='Lokale Receiver-Adresse')
    p.add_argument('--user', default='admin')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--apply-dst', action='store_true', help='Sommerzeit-Kandidat speichern')
    group.add_argument('--restore-dst', action='store_true', help='Originalregel wiederherstellen (nur nach Prüfung)')
    group.add_argument('--calendar', type=int, metavar='JAHR', help='Offline-Kalendervergleich für vier Jahre')
    args = p.parse_args()
    if args.calendar is not None:
        try:
            print(json.dumps(calendar_report(args.calendar), indent=2, ensure_ascii=False))
        except ValueError as exc:
            p.error(str(exc))
        return 0
    if not args.host:
        p.error('--host erforderlich außer im Offline-Kalendermodus')
    mode = 'apply' if args.apply_dst else 'restore' if args.restore_dst else 'read'
    if not sys.stdin.isatty():
        p.error('Interaktives Terminal erforderlich')
    password = getpass.getpass('Receiver-Passwort: ')

    def confirm(preview):
        print(json.dumps(preview, indent=2, ensure_ascii=False), file=sys.stderr)
        print('Index 4 bedeutet im Originalclient „Fifth“. Die Firmware-Auslegung '
              'als letzter Sonntag und die Zeitbasis am Ende der Sommerzeit '
              'sind nicht bewiesen. Keine Uhrzeitänderung wird erzwungen. '
              'Die Firmware kann trotzdem ihre Uhr anpassen. Wichtige Aufnahmen '
              'vorher exportieren; Live/Archiv/Export und andere Konfigurationszugriffe schließen.',
              file=sys.stderr)
        print('Änderung bleibt gespeichert. Kein automatischer Rückschreibversuch. '
              'Bestätigen nur mit: ' + CONFIRM[mode], file=sys.stderr)
        return input()

    report = diagnose(lambda: socket.create_connection((args.host, 6001), timeout=8),
                      args.user, password, mode, confirm,
                      lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    print('Ergebnis: ' + report['status'], file=sys.stderr)
    if report['status'] == 'dst_candidate_saved':
        print('Kandidat gespeichert und zweimal zurückgelesen; tatsächliche Umschaltregel bleibt unbewiesen.',
              file=sys.stderr)
    elif report['manual_check_required']:
        print('Nur lesend kontrollieren. Kein weiterer Schreibversuch und keine '
              'erzwungene Uhrzeitkorrektur.', file=sys.stderr)
    return 0 if report['status'] in ('read_only_ok', 'dst_candidate_saved',
                                     'dst_original_restored') else 2


if __name__ == '__main__':
    raise SystemExit(main())
