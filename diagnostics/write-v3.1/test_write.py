"""Simulated TCP peer, no Receiver or external network needed."""
import datetime as dt
import json
import socket
import threading
import unittest
from unittest.mock import patch
import dcc_schreibdiagnose_v31 as d

NTP = dict(ntp_srv='private.example.test', ntp_enable='1', interval='86400',
           tz_hour='1', tz_minute='0')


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
                            if self.mode == 'initial_offset':
                                offset = 1
                            if self.mode == 'delayed_jump' and number >= 4:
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
                            v = self.dst.copy()
                            if self.mode == 'dst_race' and number == 2:
                                v['end_week_index'] = '3'
                            if self.mode == 'delayed_dst_change' and number >= 4:
                                v['end_week_index'] = '3'
                            result = d.xml_body('dst_cfg', v)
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
                        elif cmd == 1003:
                            assert body.endswith(b'\0')
                            attrs = d.parse(body, 'dst_cfg')
                            self.writes.append((cmd, attrs))
                            assert attrs == (d.DST_CANDIDATE if self.dst == d.DST_OLD else d.DST_OLD)
                            if self.mode == 'reject':
                                status = 12
                            elif self.mode != 'ignore':
                                self.dst = attrs.copy()
                            if self.mode == 'drop_ack':
                                return
                            result = b''
                        else:
                            raise AssertionError('unexpected command')
                    sock.sendall(d.H.pack(d.MAGIC, h[1], cmd, 1, 42, 0, status, len(result)) + result)
        except Exception as e:
            self.errors.append(e)

    def run(self, mode='apply', confirm=None, winter=True):
        with patch.object(d, 'winter_reference', return_value=winter):
            result = d.diagnose(self.connect, 'admin', 'private-password', mode,
                                lambda preview: d.CONFIRM.get(mode, '') if confirm is None else confirm,
                                sleeper=lambda _: None)
        for t in self.threads:
            t.join(2)
        assert not self.errors, self.errors
        return result


