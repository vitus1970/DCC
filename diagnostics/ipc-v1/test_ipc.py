import unittest
import dcc_ipc_diagnose_v1 as d

def packet(kind,codec,w,h,us,payload=b'abc'):
    return d.M.pack(d.MAGIC,0,kind,0,codec,0,w,h,us//1000000,us%1000000,len(payload))+payload

class Tests(unittest.TestCase):
    def test_fragmented_header_and_fps(self):
        m=d.Measure()
        data=b''.join(packet(0 if i%2==0 else 1,1,640,360,i*100000) for i in range(5))
        for i in range(0,len(data),7):m.feed(data[i:i+7])
        r=m.report(.5)
        self.assertEqual(r['video_frames'],5)
        self.assertEqual(r['source_fps'],10)
        self.assertEqual(r['keyframe_intervals_frames'],[2,2])
        self.assertEqual(r['profiles'],[dict(codec='h264',width=640,height=360)])
    def test_audio_ignored(self):
        m=d.Measure();m.feed(packet(2,0,0,0,0))
        self.assertEqual(m.video,0)
    def test_bad_header(self):
        m=d.Measure()
        with self.assertRaises(ValueError):m.feed(b'x'*44)
    def test_non_monotonic(self):
        m=d.Measure();m.feed(packet(0,2,1920,1080,100)+packet(1,2,1920,1080,0))
        self.assertIsNone(m.report(1)['source_fps'])
    def test_privacy(self):
        b=d.xml('ipc',dict(channel='0',work_mode='1',password='secret',private_name='secret',ip='secret'))
        self.assertEqual(d.inventory(1026,0,b)['values'],[dict(channel='0',work_mode='1')])
        self.assertNotIn('secret',str(d.inventory(1026,0,b)))
    def test_setter_never_sent(self):
        with self.assertRaises(ValueError):d.Session(None).request(1027,1)
    def test_invalid_mask(self):
        with self.assertRaises(ValueError):d.Session(None).request(1026,0)
    def test_non_xml(self):
        self.assertEqual(d.inventory(1026,0,b'foo')['note'],'unexpected_xml')
if __name__=='__main__':unittest.main()
