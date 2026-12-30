import json
import datetime as dt
import socket
import threading
import time
import unittest
from dcc_config_diagnose_v3 import H, MAGIC, GLOBAL, CHANNEL, collect, inventory, parse_xml, read, send, clock_sample, status_mask

def rx(s):
    deadline=time.monotonic()+3
    h=H.unpack(read(s,32,deadline))
    return h,read(s,h[7],deadline)

def reply(s,h,body=b'',status=0,typ=1,cmd=None):
    s.sendall(H.pack(MAGIC,h[1],h[2] if cmd is None else cmd,typ,0,0,status,len(body))+body)

DATA={
    1100:'<dev_info board_name="demo" analog_ch_cnt="0" digital_ch_cnt="4" serial_num="SECRET"/><disk disk_cnt="1"/><disk1 total_size="42" free_size="12"/>',
    1101:'<channel_info ch_cnt="4"><info1 channel="0" record_fps="10" is_motion="1" is_recording="1" record_kpbs="450" name="PRIVATE_NAME"/></channel_info>',
    1107:'<stream stream_cnt="2"/>',
    1108:'<stream_ch ch_cnt="1" stream0_width0="640"/>',
    1000:'<dev_cfg dvr_name="PRIVATE_NAME" dvr_id="123" year="2026" month="12" day="30" hour="19" minute="44" second="8" lat="123" lng="456"/>',
    1002:'<dst_cfg dst_enable="1" begin_month="3" end_month="10"/>',
    1004:'<ntp_cfg tz_hour="1" tz_minute="0" ntp_enable="1" interval="60" ntp_srv="PRIVATE_HOST"/>',
    1006:'<disk_cfg overwrite="1"/>',
    1010:'<ch_basic_cfg><cfg1 channel="0"/><motion motion_en="1" mail="1" record_mask="3" row0="1,0" email="PRIVATE_EMAIL"/></ch_basic_cfg>',
    1014:'<rec_schdl_cfg ch_cnt="1"><cfg0 stream_type="0" week_day0="1,2,3" delay_time="30"/></rec_schdl_cfg>',
    1016:'<rec_qlty_cfg><cfg0 evetn_bitrate="1024" framerate="10" password="SECRET"/></rec_qlty_cfg>',
}

