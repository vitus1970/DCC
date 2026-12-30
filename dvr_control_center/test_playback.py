"""Offline unit tests; no receiver/network access (local socketpairs only)."""
import io
import socket
import struct
import threading
import unittest
from unittest.mock import patch
from dcc_playback_probe import (MEDIA, MAGIC, H, MediaParser, Window, Packet,
                                Control, receive_playback, live, frame_rate)
from types import SimpleNamespace
from dcc_file_query_probe_v7 import read, payload
import time


def media_packet(second, kind=0, codec=2, micros=0):
    body = b'\0\0\0\1abc'
    return MEDIA.pack(MAGIC, 0, kind, 0, codec, 0, 1920, 1080,
                      second, micros, len(body))+body


def recv_command(sock):
    deadline = time.monotonic()+3
    h = H.unpack(read(sock, H.size, deadline))
    b = read(sock, h[7], deadline)
    return h, b


class PlaybackTests(unittest.TestCase):
    def test_fragmented_parser(self):
        p = MediaParser()
        raw = media_packet(100)+media_packet(101, 1)
        packets = []
        for b in raw:
            packets.extend(p.feed(bytes([b])))
        self.assertEqual([x.stamp for x in packets], [100000000, 101000000])
        self.assertFalse(p.buf)

    def test_invalid_magic(self):
        with self.assertRaises(ValueError):
            list(MediaParser().feed(b'X'+media_packet(100)[1:]))

    def test_truncated_parser(self):
        p = MediaParser()
        self.assertEqual(list(p.feed(media_packet(100)[:-1])), [])
        self.assertEqual(len(p.buf), len(media_packet(100))-1)

    def test_filter_inclusive_audio_and_keyframe(self):
        w = Window(100, 101, io.BytesIO())
        p = MediaParser()
        raw = (media_packet(99)+media_packet(100,1)+media_packet(100)+
               media_packet(200,2,202)+media_packet(101,1,micros=999999)+
               media_packet(102))
        flags = [w.packet(x) for x in p.feed(raw)]
        self.assertEqual(flags, [False]*5+[True])
        self.assertEqual((w.stats.before,w.stats.skipped_key,w.stats.selected,
                          w.stats.audio,w.stats.after),(1,1,2,1,1))

    def test_format_change(self):
        w = Window(100, 101, io.BytesIO())
        for p in MediaParser().feed(media_packet(100)):
            w.packet(p)
        with self.assertRaises(ValueError):
            for p in MediaParser().feed(media_packet(101,1,1)):
                w.packet(p)

    def test_reverse_video_time(self):
        w = Window(100, 101, io.BytesIO())
        for p in MediaParser().feed(media_packet(101)):
            w.packet(p)
        with self.assertRaises(ValueError):
            for p in MediaParser().feed(media_packet(100,1)):
                w.packet(p)

    def test_live_stop_and_keepalive(self):
        # Complete login/start/303/302 handshake using local socketpairs.
        s, server = socket.socketpair()
        m, mediaserver = socket.socketpair()
        errors, commands = [], []
        def receiver():
            try:
                h,b = recv_command(server)
                commands.append(h[2])
                body = payload('login_reply',login_id=123,data_port=6002)
                server.sendall(H.pack(MAGIC,0,100,1,123,0,0,len(body))+body)
                mediaserver.sendall(H.pack(MAGIC,0,800,0,0,0,0,4)+struct.pack('<I',456))
                h,b = recv_command(server)
                commands.append(h[2])
                server.sendall(H.pack(MAGIC,1,300,1,123,2,0,0))
                h,b = recv_command(mediaserver)
                commands.append(h[2])
                server.sendall(H.pack(MAGIC,7,801,0,0,0,0,0))
                h,b = recv_command(server)
                commands.append(h[2])
                assert h[3]==1
                raw = media_packet(100)+media_packet(102,2,202)+media_packet(101,1)+media_packet(102)+media_packet(103)
                mediaserver.sendall(raw[:13])
                mediaserver.sendall(raw[13:])
                h,b = recv_command(server)
                commands.append(h[2])
                assert h[2]==302
                server.sendall(H.pack(MAGIC,2,302,1,123,2,0,0))
                mediaserver.settimeout(1)
                assert mediaserver.recv(1)==b'', 'Weitere Medienanfrage nach Grenze'
            except BaseException as e:
                errors.append(e)
            finally:
                server.close()
                mediaserver.close()
        t=threading.Thread(target=receiver, daemon=True)
        t.start()
        a=SimpleNamespace(host='offline',user='test',channel=2,seconds=3,
                          interval=.2,requests=3,max_mib=1)
        w=Window(100,101,io.BytesIO())
        with patch('dcc_playback_probe.socket.create_connection',side_effect=[s,m]), patch('dcc_playback_probe.getpass.getpass',return_value='test'):
            result=live(a,100,101,w)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertFalse(errors, errors)
        self.assertEqual(commands,[100,300,303,801,302])
        self.assertEqual((result.selected,result.after,result.requests,result.stop_status),(2,1,1,0))
        self.assertEqual(result.reason,'Aufzeichnungsgrenze')

    def test_request_limit(self):
        s, peer = socket.socketpair()
        m, mp = socket.socketpair()
        with s,peer,m,mp:
            w=Window(100,101,io.BytesIO())
            receive_playback(Control(s,123),m,2,w,2,.02,2,10000)
            self.assertEqual(w.stats.requests,2)
            self.assertEqual(w.stats.reason,'Anfragelimit / keine weiteren Daten')


if __name__ == '__main__':
    unittest.main()
