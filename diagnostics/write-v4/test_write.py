import copy
import unittest
import xml.etree.ElementTree as ET
import dcc_schreibdiagnose_v4 as d


def plan(ch):
    return {'channel':str(ch-1),**{k:'02,'*24 for k in d.DAYS},
            'pre_time':'10','delay_time':'10','stream_type':'1'}


class Receiver:
    def __init__(self):
        self.plans={i:plan(i) for i in range(1,5)}
        self.sessions=0
        self.commands=[]
        self.writes=[]
        self.before_session=lambda _:None
        self.on_write=lambda _:0
        self.bad_channel=False
        self.counts=(0,4)
        self.basic={i:'128' for i in range(1,5)}
        self.quality={i:'640' for i in range(1,5)}

    def connect(self):
        self.sessions+=1;self.before_session(self.sessions)
        return Socket(self)


class Socket:
    def __init__(self,receiver):
        self.r=receiver;self.buf=b''
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def settimeout(self,_):pass
    def recv(self,n):
        n=min(n,67);out=self.buf[:n];self.buf=self.buf[n:];return out
    def sendall(self,data):
        h=d.H.unpack(data[:d.H.size]);b=data[d.H.size:]
        magic,seq,cmd,typ,sid,mask,result,sz=h
        assert magic==d.MAGIC and sz==len(b) and typ==0
        self.r.commands.append((cmd,mask))
        status=0
        if cmd==100:
            assert mask==0
            payload=d.pack_xml('login_reply',{'login_id':'123'})
        else:
            assert sid==123
            if cmd==1100:
                assert mask==0 and not b
                a,n=self.r.counts
                payload=d.pack_xml('dev_info',{'analog_ch_cnt':str(a),'digital_ch_cnt':str(n)})
            else:
                assert mask in (1,2,4,8)
                ch=mask.bit_length()
                if cmd==1014:
                    assert not b
                    val=copy.deepcopy(self.r.plans[ch])
                    if self.r.bad_channel:val['channel']='9'
                    payload=d.pack_xml('rec_schdl_cfg',{'ch_cnt':'1'},val)
                elif cmd==1010:
                    assert not b
                    payload=d.pack_xml('ch_basic_cfg',{'ch_cnt':'1'},{'channel':str(ch-1),'private_name':'TEST-PRIVATE','bright':self.r.basic[ch]})
                elif cmd==1016:
                    assert not b
                    payload=d.pack_xml('rec_qlty_cfg',{'ch_cnt':'1'},{'channel':str(ch-1),'bitrate':self.r.quality[ch]})
                elif cmd==1015:
                    expected=d.schedule(b,ch)
                    assert expected==self.r.plans[ch]
                    self.r.writes.append((ch,expected))
                    status=self.r.on_write(ch)
                    payload=b''
                else:raise AssertionError(cmd)
        self.buf+=d.H.pack(d.MAGIC,seq,cmd,1,sid,mask,status,len(payload))+payload


class Tests(unittest.TestCase):
    def setUp(self):self.r=Receiver()
    def run_diag(self,write=False,ch=3,answer=None):
        return d.diagnose(self.r.connect,'TESTUSER','TESTPASS',ch,write,
            lambda p:d.phrase(ch) if answer is None else answer,sleeper=lambda _:None)
    def test_read_only(self):
        a=self.run_diag()
        self.assertEqual(a['status'],'read_only_ok')
        self.assertFalse(self.r.writes)
        self.assertEqual(set(a['before']['plans']),{1,2,3,4})
        self.assertNotIn('TEST-PRIVATE',str(a))
        self.assertNotIn('TESTPASS',str(a))
    def test_identical(self):
        a=self.run_diag(True)
        self.assertEqual(a['status'],'identical_write_verified')
        self.assertEqual(self.r.writes,[(3,plan(3))])
        self.assertEqual(a['write_ack']['channel_mask'],4)
        self.assertEqual(self.r.sessions,4)
        self.assertTrue(d.matches(a['comparison_after_wait']))
        self.assertEqual(a['changed_fields'],{})
    def test_cancel(self):
        self.assertEqual(self.run_diag(True,answer='').get('status'),'cancelled_no_write')
        self.assertFalse(self.r.writes)
    def test_bad_channel(self):
        self.r.bad_channel=True
        self.assertEqual(self.run_diag(True)['status'],'aborted_no_write')
        self.assertFalse(self.r.writes)
    def test_wrong_device(self):
        self.r.counts=(0,8)
        self.assertEqual(self.run_diag(True)['status'],'aborted_no_write')
        self.assertFalse(self.r.writes)
    def test_unknown_plan(self):
        self.r.plans[3]['pre_time']='5'
        self.assertEqual(self.run_diag(True)['status'],'unsupported_plan_no_write')
        self.assertFalse(self.r.writes)
    def test_race(self):
        def change(n):
            if n==2:self.r.basic[1]='129'
        self.r.before_session=change
        self.assertEqual(self.run_diag(True)['status'],'changed_before_write_no_write')
        self.assertFalse(self.r.writes)
    def test_other_channel_changed(self):
        def changed(ch):
            self.r.plans[1]['pre_time']='20';return 0
        self.r.on_write=changed
        a=self.run_diag(True)
        self.assertEqual(a['status'],'unexpected_readback')
        self.assertFalse(a['comparison']['plans']['1'])
        self.assertEqual(len(self.r.writes),1)
    def test_delayed_change(self):
        def change(n):
            if n==4:self.r.quality[4]='641'
        self.r.before_session=change
        self.assertEqual(self.run_diag(True)['status'],'unexpected_delayed_readback')
        self.assertEqual(len(self.r.writes),1)
    def test_rejection(self):
        self.r.on_write=lambda ch:12
        self.assertEqual(self.run_diag(True)['status'],'write_rejected')
        self.assertEqual(len(self.r.writes),1)
    def test_lost_ack(self):
        def lost(ch):raise EOFError()
        self.r.on_write=lost
        a=self.run_diag(True)
        self.assertEqual(a['status'],'write_outcome_uncertain')
        self.assertTrue(a['write_attempted'])
        self.assertIn('after_error_read_only',a)
        self.assertEqual(len(self.r.writes),1)
    def test_strict_schema(self):
        for mutation in ({'unexpected':'1'}, {'week_day2':'02,'}, {'channel':'3'}):
            with self.subTest(mutation=mutation):
                data=plan(1);data.update(mutation)
                with self.assertRaises(ValueError):
                    d.schedule(d.pack_xml('rec_schdl_cfg',{'ch_cnt':'1'},data),1)
        with self.assertRaises(ValueError):d.schedule(b'<!DOCTYPE x><x/>',1)
    def test_one_write_per_session(self):
        with self.r.connect() as sock:
            s=d.Session(sock);s.login('u','p');s.snapshot()
            s.write_identical(1,d.phrase(1))
            with self.assertRaises(ValueError):s.write_identical(1,d.phrase(1))
        self.assertEqual(len(self.r.writes),1)
    def test_missing_channel(self):
        self.assertEqual(self.run_diag(True,ch=None)['status'],'aborted_no_write')
        self.assertFalse(self.r.writes)

if __name__=='__main__':unittest.main()
