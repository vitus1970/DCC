#!/usr/bin/env python3
"""DCC Playback Diagnose V3 – lokale, nur lesende Wiedergabe und MP4-Export."""
import argparse
import contextlib
import getpass
import json
import math
import os
from pathlib import Path
import select
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from dcc_file_query_probe_v7 import H, MAGIC, payload, send, read, reply
from dcc_recordings import parse_packet

MEDIA = struct.Struct('<11I')
MAX_PAYLOAD = 16 * 1024 * 1024
DEFAULT_START, DEFAULT_END = 1797897601, 1797897640
CODECS = {1: 'h264', 2: 'hevc'}


@dataclass(frozen=True)
class Packet:
    kind: int
    codec: int
    width: int
    height: int
    stamp: int
    data: bytes


class PlaybackTerminal(Exception):
    def __init__(self,status):self.status=status

class MediaParser:
    def __init__(self):
        self.buf = bytearray()

    def feed(self, chunk):
        self.buf.extend(chunk)
        while len(self.buf)>=32:
            # Protocol header is 32 bytes; media header is 44. Recognize only exact command 303 reply.
            c=H.unpack_from(self.buf)
            if c[0]==MAGIC and c[2]==303 and c[3]==1 and c[7]==0:
                del self.buf[:32]
                raise PlaybackTerminal(c[6])
            if len(self.buf)<MEDIA.size:break
            h = MEDIA.unpack_from(self.buf)
            if h[0] != MAGIC or h[10] > MAX_PAYLOAD or h[10] == 0:
                raise ValueError(f'Ungueltiger Medienheader (magic_ok={h[0]==MAGIC}, typ={h[2]}, laenge={h[10]})')
            size = MEDIA.size + h[10]
            if len(self.buf) < size:
                break
            packet = Packet(h[2], h[4], h[6], h[7],
                            h[8]*1_000_000+h[9], bytes(self.buf[44:size]))
            del self.buf[:size]
            if h[9] >= 1_000_000:
                raise ValueError('Ungueltiger Medienzeitstempel')
            yield packet


@dataclass
class Stats:
    packets: int = 0
    received: int = 0
    video: int = 0
    audio: int = 0
    other: int = 0
    before: int = 0
    after: int = 0
    skipped_key: int = 0
    selected: int = 0
    keyframes: int = 0
    payload_bytes: int = 0
    first: int = None
    last: int = None
    next_video: int = None
    requests: int = 0
    rest: int = 0
    unprocessed: int = 0
    reason: str = ''
    stop_status: int = None
    codec: str = ''
    width: int = 0
    height: int = 0
    intervals: list = field(default_factory=list, repr=False)


class Window:
    """Whole seconds from recording catalog; upper bound is exclusive end+1."""
    def __init__(self, start, end, target):
        self.start = start*1_000_000
        self.end = (end+1)*1_000_000
        self.target = target
        self.stats = Stats()
        self.previous_video = None

    def packet(self, p):
        s = self.stats
        s.packets += 1
        if p.kind == 2:
            s.audio += 1
            return False
        if p.kind not in (0, 1):
            s.other += 1
            return False
        s.video += 1
        if self.previous_video is not None and p.stamp < self.previous_video:
            raise ValueError('Videozeit laeuft rueckwaerts; sichere Grenze nicht bestimmbar')
        self.previous_video = p.stamp
        if p.stamp < self.start:
            s.before += 1
            return False
        if p.stamp >= self.end:
            s.after += 1
            if s.next_video is None:
                s.next_video = p.stamp
            return True
        if p.codec not in CODECS or not p.width or not p.height:
            raise ValueError('Unbekanntes Videoformat')
        if not s.selected and p.kind != 0:
            s.skipped_key += 1
            return False
        if not s.selected:
            if not p.data.startswith((b'\0\0\1', b'\0\0\0\1')):
                raise ValueError('Erstes Schluesselbild nicht Annex-B')
            s.first = p.stamp
            s.codec, s.width, s.height = CODECS[p.codec], p.width, p.height
        elif (s.codec, s.width, s.height) != (CODECS[p.codec], p.width, p.height):
            raise ValueError('Formatwechsel im Zeitfenster')
        if s.last is not None and p.stamp > s.last:
            s.intervals.append(p.stamp-s.last)
        s.last = p.stamp
        s.selected += 1
        s.keyframes += p.kind == 0
        s.payload_bytes += len(p.data)
        self.target.write(p.data)
        return False