class Tests(unittest.TestCase):
    def simulate(self, reject=None, drop=None):
        a,b=socket.socketpair(); observed=[]; errors=[]
        expected=[(cmd,0) for cmd in GLOBAL]+[(cmd,mask) for mask in (1,8) for cmd in CHANNEL]+[(1000,0),(1101,15)]
        def fake():
            try:
                h,body=rx(b)
                self.assertEqual(h[2],100)
                self.assertEqual(parse_xml(body).find('Header/login_request').get('password'),'demo')
                reply(b,h,b'<Message><Header><login_reply login_id="42" data_port="6002"/></Header></Message>')
                for seq,key in enumerate(expected,1):
                    h,body=rx(b); observed.append((h[2],h[5]))
                    self.assertEqual((h[2],h[5]),key)
                    self.assertEqual((h[1],h[3],h[4],h[7]),(seq,0,42,0))
                    self.assertEqual(body,b'')
                    if h[2]==drop:return
                    reply(b,h,typ=0,cmd=801)
                    ack,_=rx(b);self.assertEqual(ack[2:4],(801,1)); self.assertEqual(ack[4],42)
                    content=('<Message><Header>'+DATA[h[2]]+'</Header></Message>').encode()
                    reply(b,h,b'' if h[2]==reject else content,status=12 if h[2]==reject else 0)
            except Exception as e:errors.append(e)
            finally:b.close()
        t=threading.Thread(target=fake);t.start()
        with a:r=collect(a,'admin','demo',[1,4])
        t.join(4);self.assertFalse(t.is_alive());self.assertFalse(errors)
        if drop is None:self.assertEqual(observed,expected)
        return r
    def test_inventory(self):
        r=self.simulate()
        self.assertTrue(r['complete']);self.assertTrue(r['transport_complete'])
        j=json.dumps(r)
        self.assertNotIn('SECRET',j);self.assertNotIn('PRIVATE_',j)
        for key in ('total_size','tz_hour','ntp_srv_configured','motion_en','week_day0','evetn_bitrate'):self.assertIn(key,j)
        self.assertEqual(len(r['commands']),16)
        self.assertEqual(len(r['clock_samples']),2)
        self.assertEqual(r['status_probe'],'received')
        self.assertTrue(r['core_complete'])
    def test_rejected_read_continues(self):
        r=self.simulate(reject=1004)
        self.assertTrue(r['transport_complete']);self.assertFalse(r['complete']);self.assertEqual(len(r['commands']),16)
    def test_disconnect(self):
        r=self.simulate(drop=1004)
        self.assertFalse(r['complete']);self.assertFalse(r['transport_complete'])
        self.assertEqual(r['commands'][-1]['error'],'EOFError')
    def test_rejection(self):
        a,b=socket.socketpair()
        with a,b:
            for cmd in (999,1001,1003,1005,1007,1008,1011,1015,1017,1022,300,303,702):
                with self.assertRaises(ValueError):send(a,1,cmd)
            for cmd in [*GLOBAL,*CHANNEL]:
                with self.assertRaises(ValueError):send(a,1,cmd,body=b'bad')
                with self.assertRaises(ValueError):send(a,1,cmd,typ=1)
            for mask in (0,3,256):
                with self.assertRaises(ValueError):send(a,1,1010,mask=mask)
            with self.assertRaises(ValueError):send(a,1,1004,mask=1)
    def test_optional_status_failure(self):
        for kwargs in (dict(reject=1101),dict(drop=1101)):
            r=self.simulate(**kwargs)
            self.assertTrue(r['core_complete'])
            self.assertFalse(r['complete'])
            self.assertEqual(len(r['clock_samples']),2)
    def test_clock(self):
        t=dt.datetime(2026,12,30,18,44,8,tzinfo=dt.timezone.utc)
        loc=t.astimezone().replace(tzinfo=None)+dt.timedelta(hours=1)
        vals=dict(zip(('year','month','day','hour','minute','second'),map(str,(loc.year,loc.month,loc.day,loc.hour,loc.minute,loc.second))))
        item={'elements':[{'tag':'dev_cfg','values':vals}]}
        self.assertEqual(clock_sample(item,t,t,0)['offset_seconds'],3600)
        vals['month']='99'
        self.assertIsNone(clock_sample(item,t,t,0)['offset_seconds'])
    def test_masks_and_privacy(self):
        a,b=socket.socketpair()
        with a,b:
            for mask in (0,2,5,256):
                with self.assertRaises(ValueError):send(a,1,1101,mask=mask)
            for mask in (1,3,7,15,31,63,127,255):
                send(a,1,1101,mask=mask)
                self.assertEqual(rx(b)[0][5],mask)
            with self.assertRaises(ValueError):send(a,1,1101,mask=15,body=b'bad')
        item=inventory(1010,0,b'<ch_basic_cfg><motion mail="abc" email="123" record_mask="3"/><other channel="123"/></ch_basic_cfg>')
        self.assertEqual(item['elements'][1]['values'],{'record_mask':'3'})
        self.assertEqual(item['elements'][2]['values'],{})
        self.assertEqual(status_mask({'commands':[]},[1,4]),(15,'highest_requested_channel'))
    def test_invalid_xml(self):
        for body in (b'abc',b'<!DOCTYPE x><x/>',b'<Message/>'):
            self.assertFalse(inventory(1004,0,body)['expected_tag_found'])
        self.assertEqual(inventory(1004,1,b'bad')['status'],1)

if __name__=='__main__':unittest.main()
