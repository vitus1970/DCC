import copy
import unittest
import xml.etree.ElementTree as ET
import json
import dcc_schreibdiagnose_v43 as d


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
        self.ignore_write=False
        self.bad_channel=False
        self.counts=(0,4)
        self.clock=dict(year='2027',month='0',day='2',hour='9',minute='0',second='0')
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
            if cmd==1000:
                assert mask==0 and not b
                payload=d.pack_xml('dev_cfg',self.r.clock)
            elif cmd==1100:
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
                    assert ch==1
                    prev=self.r.plans[ch]
                    assert {k:v for k,v in expected.items() if k!='week_day0'}=={
                        k:v for k,v in prev.items() if k!='week_day0'}
                    a,b=prev['week_day0'].split(','),expected['week_day0'].split(',')
                    assert len(a)==len(b)==25 and a[-1]==b[-1]==''
                    assert [i for i in range(24) if a[i]!=b[i]]==[12]
                    assert (a[12],b[12]) in [('02','00'),('00','02')]
                    self.r.writes.append((ch,expected))
                    status=self.r.on_write(ch)
                    if status==0 and not self.r.ignore_write:self.r.plans[ch]=expected.copy()
                    payload=b''
                else:raise AssertionError(cmd)
        self.buf+=d.H.pack(d.MAGIC,seq,cmd,1,sid,mask,status,len(payload))+payload