def offline(path, window):
    parser = MediaParser()
    s = window.stats
    with open(path, 'rb') as f:
        while chunk := f.read(65536):
            s.received += len(chunk)
            for packet in parser.feed(chunk):
                window.packet(packet)
    s.rest = len(parser.buf)
    s.reason = 'Aufzeichnungsgrenze' if s.after else 'Dateiende ohne Folgevideo'
    if s.rest:
        raise ValueError(f'BIN enthaelt {s.rest} unvollstaendige Restbytes')
    return s


class Control:
    def __init__(self, sock, sid):
        self.sock, self.sid = sock, sid
        self.buf = bytearray()

    def feed(self, chunk):
        self.buf.extend(chunk)
        replies = []
        while len(self.buf) >= H.size:
            h = H.unpack_from(self.buf)
            if h[0] != MAGIC or h[7] > 2_000_000:
                raise ValueError('Ungueltiger Steuerheader')
            if len(self.buf) < H.size+h[7]:
                break
            del self.buf[:H.size+h[7]]
            if h[2:4] == (801, 0):
                send(self.sock, h[1], 801, self.sid, 0, typ=1)
            else:
                replies.append(h)
        return replies

    def wait_stop(self):
        deadline = time.monotonic()+5
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.sock], [], [], max(0, deadline-time.monotonic()))
            if not ready:
                break
            chunk = self.sock.recv(65536)
            if not chunk:
                break
            for h in self.feed(chunk):
                if (h[1], h[2], h[3]) == (2, 302, 1):
                    return h[6]
        return None


def receive_playback(control, media, mask, window, seconds, interval, requests, max_bytes, cancel=None, pacing=None):
    """Stop as soon as the first VIDEO exceeds the inclusive end second."""
    s = window.stats
    parser = MediaParser()
    if hasattr(window.target, 'control'):
        window.target.control = control
    deadline = time.monotonic()+seconds
    last = time.monotonic()
    last_media=last
    if cancel is not None and cancel.is_set():
        s.reason = 'Abbruch'
        return
    send(media, 0, 303, control.sid, mask, struct.pack('<I', 0))
    s.requests = 1
    try:
        while True:
            now = time.monotonic()
            if cancel is not None and cancel.is_set():
                s.reason = 'Abbruch'
                break
            if now >= deadline:
                s.reason = 'Zeitlimit'
                break
            if s.received >= max_bytes:
                s.reason = 'Byte-Limit'
                break
            # Dynamic quiet interval after last media byte: no speculative protocol commands.
            wait=float(pacing()) if pacing else interval
            # If no reply arrives for two seconds, fall back to the proven 1 s pace.
            if pacing and now-last_media>2: wait=max(wait,1.0)
            ready, _, _ = select.select([control.sock, media], [], [], min(.05 if pacing else .2, deadline-now,max(.001,wait-(now-last))))
            for conn in ready:
                n = min(65536, max_bytes-s.received) if conn is media else 65536
                chunk = conn.recv(n)
                if not chunk:
                    s.reason = 'Medien-EOF' if conn is media else 'Steuer-EOF'
                    return
                if conn is control.sock:
                    control.feed(chunk)
                    continue
                s.received += len(chunk)
                last = time.monotonic();last_media=last
                for packet in parser.feed(chunk):
                    if window.packet(packet):
                        s.reason = 'Aufzeichnungsgrenze'
                        return
            if time.monotonic()-last >= wait:
                if s.requests >= requests:
                    s.reason = 'Anfragelimit / keine weiteren Daten'
                    break
                send(media, 0, 303, control.sid, mask, struct.pack('<I', 0))
                s.requests += 1
                last = time.monotonic()
    except PlaybackTerminal as terminal:
        # Never silently classify an early or unknown status as successful.
        if terminal.status==0xffffffff and s.selected and s.last is not None and s.last>=window.end-1000000 and not parser.buf:
            s.reason='Aufzeichnungsgrenze'
        else:
            raise ValueError(f'303 Medienantwort Status {terminal.status}; Aufzeichnungsgrenze nicht belegt')
    finally:
        if s.reason == 'Aufzeichnungsgrenze':
            s.unprocessed = len(parser.buf)
        else:
            s.rest = len(parser.buf)


