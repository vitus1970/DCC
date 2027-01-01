"""Simulated TCP peer, no Receiver or external network needed."""
import datetime as dt
import json
import socket
import threading
import unittest
from unittest.mock import patch
import dcc_schreibdiagnose_v3 as d

NTP = dict(ntp_srv='private.example.test', ntp_enable='1', interval='86400',
           tz_hour='2', tz_minute='0')


class Receiver:
    def __init__(self, mode='ok'):
        self.mode, self.commands, self.connections = mode, [], 0
        self.errors, self.threads, self.writes = [], [], []
        self.ntp = NTP.copy()
        self.dst = d.DST_OLD.copy()

    def connect(self):
        client, server = socket.socketpair()
        self.connections += 1
        t = threading.Thread(target=self.serve, args=(server, self.connections), daemon=True)
        self.threads.append(t)
        t.start()
        return client

    def serve(self, sock, number):
        try:
            with sock:
                while True:
                    deadline = d.time.monotonic() + 5
                    try:
                        h = d.H.unpack(d.recv_exact(sock, d.H.size, deadline))
                    except EOFError:
                        return
                    body = d.recv_exact(sock, h[7], deadline)
                    assert h[0] == d.MAGIC and h[5:7] == (0, 0)
                    cmd = h[2]
                    self.commands.append(cmd)
                    status = 0
                    if cmd == 100:
                        assert h[4] == 0
                        assert d.parse(body, 'login_request')['password'] == 'private-password'
                        result = d.xml_body('login_reply', {'login_id': '42'})
                    else:
                        assert h[4] == 42 and h[3] == 0
                        if cmd == 1000:
                            now = dt.datetime.now(d.BERLIN).replace(tzinfo=None)
                            offset = int(self.ntp['tz_hour']) - 1
                            if self.mode == 'pending' or (self.mode == 'delayed' and number < 5):
                                offset = 1
                            now += dt.timedelta(hours=offset)
                            if self.mode == 'clock_jump' and number >= 3:
                                now += dt.timedelta(hours=1)
                            v = {k: str(getattr(now, k)) for k in d.CLOCK}
                            v['month'] = str(now.month - 1)
                            v['dvr_name'] = 'private-name'
                            if self.mode == 'device_changed' and number >= 3:
                                v['dvr_name'] = 'other-private-name'
                            result = d.xml_body('dev_cfg', v)
                        elif cmd == 1002:
                            result = d.xml_body('dst_cfg', self.dst)
                        elif cmd == 1004:
                            v = self.ntp.copy()
                            if self.mode == 'missing':
                                del v['tz_hour']
                            if self.mode == 'extra':
                                v['unknown'] = '1'
                            if self.mode == 'race' and number == 2:
                                v['ntp_srv'] = 'different.example.test'
                            if self.mode == 'other_changed' and number >= 3:
                                v['ntp_srv'] = 'different.example.test'
                            result = d.xml_body('ntp_cfg', v)
                        elif cmd in (1003, 1005):
                            assert body.endswith(b'\0')
                            attrs = d.parse(body, 'dst_cfg' if cmd == 1003 else 'ntp_cfg')
                            self.writes.append((cmd, attrs))
                            assert attrs == (d.DST_CANDIDATE if cmd == 1003 else dict(self.ntp, tz_hour='1'))
                            if self.mode == 'reject':
                                status = 12
                            elif self.mode != 'ignore':
                                if cmd == 1003:
                                    self.dst = attrs.copy()
                                else:
                                    self.ntp = attrs.copy()
                            if self.mode == 'drop_ack':
                                return
                            result = b''
                        else:
                            raise AssertionError('unexpected command')
                    sock.sendall(d.H.pack(d.MAGIC, h[1], cmd, 1, 42, 0, status, len(result)) + result)
        except Exception as e:
            self.errors.append(e)

    def run(self, mode='timezone', confirm=None, poll=0):
        with patch.object(d, 'winter_reference', return_value=True):
            result = d.diagnose(self.connect, 'admin', 'private-password', mode,
                                lambda preview: d.CONFIRM.get(mode, '') if confirm is None else confirm,
                                poll_seconds=poll, sleeper=lambda _: None)
        for t in self.threads:
            t.join(2)
        assert not self.errors, self.errors
        return result


