"""V4.1 regressions, offline capture and mock catalogue."""
from test_stream import BIN, START, END, args, wait_for, collect
from dcc_stream import Job, Manager, MAX_SEGMENTS
import unittest, os, time, socket, struct, threading
from types import SimpleNamespace
from unittest.mock import patch
from dcc_file_query_probe_v7 import H,MAGIC,payload,read
from dcc_catalogue import Receiver,day_bounds
CAT=os.getenv("DCC_TEST_RECORDINGS")
DAY="2026-12-22"
def packet(seq,cmd,status=0,body=b"",typ=1):return H.pack(MAGIC,seq,cmd,typ,0,0,status,len(body))+body
def recv(sock):
    deadline=time.monotonic()+5
    h=H.unpack(read(sock,H.size,deadline))
    return h,read(sock,h[7],deadline)
from pathlib import Path
from dcc_catalogue import Catalogue,ArchiveError,offline_spans,month_days

@unittest.skipUnless(BIN and Path(BIN).is_file(),'DCC_TEST_PLAYBACK fehlt')
class V41Tests(unittest.TestCase):
    def test_auto_fps_and_dimensions(self):
        j=Job(args(),START,END,2,None,False);j.worker.start()
        collect(j,397,'hevc')
        s=j.status();self.assertEqual((s['fps'],s['output_width'],s['output_height']),(10,1920,1080))
        self.assertTrue(s['auto_fps'])
    def test_auto_seek(self):
        j=Job(args(),1797897610,1797897620,2,None,False);j.worker.start()
        collect(j,78,'hevc')
        self.assertEqual(j.status()['first'],1797897613254118)
    def test_pause_deadline(self):
        m=Manager(args(0))
        try:
            j=m.start(START,END,2,None,False)
            wait_for(lambda:j.queue.next>=MAX_SEGMENTS)
            j.pause();self.assertIsNotNone(j.status()['paused_remaining'])
            self.assertTrue(j.resume());self.assertIsNone(j.status()['paused_remaining'])
            j.pause();j.paused_since=time.monotonic()-31;j.expire_pause();j.worker.join(10)
            self.assertFalse(j.worker.is_alive());self.assertFalse(j.status()['ffmpeg'])
            self.assertTrue(j.pause_expired);self.assertFalse(j.resume());self.assertEqual(j.queue.bytes,0)
        finally:m.close()
    def test_catalogue(self):
        a=args();a.recordings=Path(os.environ['DCC_TEST_RECORDINGS']) if os.environ.get('DCC_TEST_RECORDINGS') else None
        m=Manager(a)
        try:
            self.assertEqual(offline_spans(a.offline),[(START,END),(1797897745,1797897755)])
            c=Catalogue(a,m,[2]);self.assertEqual(c.month('2026-12-22')['days'],[22])
            d=c.day(2,'2026-12-22');self.assertEqual(len(d['rows']),2)
            r=d['rows'][0];c.validate(2,d['date'],r['id'],START,END)
            with self.assertRaises(ArchiveError):c.validate(2,d['date'],r['id'],START,END+1)
            with self.assertRaises(ArchiveError):c.day(1,d['date'])
            self.assertEqual(c.day(2,'2026-12-23')['rows'],[])
        finally:m.close()
    def test_month_mask(self):
        self.assertEqual(month_days(b'<Message><Header><get_record_month_reply record_info="15728640"/></Header></Message>',2026,12),[21,22,23,24])

    @unittest.skipUnless(CAT,'Original-Katalog-BIN nicht angegeben')
    def test_real_catalogue_protocol(self):
        raw=Path(CAT).read_bytes(); s,server=socket.socketpair(); m,ms=socket.socketpair(); errors=[]; cmds=[]
        def fake():
            try:
                h,_=recv(server); cmds.append(h[2])
                server.sendall(packet(0,100,body=payload('login_reply',login_id=123,data_port=6002)))
                ms.sendall(packet(0,800,body=struct.pack('<I',456),typ=0))
                h,b=recv(server); cmds.append(h[2]); assert b'file_type="-1"' in b
                server.sendall(packet(1,700))
                h,b=recv(ms); cmds.append(h[2]); assert b==struct.pack('<II',50,14400)
                ms.sendall(raw[:13]); ms.sendall(raw[13:])
                h,_=recv(ms); cmds.append(h[2])
                ms.sendall(packet(0,701,0xffffffff))
                h,_=recv(server); cmds.append(h[2]); server.sendall(packet(3,702))
            except BaseException as e: errors.append(e)
            finally: server.close(); ms.close()
        t=threading.Thread(target=fake,daemon=True);t.start()
        receiver=Receiver(SimpleNamespace(host='test',user='test',password='test'))
        with patch('dcc_catalogue.socket.create_connection',side_effect=[s,m]):
            rows,complete=receiver.catalogue(1,*day_bounds(DAY))
        t.join(5);self.assertFalse(t.is_alive());self.assertFalse(errors,errors)
        self.assertEqual(cmds,[100,700,701,701,702]);self.assertTrue(complete)
        self.assertEqual(len(rows),32);self.assertEqual((rows[0].start_time,rows[0].stop_time),(START,END))