class Tests(unittest.TestCase):
    def setUp(self):self.r=Receiver()

    def run_diag(self,mode='read',answer=None,apply_report=None):
        return d.diagnose(self.r.connect,'TESTUSER','TESTPASS',mode,apply_report,
            lambda p:d.CONFIRM[mode] if answer is None else answer,sleeper=lambda _:None)

    def applied(self):
        a=self.run_diag('apply')
        self.assertEqual(a['status'],'slot_change_verified')
        return json.loads(json.dumps(a))

    def test_read_only(self):
        a=self.run_diag()
        self.assertEqual(a['status'],'read_only_ok')
        self.assertFalse(self.r.writes)
        self.assertEqual(len(a['before']['plans']),4)
        self.assertNotIn('TEST-PRIVATE',str(a))
        self.assertNotIn('TESTPASS',str(a))

    def test_apply_and_restore(self):
        a=self.applied()
        self.assertEqual(self.r.plans,d.known_plans('00'))
        self.assertEqual(a['write_ack']['channel_mask'],1)
        self.assertEqual(a['changed_slot'],{'field':'week_day0','hour_index':12,'weekday':'Sonntag','time_window':'12:00–13:00','from':'02','to':'00'})
        self.assertTrue(d.matches(a['comparison_after_wait']))
        self.assertTrue(d.verified_apply(a))
        self.assertEqual(self.r.sessions,4)
        b=self.run_diag('restore',apply_report=a)
        self.assertEqual(b['status'],'slot_restore_verified')
        self.assertTrue(b['original_plans_restored'])
        self.assertEqual(self.r.plans,d.known_plans('02'))
        self.assertEqual(self.r.writes,[(1,d.known_plan(1,'00')),(1,d.known_plan(1,'02'))])
        self.assertEqual(self.r.sessions,8)

    def test_cancel(self):
        self.assertEqual(self.run_diag('apply',answer='')['status'],'cancelled_no_write')
        self.assertFalse(self.r.writes)

    def test_restore_cancel(self):
        a=self.applied()
        self.assertEqual(self.run_diag('restore',answer='',apply_report=a)['status'],'cancelled_no_write')
        self.assertEqual(self.r.plans,d.known_plans('00'))
        self.assertEqual(len(self.r.writes),1)

    def test_restore_requires_report(self):
        self.r.plans=d.known_plans('00')
        self.assertEqual(self.run_diag('restore')['status'],'restore_report_invalid_no_write')
        self.assertFalse(self.r.writes)
        self.assertEqual(self.r.sessions,0)

    def test_bad_report(self):
        a=self.applied()
        for key,value in [('status','write_outcome_uncertain'),('channel',2),('write_attempted',False),
                          ('write_ack',{'command':1015,'channel_mask':2,'result':0}),
                          ('comparison',{}),('comparison_after_wait',{'plans':{},'basic':{},'quality':{}}),
                          ('changed_slot',{}),('after',{'channel_count':4,'plans':{}})]:
            with self.subTest(key=key):
                b=copy.deepcopy(a);b[key]=value
                self.assertEqual(self.run_diag('restore',apply_report=b)['status'],'restore_report_invalid_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_restore_wrong_current_state(self):
        a=self.applied()
        self.r.plans[2]['delay_time']='15'
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'unsupported_plan_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_already_applied_no_write(self):
        self.r.plans=d.known_plans('00')
        self.assertEqual(self.run_diag('apply')['status'],'unsupported_plan_no_write')
        self.assertFalse(self.r.writes)

    def test_already_restored_no_write(self):
        a=self.applied();self.r.plans=d.known_plans('02')
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'unsupported_plan_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_wrong_device(self):
        self.r.counts=(0,8)
        self.assertEqual(self.run_diag('apply')['status'],'aborted_no_write')
        self.assertFalse(self.r.writes)

    def test_wrong_channel(self):
        self.r.bad_channel=True
        self.assertEqual(self.run_diag('apply')['status'],'aborted_no_write')
        self.assertFalse(self.r.writes)

    def test_other_channel_nonbaseline(self):
        self.r.plans[4]['pre_time']='5'
        self.assertEqual(self.run_diag('apply')['status'],'unsupported_plan_no_write')
        self.assertFalse(self.r.writes)

    def test_unknown_grid(self):
        self.r.plans[1]['week_day3']='00,'*24
        self.assertEqual(self.run_diag('apply')['status'],'unsupported_plan_no_write')
        self.assertFalse(self.r.writes)

    def test_changed_before_write(self):
        def change(n):
            if n==2:self.r.basic[2]='129'
        self.r.before_session=change
        self.assertEqual(self.run_diag('apply')['status'],'changed_before_write_no_write')
        self.assertFalse(self.r.writes)

    def test_other_channel_changed_after(self):
        def changed(ch):
            self.r.plans[2]['pre_time']='20';return 0
        self.r.on_write=changed
        a=self.run_diag('apply')
        self.assertEqual(a['status'],'unexpected_readback')
        self.assertFalse(a['comparison']['plans']['2'])
        self.assertEqual(len(self.r.writes),1)

    def test_slot_ignored(self):
        self.r.ignore_write=True
        a=self.run_diag('apply')
        self.assertEqual(a['status'],'unexpected_readback')
        self.assertFalse(a['comparison']['plans']['1'])
        self.assertEqual(len(self.r.writes),1)

    def test_delayed_change(self):
        def change(n):
            if n==4:self.r.quality[4]='641'
        self.r.before_session=change
        self.assertEqual(self.run_diag('apply')['status'],'unexpected_delayed_readback')
        self.assertEqual(len(self.r.writes),1)

    def test_rejection(self):
        self.r.on_write=lambda ch:12
        self.assertEqual(self.run_diag('apply')['status'],'write_rejected')
        self.assertEqual(len(self.r.writes),1)
        self.assertEqual(self.r.plans,d.known_plans('02'))

    def test_lost_ack(self):
        def lost(ch):
            self.r.plans[1]=d.known_plan(1,'00');raise EOFError()
        self.r.on_write=lost
        a=self.run_diag('apply')
        self.assertEqual(a['status'],'write_outcome_uncertain')
        self.assertTrue(a['write_attempted'])
        self.assertIn('after_error_read_only',a)
        self.assertEqual(len(self.r.writes),1)
        self.assertFalse(d.verified_apply(json.loads(json.dumps(a))))

    def test_strict_schema(self):
        for mutation in ({'unexpected':'1'}, {'week_day2':'02,'}, {'channel':'3'}):
            with self.subTest(mutation=mutation):
                data=d.known_plan(1);data.update(mutation)
                with self.assertRaises(ValueError):
                    d.schedule(d.pack_xml('rec_schdl_cfg',{'ch_cnt':'1'},data),1)
        with self.assertRaises(ValueError):d.schedule(b'<!DOCTYPE x><x/>',1)

    def test_one_write_per_session(self):
        with self.r.connect() as sock:
            s=d.Session(sock);s.login('u','p');s.snapshot()
            s.write_slot('apply',d.CONFIRM['apply'])
            with self.assertRaises(ValueError):s.write_slot('apply',d.CONFIRM['apply'])
        self.assertEqual(len(self.r.writes),1)

    def test_requires_full_snapshot(self):
        with self.r.connect() as sock:
            s=d.Session(sock);s.login('u','p')
            for ch in range(1,5):s.read(1014,ch)
            with self.assertRaises(ValueError):s.write_slot('apply',d.CONFIRM['apply'])
        self.assertFalse(self.r.writes)

    def test_wrong_confirmation(self):
        with self.r.connect() as sock:
            s=d.Session(sock);s.login('u','p');s.snapshot()
            with self.assertRaises(ValueError):s.write_slot('apply',d.CONFIRM['restore'])
        self.assertFalse(self.r.writes)

    def test_exact_week_grid_diff(self):
        before=copy.deepcopy(self.r.plans)
        self.applied()
        diff=[]
        for ch in range(1,5):
            for day in d.DAYS:
                for i,(a,b) in enumerate(zip(before[ch][day].split(','),self.r.plans[ch][day].split(','))):
                    if a!=b:diff.append((ch,day,i,a,b))
            for k in ('channel','pre_time','delay_time','stream_type'):
                self.assertEqual(before[ch][k],self.r.plans[ch][k])
        self.assertEqual(diff,[(1,'week_day0',12,'02','00')])

    def test_other_slot_changed_after(self):
        def changed(ch):
            self.r.plans[2]['week_day6']='00,'+'02,'*23
            return 0
        self.r.on_write=changed
        self.assertEqual(self.run_diag('apply')['status'],'unexpected_readback')
        self.assertEqual(len(self.r.writes),1)

    def test_wrong_hour_in_apply_report(self):
        a=self.applied()
        a['changed_slot']['hour_index']=13
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'restore_report_invalid_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_wrong_day_in_apply_report(self):
        a=self.applied()
        a['changed_slot']['field']='week_day1'
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'restore_report_invalid_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_legacy_report_rejected(self):
        a=self.applied()
        a['version']='4.1'
        self.assertFalse(d.verified_apply(a))

    def test_refuses_untested_code(self):
        with self.assertRaises(ValueError):
            d.change_slot(d.known_plan(1),'01')

    def test_second_changed_slot_blocks_restore(self):
        a=self.applied()
        self.r.plans[1]['week_day1']='00,'+'02,'*23
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'unsupported_plan_no_write')
        self.assertEqual(len(self.r.writes),1)

    def test_refuses_active_slot(self):
        self.r.clock.update(day='3',hour='12')
        self.assertEqual(self.run_diag('apply')['status'],'unsafe_time_no_write')
        self.assertFalse(self.r.writes)

    def test_refuses_near_slot(self):
        self.r.clock.update(day='3',hour='10')
        self.assertEqual(self.run_diag('apply')['status'],'unsafe_time_no_write')
        self.assertFalse(self.r.writes)

    def test_clock_moves_before_write(self):
        def change(n):
            if n==2:self.r.clock.update(day='3',hour='11')
        self.r.before_session=change
        self.assertEqual(self.run_diag('apply')['status'],'unsafe_time_no_write')
        self.assertFalse(self.r.writes)

    def test_restore_even_during_slot(self):
        a=self.applied()
        self.r.clock.update(day='3',hour='12')
        self.assertEqual(self.run_diag('restore',apply_report=a)['status'],'slot_restore_verified')
        self.assertEqual(self.r.plans,d.known_plans('02'))

if __name__=='__main__':unittest.main()
