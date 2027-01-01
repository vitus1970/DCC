"""Offline tests using a synthetic Receiver on socketpair; no real network."""
import datetime as dt
import json
import socket
import threading
import unittest
import dcc_schreibdiagnose_v1 as d

NTP = dict(ntp_srv='private.example.test', ntp_enable='1', interval='3600',
           tz_hour='1', tz_minute='0')


class Receiver:
    def __init__(self, mode='ok'):
        self.mode, self.commands, self.connections, self.errors, self.threads = mode, [], 0, [], []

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
                            v = {k: str(getattr(now, k)) for k in d.CLOCK}
                            v['month'] = str(now.month - 1)
                            v['dvr_name'] = 'private-name'
                            result = d.xml_body('dev_cfg', v)
                        elif cmd == 1002:
                            result = d.xml_body('dst_cfg', {k: '0' for k in d.DST})
                        elif cmd == 1004:
                            v = NTP.copy()
                            if self.mode == 'missing':
                                del v['tz_hour']
                            if self.mode == 'extra':
                                v['unknown'] = '1'
                            if self.mode == 'race' and number == 2 or self.mode == 'mismatch' and number == 3:
                                v['interval'] = '7200'
                            result = d.xml_body('ntp_cfg', v)
                        elif cmd == 1005:
                            assert body.endswith(b'\0')
                            assert d.parse(body, 'ntp_cfg') == NTP
                            if self.mode == 'drop':
                                return
                            status = 12 if self.mode == 'reject' else 0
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

    def test_identical_and_reconnect(self):
        r = Receiver()
        v = r.run()
        self.assertEqual(v['status'], 'ack_and_identical_readback')
        self.assertEqual(r.commands.count(1005), 1)
        self.assertEqual(r.connections, 3)
        self.assertTrue(all(v['comparison'].values()))
        self.assertNotIn('private-', json.dumps(v))
        self.assertLess(abs(v['clock_offset_change_seconds']), 5)

    def test_confirmation(self):
        r = Receiver()
        self.assertEqual(r.run(confirm='nein')['status'], 'cancelled_no_write')
        self.assertNotIn(1005, r.commands)

    def test_missing_and_extra(self):
        for mode in ('missing', 'extra'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'aborted_no_write')
            self.assertNotIn(1005, r.commands)

    def test_stale(self):
        r = Receiver('race')
        self.assertEqual(r.run()['status'], 'changed_before_write_no_write')
        self.assertNotIn(1005, r.commands)

    def test_readback_mismatch(self):
        r = Receiver('mismatch')
        self.assertEqual(r.run()['status'], 'readback_warning')
        self.assertEqual(r.commands.count(1005), 1)

    def test_reject(self):
        r = Receiver('reject')
        self.assertEqual(r.run()['status'], 'write_rejected')
        self.assertEqual(r.commands.count(1005), 1)

    def test_drop_no_retry(self):
        r = Receiver('drop')
        self.assertEqual(r.run()['status'], 'write_outcome_uncertain')
        self.assertEqual(r.commands.count(1005), 1)

    def test_guard(self):
        s = d.Session(None)
        with self.assertRaises(ValueError):
            s.write_identical(NTP, d.CONFIRM)
        s.ntp_read = NTP.copy()
        with self.assertRaises(ValueError):
            s.write_identical(dict(NTP, interval='7200'), d.CONFIRM)
        with self.assertRaises(ValueError):
            s.read(1001)
        s.write_attempted = True
        with self.assertRaises(ValueError):
            s.write_identical(NTP, d.CONFIRM)

    def test_xml_and_invalid_values(self):
        with self.assertRaises(ValueError):
            d.parse(b'<!DOCTYPE a><Message/>', 'ntp_cfg')
        for k, v in [('ntp_srv', 'bad\nname'), ('ntp_enable', '2'), ('interval', '0'),
                     ('tz_hour', '88'), ('tz_minute', '60')]:
            with self.assertRaises(ValueError):
                d.validate_ntp(dict(NTP, **{k: v}))


if __name__ == '__main__':
    unittest.main()