class Tests(unittest.TestCase):
    def test_read_only(self):
        r = Receiver()
        self.assertEqual(r.run('read')['status'], 'read_only_ok')
        self.assertEqual(r.commands, [100, 1000, 1002, 1004])

    def test_timezone(self):
        r = Receiver()
        v = r.run()
        self.assertEqual(v['status'], 'timezone_saved_clock_aligned')
        self.assertEqual(r.writes, [(1005, dict(NTP, tz_hour='1'))])
        self.assertEqual(r.dst, d.DST_OLD)
        self.assertTrue(all(v['comparison'].values()))
        self.assertNotIn('private', json.dumps(v))

    def test_dst_independent_after_timezone(self):
        r = Receiver()
        r.ntp['tz_hour'] = '1'
        v = r.run('dst')
        self.assertEqual(v['status'], 'dst_candidate_saved')
        self.assertEqual(r.writes, [(1003, d.DST_CANDIDATE)])
        self.assertFalse(v['dst_last_semantics_verified'])
        self.assertTrue(v['manual_check_required'])
        self.assertEqual(r.ntp['tz_hour'], '1')

    def test_dst_before_timezone(self):
        r = Receiver()
        self.assertEqual(r.run('dst')['status'], 'dst_candidate_saved')
        self.assertEqual(r.run()['status'], 'timezone_saved_clock_aligned')

    def test_cancel(self):
        r = Receiver()
        self.assertEqual(r.run(confirm='nein')['status'], 'cancelled_no_write')
        self.assertEqual(r.writes, [])

    def test_unknown_dst(self):
        r = Receiver()
        r.dst['end_week_index'] = '3'
        self.assertEqual(r.run()['status'], 'precondition_failed_no_write')
        self.assertEqual(r.writes, [])

    def test_no_repeat(self):
        r = Receiver()
        r.ntp['tz_hour'] = '1'
        self.assertEqual(r.run()['status'], 'precondition_failed_no_write')
        self.assertEqual(r.writes, [])

    def test_invalid_schema(self):
        for mode in ('missing', 'extra'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'aborted_no_write')
            self.assertEqual(r.writes, [])

    def test_race(self):
        r = Receiver('race')
        self.assertEqual(r.run()['status'], 'changed_before_write_no_write')
        self.assertEqual(r.writes, [])

    def test_reject(self):
        r = Receiver('reject')
        self.assertEqual(r.run()['status'], 'write_rejected')
        self.assertEqual(len(r.writes), 1)

    def test_ignored_write(self):
        r = Receiver('ignore')
        self.assertEqual(r.run()['status'], 'unexpected_readback')
        self.assertEqual(len(r.writes), 1)

    def test_lost_ack(self):
        r = Receiver('drop_ack')
        v = r.run()
        self.assertEqual(v['status'], 'write_outcome_uncertain')
        self.assertTrue(v['manual_check_required'])
        self.assertIn('after_error_read_only', v)
        self.assertEqual(len(r.writes), 1)

    def test_other_changed(self):
        for mode in ('other_changed', 'device_changed'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'unexpected_readback')
            self.assertEqual(len(r.writes), 1)

    def test_pending(self):
        r = Receiver('pending')
        self.assertEqual(r.run()['status'], 'timezone_saved_clock_pending')
        self.assertEqual(len(r.writes), 1)

    def test_delayed(self):
        r = Receiver('delayed')
        self.assertEqual(r.run(poll=30)['status'], 'timezone_saved_clock_aligned')
        self.assertEqual(len(r.writes), 1)

    def test_clock_warning(self):
        r = Receiver('clock_jump')
        r.ntp['tz_hour'] = '1'
        self.assertEqual(r.run('dst')['status'], 'dst_saved_clock_warning')

    def test_winter_guard(self):
        self.assertTrue(d.winter_reference(dict(local_reference='2027-01-01T10:00:00+01:00', system_zone_matches_berlin=True)))
        self.assertFalse(d.winter_reference(dict(local_reference='2027-07-01T10:00:00+02:00', system_zone_matches_berlin=True)))
        self.assertFalse(d.winter_reference(dict(local_reference='2027-01-01T10:00:00+01:00', system_zone_matches_berlin=False)))

    def test_unknown_command(self):
        with self.assertRaises(ValueError):
            d.Session(None).read(1001)


if __name__ == '__main__':
    unittest.main()