def live(a, start, end, window, password=None, cancel=None):
    if password is None:
        password = getpass.getpass('DVR-Passwort: ')
    mask = 1 << (a.channel-1)
    with contextlib.ExitStack() as stack:
        sock = stack.enter_context(socket.create_connection((a.host, 6001), 8))
        send(sock, 0, 100, 0, 0, payload('login_request', username=a.user, password=password))
        status, b = reply(sock, 0, 100, 0)
        if status:
            raise ValueError(f'Login fehlgeschlagen: {status}')
        node = ET.fromstring(b.rstrip(b'\0')).find('Header/login_reply')
        sid = int(node.attrib['login_id'])
        media = stack.enter_context(socket.create_connection((a.host, int(node.get('data_port', '6002'))), 8))
        deadline = time.monotonic()+8
        h = H.unpack(read(media, 32, deadline))
        if h[0] != MAGIC or h[2] != 800 or h[6] or h[7] != 4:
            raise ValueError('Medienheader ungueltig')
        msid = struct.unpack('<I', read(media, 4, deadline))[0]
        control = Control(sock, sid)
        if cancel is not None and cancel.is_set():
            window.stats.reason = 'Abbruch'
            return window.stats
        print(f'TX 300 Kamera={a.channel}, Start={start}, Ende={end}')
        try:
            send(sock, 1, 300, sid, mask, payload('start_playback_request',
                 socket=msid & 65535, start_time=start, stop_time=end))
            status, _ = reply(sock, 1, 300, sid)
            if status:
                raise ValueError(f'300 Status {status}')
            sock.settimeout(3)
            media.settimeout(3)
            receive_playback(control, media, mask, window, a.seconds,
                             a.interval, a.requests, a.max_mib*1024*1024, cancel, getattr(a,"pacing",None))
        finally:
            try:
                print('TX 302 Stop')
                sock.settimeout(3)
                send(sock, 2, 302, sid, mask)
                window.stats.stop_status = control.wait_stop()
                print(f"Playback 302-Status: {window.stats.stop_status}", flush=True)
            except (OSError, EOFError, ValueError):
                print('Stop nicht bestaetigt')
    return window.stats


def frame_rate(s, override):
    if override is not None:
        return override
    if not s.intervals:
        return 10.0
    measured = 1_000_000/statistics.median(s.intervals)
    common = min([1, 2, 3, 5, 6, 8, 10, 12, 12.5, 15, 20, 24, 25, 30, 50, 60],
                 key=lambda f: abs(f-measured))
    return common if abs(common-measured)/measured < .05 else round(measured, 3)


def export(raw, target, s, fps):
    """Stream copy, verify output frame count and format before publishing."""
    if not s.selected:
        raise ValueError('Keine exportierbaren Videobilder im Zeitfenster')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise ValueError('ffmpeg und ffprobe erforderlich')
    if target.exists():
        raise FileExistsError(f'Zieldatei existiert: {target}')
    with tempfile.TemporaryDirectory(prefix='.dcc_mp4_', dir=target.parent) as tmp:
        interim = Path(tmp)/'video.mp4'
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', s.codec,
               '-r', str(fps), '-i', str(raw), '-map', '0:v:0', '-an',
               '-c:v', 'copy', '-tag:v', 'hvc1' if s.codec=='hevc' else 'avc1',
               '-movflags', '+faststart', str(interim)]
        subprocess.run(cmd, check=True, timeout=180)
        meta = json.loads(subprocess.check_output(
            ['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0',
             '-show_entries', 'stream=codec_name,width,height,nb_read_frames,duration',
             '-of', 'json', str(interim)], timeout=180))['streams'][0]
        if (meta['codec_name'], meta['width'], meta['height'], int(meta['nb_read_frames'])) != (
                s.codec, s.width, s.height, s.selected):
            raise ValueError('MP4-Pruefung: Format oder Bildanzahl stimmt nicht')
        # Atomic no-overwrite publication, on the same filesystem.
        os.link(interim, target)
    return meta


def stamp(value):
    return '-' if value is None else f'{value//1_000_000}.{value%1_000_000:06d}'