class Tests(unittest.TestCase):
    def test_read_only(self):
        r = Receiver()
        v = r.run('read')
        self.assertEqual(v['status'], 'read_only_ok')
        self.assertEqual(r.commands, [100, 1000, 1002, 1004])
        self.assertEqual(v['dst_profile_before'], 'original')

    def test_apply_and_two_reads(self):
        r = Receiver()
        v = r.run()
        self.assertEqual(v['status'], 'dst_candidate_saved')
        self.assertEqual(r.connections, 4)
        self.assertEqual(r.writes, [(1003, d.DST_CANDIDATE)])
        self.assertEqual(r.ntp, NTP)
        self.assertTrue(all(v['comparison'].values()))
        self.assertTrue(all(v['comparison_after_wait'].values()))
        self.assertEqual(set(v['changed_fields']), {'begin_week_index', 'end_month', 'end_week_index', 'end_hour'})
        self.assertFalse(v['dst_last_semantics_verified'])
        self.assertFalse(v['dst_end_time_basis_verified'])
        self.assertTrue(v['manual_check_required'])
        self.assertFalse(v['clock_set_command_used'])
        self.assertNotIn('private', json.dumps(v))

    def test_restore_separate_only(self):
        r = Receiver()
        r.dst = d.DST_CANDIDATE.copy()
        v = r.run('restore')
        self.assertEqual(v['status'], 'dst_original_restored')
        self.assertEqual(r.writes, [(1003, d.DST_OLD)])
        self.assertEqual(r.ntp, NTP)

    def test_cancel(self):
        r = Receiver()
        self.assertEqual(r.run(confirm='nein')['status'], 'cancelled_no_write')
        self.assertEqual(r.writes, [])

    def test_restore_cancel(self):
        r = Receiver()
        r.dst = d.DST_CANDIDATE.copy()
        self.assertEqual(r.run('restore', confirm=d.CONFIRM['apply'])['status'], 'cancelled_no_write')
        self.assertEqual(r.writes, [])

    def test_unknown_dst(self):
        r = Receiver()
        r.dst['end_week_index'] = '3'
        self.assertEqual(r.run()['reason'], 'unexpected_dst_profile')
        self.assertEqual(r.writes, [])

    def test_no_repeat(self):
        r = Receiver()
        r.dst = d.DST_CANDIDATE.copy()
        self.assertEqual(r.run()['status'], 'precondition_failed_no_write')
        self.assertEqual(r.writes, [])

    def test_restore_original_not_needed(self):
        r = Receiver()
        self.assertEqual(r.run('restore')['status'], 'precondition_failed_no_write')
        self.assertEqual(r.writes, [])

    def test_invalid_schema(self):
        for mode in ('missing', 'extra'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'aborted_no_write')
            self.assertEqual(r.writes, [])

    def test_dst_extra(self):
        r = Receiver()
        r.dst['unknown'] = '1'
        self.assertEqual(r.run()['status'], 'precondition_failed_no_write')
        self.assertEqual(r.writes, [])

    def test_ntp_guard(self):
        for k, val in (('tz_hour','2'), ('interval','604800'), ('ntp_enable','0'),
                       ('tz_minute','30')):
            r = Receiver()
            r.ntp[k] = val
            self.assertEqual(r.run()['reason'], 'unexpected_ntp_profile')
            self.assertEqual(r.writes, [])

    def test_initial_clock_guard(self):
        r = Receiver('initial_offset')
        self.assertEqual(r.run()['reason'], 'unexpected_initial_clock_offset')
        self.assertEqual(r.writes, [])

    def test_nonwinter_guard(self):
        r = Receiver()
        self.assertEqual(r.run(winter=False)['reason'], 'winter_reference_required')
        self.assertEqual(r.writes, [])

    def test_race(self):
        for mode in ('race', 'dst_race'):
            r = Receiver(mode)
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

    def test_delayed_change(self):
        r = Receiver('delayed_dst_change')
        self.assertEqual(r.run()['status'], 'unexpected_delayed_readback')
        self.assertEqual(len(r.writes), 1)

    def test_clock_warnings(self):
        for mode in ('clock_jump', 'delayed_jump'):
            r = Receiver(mode)
            self.assertEqual(r.run()['status'], 'dst_saved_clock_warning')
            self.assertEqual(len(r.writes), 1)

    def test_winter_guard(self):
        self.assertTrue(d.winter_reference(dict(local_reference='2027-01-01T10:00:00+01:00', system_zone_matches_berlin=True)))
        self.assertFalse(d.winter_reference(dict(local_reference='2027-07-01T10:00:00+02:00', system_zone_matches_berlin=True)))
        self.assertFalse(d.winter_reference(dict(local_reference='2027-01-01T10:00:00+01:00', system_zone_matches_berlin=False)))

    def test_unknown_commands(self):
        for cmd in (1001, 1003, 1005):
            with self.assertRaises(ValueError):
                d.Session(None).read(cmd)
        with self.assertRaises(ValueError):
            d.Session(None).write_step('timezone', 'ZEITZONE KORRIGIEREN')

    def test_calendar_four_and_five_sundays(self):
        c = d.calendar_report(2027)
        self.assertFalse(c['firmware_semantics_verified'])
        y = c['years'][0]
        self.assertEqual(y['march']['last_sunday'], '2027-03-28')
        self.assertIsNone(y['march']['literal_fifth_sunday'])
        self.assertEqual(y['october']['literal_fifth_sunday'], '2027-10-31')
        self.assertEqual(y['march']['berlin_tzdata_transitions'][0]['after'], '2027-03-28T03:00:00+02:00')
        self.assertEqual(y['october']['berlin_tzdata_transitions'][0]['after'], '2027-10-31T02:00:00+01:00')
        self.assertEqual(c['years'][2]['october']['sunday_count'], 4)

    def test_calendar_bounds(self):
        for year in (1999, 2097):
            with self.assertRaises(ValueError):
                d.calendar_report(year)


if __name__ == '__main__':
    unittest.main()
