import csv, io, json, os, subprocess, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from dcc import State, feed
from dcc_history import History
from dcc_quality import video_args
from dcc_stream import Manager
from dcc_playback_probe import MediaParser, PlaybackTerminal, H, MAGIC
BASE=Path(__file__).resolve().parent.parent/'inputs'
class HistoryTests(unittest.TestCase):
    def test_server_history_and_csv(self):
        stop=False
        counter=[0]
        def sample():
            counter[0]+=1
            return dict(version='1.3.0',python_cpu=1,ffmpeg_cpu=2,archive_rx_bytes=counter[0]*100)
        h=History(sample,lambda:stop)
        try:
            h.configure(2,24);time.sleep(2.3)
            d=h.data(24);self.assertGreaterEqual(d['count'],2)
            csvrows=list(csv.DictReader(io.StringIO(h.csv(24).decode()),delimiter=';'))
            self.assertEqual(len(csvrows),d['count'])
            self.assertEqual(d['cpu_avg'],3);self.assertEqual(d['cpu_max'],3)
            self.assertEqual(csvrows[0]['version'],'1.3.0')
            self.assertRaises(ValueError,h.configure,0,24)
            h.reset();self.assertLessEqual(h.data(24)['count'],1)
        finally:stop=True;h.event.set();h.thread.join(3)
    def test_terminal_split(self):
        p=MediaParser();head=H.pack(MAGIC,0,303,1,0,0,0xffffffff,0)
        self.assertEqual(list(p.feed(head[:20])),[])
        with self.assertRaises(PlaybackTerminal) as e:list(p.feed(head[20:]))
        self.assertEqual(e.exception.status,0xffffffff)
class QualityTests(unittest.TestCase):
    def probe(self,blob,expected):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'test.mp4';f.write_bytes(blob)
            m=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=codec_name,width,height','-of','json',str(f)]))['streams'][0]
            self.assertEqual((m['codec_name'],m['width'],m['height']),expected)
            subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(f),'-f','null','-'],check=True,timeout=60)
    def test_live_profiles(self):
        hd=BASE/'kamera1_stream0.bin';sd=BASE/'kamera1_stream1.bin'
        if not hd.exists() or not sd.exists():self.skipTest('Original-BIN fehlt')
        # Last retained fragments always begin at a keyframe.
        sizes={}
        for profile,file,w,h,encoded in [('hd',hd,1920,1080,True),('sd',sd,640,360,False),('eco',sd,480,270,True)]:
            with self.subTest(profile=profile):
                st=State();st.profile=profile;data=file.read_bytes()
                feed(SimpleNamespace(replay=True),st,(data[i:i+4096] for i in range(0,len(data),4096)),st.desired)
                self.assertEqual(st.transcoded,encoded);self.assertIn('avc1.',st.mime);self.assertTrue(st.fragments)
                self.probe(st.init+b''.join(x[1] for x in st.fragments),('h264',w,h))
                sizes[profile]=st.output_bytes
        print('Live test bytes SD/ECO:',sizes.get('sd'),sizes.get('eco'),flush=True)
        self.assertLess(sizes['eco'],sizes['sd'])
    def test_record_profiles(self):
        f=BASE/'dcc_playback_capture_v2.bin'
        if not f.exists():self.skipTest('Original-BIN fehlt')
        for profile,w,h in [('sd',640,360),('eco',480,270)]:
            with self.subTest(profile=profile):
                mgr=Manager(SimpleNamespace(offline=f,replay_speed=0))
                try:
                    j=mgr.start(1797897601,1797897610,2,None,False,profile)
                    chunks=[];seq=0;deadline=time.monotonic()+60
                    while time.monotonic()<deadline:
                        data,done=j.queue.get(seq,.5)
                        if data:chunks.append(data);seq+=1
                        elif done:break
                    j.worker.join(10)
                    self.assertEqual(j.state,'done',j.error)
                    self.probe(j.queue.init+b''.join(chunks),('h264',w,h))
                finally:mgr.close()
