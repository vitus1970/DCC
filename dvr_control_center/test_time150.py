"""Simulated TCP peer, no Receiver or external network needed."""
import datetime as dt
import json
import socket
import threading
import unittest
from unittest.mock import patch
import dcc_time as d
import tempfile
from pathlib import Path
from types import SimpleNamespace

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
                            if self.mode == 'delayed_jump' and number >= 5:
                                offset = 1
                            now += dt.timedelta(hours=offset)
                            if self.mode == 'clock_jump' and number >= 4:
                                now += dt.timedelta(hours=1)
                            v = {k: str(getattr(now, k)) for k in d.CLOCK}
                            v['month'] = str(now.month - 1)
                            v['dvr_name'] = 'private-name'
                            if self.mode == 'device_changed' and number >= 4:
                                v['dvr_name'] = 'other-private-name'
                            result = d.xml_body('dev_cfg', v)
                        elif cmd == 1002:
                            v = self.dst.copy()
                            if self.mode == 'dst_race' and number == 3:
                                v['end_week_index'] = '3'
                            if self.mode == 'delayed_dst_change' and number >= 5:
                                v['end_week_index'] = '3'
                            result = d.xml_body('dst_cfg', v)
                        elif cmd == 1004:
                            v = self.ntp.copy()
                            if self.mode == 'missing':
                                del v['tz_hour']
                            if self.mode == 'extra':
                                v['unknown'] = '1'
                            if self.mode == 'race' and number == 3:
                                v['ntp_srv'] = 'different.example.test'
                            if self.mode == 'other_changed' and number >= 4:
                                v['ntp_srv'] = 'different.example.test'
                            result = d.xml_body('ntp_cfg', v)
                        elif cmd in (1003,1005):
                            assert body.endswith(b'\0')
                            attrs = d.parse(body, 'dst_cfg' if cmd==1003 else 'ntp_cfg')
                            self.writes.append((cmd, attrs))
                            assert set(attrs)==set(d.DST if cmd==1003 else d.NTP)
                            if self.mode == 'reject':
                                status = 12
                            elif self.mode != 'ignore':
                                if cmd==1003:self.dst=attrs.copy()
                                else:self.ntp=attrs.copy()
                            if self.mode == 'drop_ack':
                                return
                            result = b''
                        else:
                            raise AssertionError('unexpected command')
                    sock.sendall(d.H.pack(d.MAGIC, h[1], cmd, 1, 42, 0, status, len(result)) + result)
        except Exception as e:
            self.errors.append(e)

    def finish(self):
        for t in self.threads:t.join(2)
        assert not self.errors,self.errors


class TimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.r=Receiver()
        self.s=d.TimeConfig(SimpleNamespace(user='admin',password='private-password'),Path(self.temp.name)/'audit.json',self.r.connect,lambda _:None)
        self.guard=patch.object(d,'check_clock',return_value=None)
        self.guard.start()
    def tearDown(self):
        self.guard.stop();self.r.finish();self.temp.cleanup()
    def preview(self,field='interval',value='604800',owner='one'):
        v=self.s.read()
        return self.s.preview(owner,dict(field=field,value=value,revision=v['revision']))
    def apply(self,field='interval',value='604800'):
        p=self.preview(field,value)
        return self.s.apply('one',p['token'],True)
    def test_read_no_write(self):
        self.assertEqual(self.s.read()['dst_profile'],'original')
        self.assertEqual(self.r.commands,[100,1000,1002,1004])
        self.assertEqual(self.s.audit.read(),[])
    def test_interval(self):
        v=self.apply()
        self.assertEqual(v['status'],'saved')
        self.assertTrue(all(v['comparison_after_wait'].values()))
        self.assertEqual(self.r.writes,[(1005,dict(NTP,interval='604800'))])
        self.assertEqual(len(self.s.audit.read()),2)
    def test_server(self):
        v=self.apply('server','time.example.test')
        self.assertEqual(v['status'],'saved')
        self.assertEqual(self.r.writes,[(1005,dict(NTP,ntp_srv='time.example.test'))])
        self.assertNotIn('private',json.dumps(self.s.audit.read()))
        self.assertNotIn('time.example.test',json.dumps(self.s.audit.read()))
    def test_dst(self):
        v=self.apply('dst','candidate')
        self.assertEqual(v['status'],'saved')
        self.assertEqual(self.r.writes,[(1003,d.DST_CANDIDATE)])
        self.assertFalse(v['snapshot']['dst_semantics_verified'])
    def test_timezone(self):
        v=self.apply('timezone','2')
        self.assertEqual(v['status'],'saved')
        self.assertEqual(self.r.writes,[(1005,dict(NTP,tz_hour='2'))])
    def test_wrong_owner_replay_confirmation(self):
        p=self.preview()
        for owner,confirmed in [('two',True),('one',False)]:
            with self.assertRaises(d.TimeError):self.s.apply(owner,p['token'],confirmed)
        self.assertFalse(self.r.writes)
        self.s.apply('one',p['token'],True)
        with self.assertRaises(d.TimeError):self.s.apply('one',p['token'],True)
        self.assertEqual(len(self.r.writes),1)
    def test_preview_cancel_no_write(self):
        self.preview();self.assertEqual(self.r.writes,[])
        self.assertEqual(self.s.audit.read(),[])
    def test_unknown_values(self):
        for field,value in [('interval','100'),('timezone','9'),('dst','random'),('server','http://test'),('server','1.2.3.999'),('server','x y'),('enable','0')]:
            with self.assertRaises(d.TimeError):self.preview(field,value)
        self.assertFalse(self.r.writes)
    def test_expired_preview(self):
        p=self.preview()
        e=self.s.plans[p['token']]
        self.s.plans[p['token']]=(0,*e[1:])
        with self.assertRaises(d.TimeError):self.s.apply('one',p['token'],True)
        self.assertFalse(self.r.writes)
    def test_race(self):
        self.r.mode='race'
        p=self.preview()
        with self.assertRaises(d.TimeError):self.s.apply('one',p['token'],True)
        self.assertFalse(self.r.writes)
    def test_stale_revision(self):
        v=self.s.read()
        self.r.ntp['interval']='604800'
        with self.assertRaises(d.TimeError):self.s.preview('one',dict(field='interval',value='86400',revision=v['revision']))
        self.assertFalse(self.r.writes)
    def test_lost_ack(self):
        self.r.mode='drop_ack'
        v=self.apply()
        self.assertEqual(v['status'],'write_outcome_uncertain')
        self.assertEqual(len(self.r.writes),1)
    def test_ignored(self):
        self.r.mode='ignore'
        v=self.apply()
        self.assertEqual(v['status'],'unexpected_readback')
        self.assertEqual(len(self.r.writes),1)
    def test_rejected(self):
        self.r.mode='reject'
        v=self.apply()
        self.assertEqual(v['status'],'rejected')
    def test_clock_warning(self):
        self.r.mode='delayed_jump'
        v=self.apply()
        self.assertEqual(v['status'],'saved_clock_warning')
    def test_delayed_change(self):
        self.r.mode='delayed_dst_change'
        v=self.apply()
        self.assertEqual(v['status'],'unexpected_readback')
    def test_audit_failure(self):
        p=self.preview()
        with patch.object(self.s.audit,'append',side_effect=OSError):
            with self.assertRaises(d.TimeError):self.s.apply('one',p['token'],True)
        self.assertFalse(self.r.writes)
    def test_unknown_profile(self):
        self.r.dst['end_hour']='4'
        with self.assertRaises(d.TimeError):self.preview()
        self.assertFalse(self.r.writes)
    def test_calendar_guard(self):
        raw={'ntp':NTP}
        self.guard.stop()
        with self.assertRaises(d.TimeError):
            d.check_clock(raw,{'clock':{'local_reference':'2027-07-01T10:00:00+02:00','offset_seconds':0}},'dst')
        d.check_clock(raw,{'clock':{'local_reference':'2027-07-01T10:00:00+02:00','offset_seconds':0}},'interval')
        with self.assertRaises(d.TimeError):
            d.check_clock(raw,{'clock':{'local_reference':'2027-01-01T10:00:00+01:00','offset_seconds':30}},'interval')
        self.guard.start()
    def test_setters_not_readable(self):
        for cmd in (1001,1003,1005,1011):
            with self.assertRaises(ValueError):d.Session(None).read(cmd)

