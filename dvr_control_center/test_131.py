"""Focused 1.3.1 regression tests, no receiver or credentials required."""
import io, socket, threading, time, unittest
from types import SimpleNamespace
from dcc_stream import Job, MAX_SEGMENTS
from dcc_playback_probe import Control, Window, receive_playback
from test_archive import recv, media

class PacingTests(unittest.TestCase):
    def test_pace_switch_and_pressure(self):
        j=Job(SimpleNamespace(),100,101,2,None,False,'sd')
        self.assertEqual(j.pace(),1)
        j.set_speed(4)
        self.assertEqual(j.pace(),.25)
        j.queue.items.extend((i,b'x') for i in range(MAX_SEGMENTS-2))
        self.assertEqual(j.pace(),1)
        j.queue.items.clear()
        j.paused_since=time.monotonic()
        self.assertEqual(j.pace(),1)
        j.paused_since=None;j.set_speed(2)
        self.assertEqual(j.pace(),.5)
        for value in (16,0,True,'4',None):
            with self.assertRaises(ValueError):j.set_speed(value)
    def test_303_interval_and_inclusive_end(self):
        s,p=socket.socketpair();m,mp=socket.socketpair()
        times=[];errors=[]
        j=Job(SimpleNamespace(),100,104,2,None,False,'sd',4)
        def fake():
            try:
                for i in range(4):
                    h,b=recv(mp);self.assertEqual(h[2],303);self.assertEqual(b,b'\0'*4)
                    times.append(time.monotonic())
                    mp.sendall(media(100+i if i<3 else 105))
            except BaseException as e:errors.append(e)
        with s,p,m,mp:
            t=threading.Thread(target=fake,daemon=True);t.start()
            w=Window(100,104,io.BytesIO())
            receive_playback(Control(s,123),m,2,w,5,1,6,1024,pacing=j.pace)
            t.join(3)
            self.assertFalse(errors,errors);self.assertFalse(t.is_alive())
            self.assertEqual(w.stats.requests,4)
            self.assertEqual(w.stats.reason,'Aufzeichnungsgrenze')
            self.assertTrue(all(.23<=b-a<.9 for a,b in zip(times,times[1:])),times)