def report(s, fps, meta=None):
    print('\n=== DCC Playback Diagnose V3 ===')
    print(f'Stoppgrund: {s.reason} | 303-Anfragen: {s.requests} | 302-Status: {s.stop_status}')
    print(f'Empfangen: {s.received} Bytes | Pakete: {s.packets} | Restbytes: {s.rest} | bewusst unverarbeitet: {s.unprocessed}')
    print(f'Video: {s.video} | Audio ignoriert: {s.audio} | Sonstige: {s.other}')
    print(f'Vor Start: {s.before} | Nach Ende: {s.after} | Vor erstem Keyframe: {s.skipped_key}')
    print(f'Export: {s.selected} Bilder ({s.keyframes} I), {s.codec} {s.width}x{s.height}, {s.payload_bytes} Bytes, {fps:g} fps')
    print(f'Erstes/letztes Video: {stamp(s.first)} / {stamp(s.last)} | Erstes Folgevideo: {stamp(s.next_video)}')
    if meta:
        print(f'MP4 geprueft: {meta["nb_read_frames"]} Bilder, {meta.get("duration", "?")} s')
    if s.reason != 'Aufzeichnungsgrenze':
        print('HINWEIS: Ende nicht durch Folgevideo bestaetigt; Export ggf. unvollstaendig.')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='192.0.2.10')
    p.add_argument('--user', default='admin')
    p.add_argument('--channel', type=int, choices=range(1,9), default=2)
    p.add_argument('--start', type=int, help='DVR-Protokollsekunde, inklusiv')
    p.add_argument('--end', type=int, help='DVR-Protokollsekunde, inklusiv')
    p.add_argument('--recordings', type=Path, help='701 BIN-Datei mit Aufzeichnungsliste')
    p.add_argument('--record', type=int, help='Eintrag in 701 BIN (1-basiert)')
    p.add_argument('--list', action='store_true', help='Nur Aufzeichnungsliste anzeigen, offline')
    p.add_argument('--offline', type=Path, help='Vorhandene Playback-BIN analysieren, ohne Netzwerk')
    p.add_argument('--seconds', type=int, default=90, help='Maximale Empfangsdauer live')
    p.add_argument('--interval', type=float, default=1.0)
    p.add_argument('--requests', type=int, default=100)
    p.add_argument('--max-mib', type=int, default=64)
    p.add_argument('--fps', type=float, help='MP4-Bildrate, sonst aus Videozeitstempeln geschaetzt')
    p.add_argument('--output', type=Path, default=Path('dcc_playback_v3.mp4'))
    p.add_argument('--no-export', action='store_true', help='Nur Statistik, kein MP4')
    a = p.parse_args(argv)
    if not (1<=a.seconds<=600 and .2<=a.interval<=10 and 1<=a.requests<=600 and 1<=a.max_mib<=512):
        p.error('Ungueltige Live-Limits')
    if a.fps is not None and not (math.isfinite(a.fps) and 1<=a.fps<=120):
        p.error('FPS muss zwischen 1 und 120 liegen')
    start, end = a.start, a.end
    if a.recordings:
        rows = parse_packet(a.recordings.read_bytes())
        if a.list:
            for i, row in enumerate(rows, 1):
                print(f'{i:3} | {row.start_time} – {row.stop_time} | Typ {row.type} | {row.size} Bytes')
            return 0
        index = a.record if a.record is not None else 1
        if not 1<=index<=len(rows):
            p.error('Aufzeichnungsnummer ungueltig')
        row = rows[index-1]
        start = row.start_time if start is None else start
        end = row.stop_time if end is None else end
        if not row.start_time<=start<=end<=row.stop_time:
            p.error('Zeitfilter ausserhalb der gewaehlten Aufzeichnung')
        print(f'Aufzeichnung {index}: {row.start_time} – {row.stop_time}')
    elif a.record is not None or a.list:
        p.error('--record bzw. --list erfordert --recordings')
    elif (start is None) != (end is None):
        p.error('--start und --end gemeinsam angeben')
    start = DEFAULT_START if start is None else start
    end = DEFAULT_END if end is None else end
    if not 0<start<=end<2147483648:
        p.error('Ungueltiger Zeitbereich')
    if not a.no_export:
        if a.output.suffix.lower() != '.mp4' or a.output.exists() or not a.output.parent.is_dir():
            p.error('Neue MP4-Zieldatei in bestehendem Verzeichnis angeben')
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            p.error('ffmpeg und ffprobe erforderlich')
    print(f'Zeitfilter: {start} bis {end} (einschliesslich Endsekunde)')
    with tempfile.TemporaryDirectory(prefix='dcc_playback_') as tmp:
        raw = Path(tmp)/'video.annexb'
        with raw.open('wb') as target:
            window = Window(start, end, target)
            if a.offline:
                s = offline(a.offline, window)
            else:
                s = live(a, start, end, window)
        fps = frame_rate(s, a.fps)
        if not a.offline and s.stop_status != 0:
            print('WARNUNG: 302 nicht erfolgreich bestaetigt.', file=sys.stderr)
        meta = None
        try:
            if not a.no_export:
                meta = export(raw, a.output, s, fps)
                print(f'MP4: {a.output}')
        finally:
            report(s, fps, meta)
        return 0 if s.reason == 'Aufzeichnungsgrenze' and (a.offline or s.stop_status == 0) else 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nAbbruch durch Benutzer.', file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, EOFError, ET.ParseError, KeyError, AttributeError,
            struct.error, subprocess.SubprocessError) as exc:
        print(f'Diagnose fehlgeschlagen: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(1)