class HttpTimeTests(unittest.TestCase):
    def test_auth_csrf_busy_and_write(self):
        import dcc, http.cookiejar, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from dcc_archive import Archive
        args=SimpleNamespace(host='test',user='admin',password='private-password',jpeg=False)
        pool=dcc.StreamPool(args,{0:'Kamera 1'})
        archive=Archive(args,pool.names)
        with tempfile.TemporaryDirectory() as td:
            pool.layout=dcc.Layout(pool.names,Path(td)/'layout.json')
            fake=Receiver()
            service=d.TimeConfig(args,Path(td)/'audit.json',fake.connect,lambda _:None)
            with patch('dcc.TimeConfig',return_value=service),patch.object(d,'check_clock',return_value=None):
                server=ThreadingHTTPServer(('127.0.0.1',0),dcc.handler(pool,b'Basic dmlld2VyOnBhc3N3b3Jk',archive))
                th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
                base='http://127.0.0.1:'+str(server.server_port)
                http=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
                def get(path):return json.load(http.open(base+path,timeout=4))
                def post(path,data,headers=None):
                    return json.load(http.open(urllib.request.Request(base+path,data=json.dumps(data).encode(),headers=headers or {'Content-Type':'application/json'}),timeout=4))
                def error(code,fn):
                    with self.assertRaises(urllib.error.HTTPError) as err:fn()
                    self.assertEqual(err.exception.code,code)
                try:
                    error(401,lambda:get('/configuration/time'))
                    error(401,lambda:post('/configuration/time/apply',{}))
                    with http.open(base+'/login',data=b'user=viewer&password=password'):pass
                    with http.open(base+'/configuration') as r:self.assertIn(b'Zeitdaten lesen',r.read())
                    self.assertFalse(fake.commands)
                    with archive.device:error(409,lambda:get('/configuration/time'))
                    current=get('/configuration/time')
                    self.assertTrue(current['write_enabled'])
                    request=dict(field='interval',value='604800',revision=current['revision'],csrf=current['csrf'])
                    error(403,lambda:post('/configuration/time/preview',dict(request,csrf='bad')))
                    error(403,lambda:post('/configuration/time/preview',request,{'Content-Type':'application/json','Origin':'http://elsewhere.test'}))
                    p=post('/configuration/time/preview',request)
                    confirm=dict(token=p['token'],confirmed=True,csrf=current['csrf'])
                    with archive.device:error(409,lambda:post('/configuration/time/apply',confirm))
                    # Simulate live worker lease without starting receiver media worker.
                    with pool.lock:pool.clients['test1234']=(d.time.monotonic(),{0})
                    error(409,lambda:post('/configuration/time/apply',confirm))
                    with pool.lock:pool.clients.clear()
                    self.assertFalse(fake.writes)
                    result=post('/configuration/time/apply',confirm)
                    self.assertEqual(result['status'],'saved')
                    error(409,lambda:post('/configuration/time/apply',confirm))
                    self.assertEqual(len(fake.writes),1)
                    self.assertFalse(archive.device.locked());self.assertFalse(pool.configuring)
                    self.assertEqual(len(get('/configuration/time/audit')),2)
                finally:
                    server.shutdown();server.server_close();archive.close();pool.close();th.join(2);fake.finish()
