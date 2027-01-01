"""Simulated TCP peer, no Receiver or external network needed."""
import datetime as dt
import json
import socket
import threading
import unittest
import dcc_schreibdiagnose_v2 as d

NTP = dict(ntp_srv='private.example.test', ntp_enable='1', interval=d.ORIGINAL,
           tz_hour='1', tz_minute='0')


class Receiver:
    def __init__(self, mode='ok'):
        self.mode, self.commands, self.connections = mode, [], 0
        self.errors, self.threads, self.writes = [], [], []
        self.ntp = NTP.copy()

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
                            now = dt.datetime.now()
                            if self.mode == 'clock_jump' and number >= 3:
                                now += dt.timedelta(hours=1)
                            v = {k: str(getattr(now, k)) for k in d.CLOCK}
                            v['month'] = str(now.month - 1)
                            v['dvr_name'] = 'private-name'
                            if self.mode == 'device_changed' and number >= 3:
                                v['dvr_name'] = 'other-private-name'
                            result = d.xml_body('dev_cfg', v)
                        elif cmd == 1002:
                            result = d.xml_body('dst_cfg', {k: '0' for k in d.DST})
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
                        elif cmd == 1005:
                            assert body.endswith(b'\0')
                            attrs = d.parse(body, 'ntp_cfg')
                            self.writes.append(attrs)
                            expected = d.TARGET if len(self.writes) == 1 else d.ORIGINAL
                            assert attrs == dict(NTP, interval=expected)
                            if self.mode == 'reject_change' and len(self.writes) == 1:
                                status = 12
                            elif self.mode == 'reject_restore' and len(self.writes) == 2:
                                status = 12
                            elif self.mode == 'ignore_change' and len(self.writes) == 1:
                                pass
                            elif self.mode == 'ignore_restore' and len(self.writes) == 2:
                                pass
                            else:
                                self.ntp = attrs.copy()
                            if self.mode == 'drop_change_ack' and len(self.writes) == 1:
                                return
                            if self.mode == 'drop_restore_ack' and len(self.writes) == 2:
                                return
                            result = b''
                        else:
                            raise AssertionError('unexpected command')
                    sock.sendall(d.H.pack(d.MAGIC, h[1], cmd, 1, 42, 0, status, len(result)) + result)
        except Exception as e:
            self.errors.append(e)

    def run(self, write=True, confirm=d.CONFIRM):
        result = d.diagnose(self.connect, 'admin', 'private-password', write, lambda preview: confirm)
        for t in self.threads:
            t.join(2)
        assert not self.errors, self.errors
        return result


class Tests(unittest.TestCase):
    def test_read_only(self):
        r = Receiver()
        self.assertEqual(r.run(False)['status'], 'read_only_ok')
        self.assertEqual(r.commands, [100, 1000, 1002, 1004])

    def test_complete_reversible(self):
        r = Receiver()
        v = r.run()
        self.assertEqual(v['status'], 'change_and_restore_verified')
        self.assertEqual(r.connections, 4)
        self.assertEqual([x['interval'] for x in r.writes], [d.TARGET, d.ORIGINAL])
        self.assertEqual(r.ntp, NTP)
        self.assertTrue(v['original_verified'])
        self.assertFalse(v['manual_check_required'])
        self.assertEqual(v['change_ack']['result'], 0)
        self.assertEqual(v['restore_ack']['result'], 0)
        self.assertTrue(d.matches(v['comparison_change']))
        self.assertTrue(d.matches(v['comparison_original']))
        self.assertNotIn('private-', json.dumps(v))
        self.assertNotIn('private.example', json.dumps(v))

    def test_cancel(self):
        r = Receiver()
        self.assertEqual(r.run(confirm='nein')['status'], 'cancelled_no_write')
        self.assertEqual(r.writes, [])

    def test_unexpected_initial_value(self):
        r = Receiver()
        r.ntp['interval'] = d.TARGET
        self.assertEqual(r.run()['status'], 'unexpected_initial_interval_no_write')
        self.assertEqual(r.writes, [])

    def test_invalid_schema(self):
        for mode in ('missing', 'extra'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'aborted_no_write')
            self.assertEqual(r.writes, [])

    def test_concurrent_change_before_write(self):
        r = Receiver('race')
        self.assertEqual(r.run()['status'], 'changed_before_write_no_write')
        self.assertEqual(r.writes, [])

    def test_change_rejected(self):
        r = Receiver('reject_change')
        v = r.run()
        self.assertEqual(v['status'], 'change_rejected')
        self.assertTrue(v['original_verified'])
        self.assertEqual(len(r.writes), 1)

    def test_ack_but_not_applied(self):
        r = Receiver('ignore_change')
        v = r.run()
        self.assertEqual(v['status'], 'change_not_applied')
        self.assertTrue(v['original_verified'])
        self.assertEqual(len(r.writes), 1)

    def test_unexpected_readback_prevents_restore(self):
        for mode in ('other_changed', 'device_changed', 'clock_jump'):
            r = Receiver(mode)
            v = r.run()
            self.assertEqual(v['status'], 'unexpected_change_readback')
            self.assertTrue(v['manual_check_required'])
            self.assertEqual(len(r.writes), 1)

    def test_restore_rejected(self):
        r = Receiver('reject_restore')
        v = r.run()
        self.assertEqual(v['status'], 'restore_rejected')
        self.assertTrue(v['manual_check_required'])
        self.assertEqual(len(r.writes), 2)

    def test_restore_ignored(self):
        r = Receiver('ignore_restore')
        v = r.run()
        self.assertEqual(v['status'], 'restore_readback_warning')
        self.assertFalse(v['original_verified'])
        self.assertEqual(len(r.writes), 2)

    def test_change_ack_lost(self):
        r = Receiver('drop_change_ack')
        v = r.run()
        self.assertEqual(v['status'], 'write_outcome_uncertain')
        self.assertEqual(v['after_error_read_only']['ntp']['interval'], int(d.TARGET))
        self.assertTrue(v['manual_check_required'])
        self.assertEqual(len(r.writes), 1)

    def test_restore_ack_lost(self):
        r = Receiver('drop_restore_ack')
        v = r.run()
        self.assertEqual(v['status'], 'write_outcome_uncertain')
        self.assertTrue(v['original_verified'])
        self.assertEqual(len(r.writes), 2)

    def test_write_guard(self):
        s = d.Session(None)
        with self.assertRaises(ValueError):
            s.write_interval(NTP, d.TARGET, d.CONFIRM)
        s.ntp_read = NTP.copy()
        for value, confirmation in ((d.TARGET, 'wrong'), ('3600', d.CONFIRM),
                                    (d.ORIGINAL, d.CONFIRM)):
            with self.assertRaises(ValueError):
                s.write_interval(NTP, value, confirmation)
        with self.assertRaises(ValueError):
            s.write_interval(dict(NTP, tz_hour='2'), d.TARGET, d.CONFIRM)
        with self.assertRaises(ValueError):
            s.read(1001)
        s.write_attempted = True
        with self.assertRaises(ValueError):
            s.write_interval(NTP, d.TARGET, d.CONFIRM)

    def test_invalid_xml(self):
        with self.assertRaises(ValueError):
            d.parse(b'<!DOCTYPE a><Message/>', 'ntp_cfg')


if __name__ == '__main__':
    unittest.main()
