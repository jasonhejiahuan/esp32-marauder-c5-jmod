import collections,threading,time,unittest
from unittest.mock import patch
from passive_plan import allocate,encode_plan,validate
from array_coordinator import ArrayCoordinator
from array_commands import parse,explicit

class PlanningTests(unittest.TestCase):
    def test_console_auto_manual_options_and_rejection(self):
        op,options=parse('scanap --array auto --channels 1,36 --duration 10')
        self.assertEqual(op,'start');self.assertEqual(options['mode'],'scanap')
        self.assertEqual(options['channels'],[1,36]);self.assertEqual(options['distribution'],'auto')
        self.assertEqual(encode_plan(2,'scanap',[1],250)[4],12)
        _,options=parse('scanall --array manual --assign a=1,6 --assign b=36,149')
        self.assertEqual(options['manual_assignments'],{'a':[1,6],'b':[36,149]})
        self.assertEqual(options['members'],['a','b'])
        for command in ['scanall --array auto --assign a=1','scanall --assign a=1 --assign a=36','scancombined --duration nope','scanap --unknown','attack --array auto','stopscan --array auto','sniffpmkid -d','sniffpmkid -l','sniffpmkid -c 6 --channels 1']:
            with self.assertRaises(ValueError):parse(command)
        op,options=parse('sniffpmkid -c 36 --host-only')
        self.assertEqual(op,'start');self.assertEqual(options['mode'],'sniffpmkid');self.assertEqual(options['channels'],[36])
        for name,code in [('sniffpmkid',5),('sniffsae',6),('sniffpwn',7),('sniffpinescan',8),('sniffmultissid',9)]:
            self.assertEqual(encode_plan(1,name,[1,36],250)[4],code)
            self.assertEqual(parse(name)[1]['mode'],name)
        self.assertTrue(explicit('array status'));self.assertTrue(explicit('scanap --array=auto'))
        self.assertFalse(explicit('scanap'))
    def test_complete_nonoverlapping_coverage(self):
        for channels in ([1],[1,6,11],[36,149],[1,6,11,36,40,149,153]):
            for n in range(1,5):
                result=allocate(channels,list('abcd')[:n])
                self.assertEqual(sorted(sum(result.values(),[])),sorted(channels))
                self.assertTrue(all(result.values()))
                if n>=2 and min(channels)<=14<max(channels):
                    self.assertTrue(all(max(c)<=14 or min(c)>14 for c in result.values()))
    def test_stable_identity_not_enumeration_order(self):
        prior={'b':[1,6,11],'a':[36,149]}
        self.assertEqual(allocate([1,6,11,36,149],['a','b'],prior),prior)
        self.assertEqual(allocate([1,6,11,36,149],['b','a'],prior),prior)
    def test_only_passive_native_modes_and_bounded_channels(self):
        for mode in ['attack -t deauth','blespam','unknown']:
            with self.assertRaises(ValueError):encode_plan(1,mode,[1],250)
        for channels in [[],[True],[1,1],[68],[0],[196]]:
            with self.assertRaises(ValueError):validate('scancombined',channels,250)
        self.assertEqual(encode_plan(9,'sniffbeacon',[149,1],250),b'\x09\0\0\0\x02\xfa\0\x02\x01\x95')
    def test_two_boards_keep_one_band_each(self):
        channels=[1,6,11,36,40,44,48,149]
        split=allocate(channels,['board-a','board-b'])
        self.assertEqual(len(split),2)
        self.assertTrue(all(max(group)<=14 or min(group)>14 for group in split.values()))
        self.assertEqual(sorted(sum(split.values(),[])),channels)

class FakeModel:
    def __init__(self):
        self.state={};self.aps={};self.stations={};self.buckets=[];self.lock=threading.RLock()
        self.logs=[];self.seq=0;self.instance='fake';self.log_cleared=0;self.rev=0

class FakeBridge:
    def __init__(self):
        self.model=FakeModel();self.capture_history=collections.deque();self.auto_link_enabled=False;self.calls=[]
        self.state=dict(active=False,generation=0,work_mode='idle',native_mode=0,role='standalone',channels=[],driver_error=0)
        self.fail_connect=False;self.gate=None
    def update(self,**values):self.model.state.update(values)
    def call(self,action,**kw):
        self.calls.append((action,kw))
        if action=='connect':
            if self.fail_connect:raise RuntimeError('simulated capability timeout')
            self.model.state.update(connected=True,verified=True,host_connection={'device_id':kw['expected_device']},capabilities=['passive-array-v1'])
            return {'ok':True}
        if action=='array_release':self.model.state['connected']=False;self.state.update(active=False,native_mode=0,work_mode='idle',channels=[]);return {'ok':True}
        if action=='disconnect':
            self.model.state['connected']=False;self.state.update(active=False,native_mode=0,work_mode='idle',channels=[]);return {'ok':True}
        if action=='console':
            command=kw['command']
            if command=='invalid':raise ValueError('invalid CLI command')
            self.model.seq+=1;self.model.logs.append(dict(id=self.model.seq,t=0,kind='tx',text=command))
            if command=='scanap':self.state.update(active=False,native_mode=6,work_mode='scanap')
            if command=='stopscan':self.state.update(active=False,native_mode=0,work_mode='idle')
            return {'ok':True}
        if action=='survey':
            if kw['operation']=='members':return {'members':kw['members']}
            if kw['operation']=='apply':
                if self.gate:self.gate.wait(2)
                p=kw['plan'];self.state=dict(active=True,generation=p['generation'],work_mode=p['mode'],native_mode=89,
                    role='mixed' if min(p['channels'])<=14<max(p['channels']) else '2.4GHz' if max(p['channels'])<=14 else '5GHz',
                    channels=p['channels'],driver_error=0)
                return {'work_state':dict(self.state)}
            if kw['operation']=='stop':self.state.update(active=False,work_mode='idle',native_mode=0,channels=[])
            return dict(self.state)
        if action=='selection':
            items=kw.get('items') or []
            selected=bool(kw.get('selected',True))
            sources=kw.get('sources') or {}
            if not isinstance(getattr(self.model,'selection',None),dict):self.model.selection={'ap':{},'sta':{}}
            done=[]
            for item in items:
                kind,mac=item['kind'],item['mac'].lower()
                table=self.model.aps if kind=='ap' else self.model.stations
                source=sources.get(kind+':'+mac) or table.get(mac)
                if not isinstance(source,dict):raise ValueError('观察记录已不存在')
                book=self.model.selection.setdefault(kind,{})
                book[mac]={'index':book[mac]['index'] if mac in book else len(book),'selected':selected}
                done.append({'kind':kind,'mac':mac,'selected':selected,'index':book[mac]['index']})
            return {'ok':True,'items':done}
        raise AssertionError(action)

class MembershipTests(unittest.TestCase):
    A='10:bd:a3:e3:4f:00';B='10:bd:a3:f3:a7:18'
    def setUp(self):
        self.now=100.;self.present=[self.A,self.B];self.primary=FakeBridge()
        self.clock=patch('array_coordinator.time.monotonic',lambda:self.now);self.clock.start()
        self.co=ArrayCoordinator(self.primary,FakeBridge,lambda:[dict(serial=i,path='/dev/'+i,label='USB · ESP32') for i in self.present],autostart=False)
        self.co._step()
    def tearDown(self):self.co.pool.shutdown(wait=True);self.clock.stop()
    def advance(self,seconds=1,steps=7):
        self.now+=seconds
        for _ in range(steps):
            for n in self.co.nodes.values():
                if n['future']:
                    try:n['future'].result(2)
                    except Exception:pass
            self.co._step()
    def start(self):
        self.co.command('start',members=[self.A,self.B],channels=[1,6,36,149]);self.advance()
    def test_connect_all_is_independent_and_does_not_start_or_enable_array(self):
        self.co.connection_command('connect');self.advance()
        self.assertFalse(self.co.enabled);self.assertFalse(self.co.wanted)
        self.assertTrue(all(n['ready'] for n in self.co.nodes.values()))
        self.assertTrue(all(d['cooperation_eligible'] for d in self.co.snapshot()['devices']))
        self.assertFalse(any(k.get('operation')=='apply' for n in self.co.nodes.values() for a,k in n['bridge'].calls))
    def test_intentional_disconnect_stays_normal_and_does_not_reconnect(self):
        self.start();self.co.connection_command('disconnect',self.B);self.advance()
        n=self.co.nodes[self.B];self.assertEqual(n['phase'],'disconnected');self.assertIsNone(n['error'])
        self.assertEqual(self.co.snapshot()['topology'],'single')
        count=len(n['bridge'].calls);self.advance(60);self.assertEqual(len(n['bridge'].calls),count)
        self.assertTrue(self.co.wanted)
        self.co.connection_command('disconnect');self.advance()
        self.assertFalse(self.co.enabled);self.assertFalse(self.co.wanted)
        self.present=[];self.advance();self.present=[self.A,self.B];self.advance();self.advance(10)
        self.assertTrue(all(not n['ready'] and not n['error'] for n in self.co.nodes.values()))
        self.co.connection_command('connect');self.advance()
        self.assertTrue(all(n['ready'] for n in self.co.nodes.values()));self.assertFalse(self.co.enabled)
    def test_manual_disconnect_during_apply_drains_then_disconnects(self):
        self.co.command('enable',members=[self.A]);self.advance()
        gate=threading.Event();self.primary.gate=gate
        self.co.command('start',members=[self.A],channels=[1,36]);self.co._step()
        self.co.connection_command('disconnect',self.A);gate.set();self.advance()
        self.assertFalse(self.primary.model.state['connected']);self.assertFalse(self.co.wanted)
        self.assertEqual(self.co.nodes[self.A]['phase'],'disconnected');self.assertIsNone(self.co.nodes[self.A]['error'])
    def test_device_commands_and_logs_remain_scoped(self):
        self.co.connection_command('connect');self.advance()
        self.co.device_command(self.A,'scanap');self.advance()
        a=self.co.nodes[self.A];b=self.co.nodes[self.B]
        self.assertEqual(a['actual']['work_mode'],'scanap');self.assertEqual(b['actual']['work_mode'],'idle')
        self.assertFalse(self.co._eligible(a));self.assertTrue(self.co._eligible(b))
        self.assertEqual([x['text'] for x in self.co.console_snapshot(self.A)['logs']],['scanap'])
        self.assertEqual(self.co.console_snapshot(self.B)['logs'],[])
        with self.assertRaisesRegex(ValueError,'独立任务'):self.co.command('enable',members=[self.A,self.B])
        self.co.device_command(self.A,'stopscan');self.advance()
        self.co.command('enable',members=[self.A,self.B]);self.advance()
        with self.assertRaisesRegex(ValueError,'协同管理'):self.co.device_command(self.A,'scanap')
    def test_bad_cli_is_not_a_connection_failure(self):
        self.co.connection_command('connect',self.A);self.advance()
        with self.assertRaisesRegex(ValueError,'invalid'):self.co.device_command(self.A,'invalid')
        self.advance();self.assertTrue(self.co.nodes[self.A]['ready']);self.assertIsNone(self.co.nodes[self.A]['error'])
    def test_readonly_member_console_preserves_channel_assignments(self):
        from concurrent.futures import Future
        self.start();before=dict(self.co.assignment);generation=self.co.generation
        n=self.co.nodes[self.A];reply=Future()
        n.update(future=reply,operation='console',future_plan='deviceinfo')
        try:
            self.co._step()
            self.assertEqual(self.co.assignment,before)
            self.assertEqual(self.co.generation,generation)
            self.assertTrue(self.co._eligible(n))
            self.assertEqual(self.co.snapshot()['phase'],'running')
        finally:reply.set_result(dict(work_state=dict(n['actual']),console=[]))
        self.advance(0)
        self.assertEqual(self.co.assignment,before)
    def test_hotplug_dual_single_dual_and_visible_reconfiguration(self):
        self.start();self.assertEqual(self.co.snapshot()['topology'],'dual')
        self.assertFalse(self.co.snapshot()['missing_channels'])
        self.present=[self.A];self.now+=2;self.co._step()
        snap=self.co.snapshot();self.assertEqual(snap['phase'],'reconfiguring')
        self.assertTrue(any('断开' in e['message'] for e in snap['events']))
        self.advance();self.assertEqual(self.co.snapshot()['topology'],'single')
        self.assertEqual(self.co.nodes[self.A]['actual']['channels'],[1,6,36,149])
        self.present=[self.A,self.B];self.advance();self.assertEqual(self.co.nodes[self.B]['phase'],'stabilizing')
        self.advance(6);self.assertEqual(self.co.snapshot()['topology'],'dual')
        self.co.command('stop');self.advance();self.assertEqual(self.co.snapshot()['topology'],'idle')
        self.present=[];self.advance();self.present=[self.A,self.B];self.advance();self.advance(6)
        self.assertFalse(self.co.wanted);self.assertEqual(self.co.snapshot()['topology'],'idle')
    def test_connect_error_has_stage_hint_and_bounded_retry(self):
        self.primary.fail_connect=True;self.co.command('enable',members=[self.A]);self.advance()
        n=self.co.nodes[self.A];self.assertEqual(n['error']['stage'],'connect');self.assertIn('timeout',n['error']['message'])
        self.assertGreater(n['retry_at'],self.now)
        self.assertFalse(self.co.snapshot()['devices'][0]['confirmed'])
    def test_stop_during_apply_does_not_restart(self):
        self.co.command('enable',members=[self.A]);self.advance()
        gate=threading.Event();self.primary.gate=gate
        self.co.command('start',members=[self.A],channels=[1,36]);self.co._step()
        self.co.command('stop');gate.set();self.advance()
        self.assertFalse(self.primary.state['active']);self.assertFalse(self.co.wanted)
        count=sum(a=='survey' and k['operation']=='apply' for a,k in self.primary.calls)
        self.advance(10);self.assertEqual(sum(a=='survey' and k['operation']=='apply' for a,k in self.primary.calls),count)
    def test_reused_primary_rechecks_physical_identity(self):
        self.co.command('enable',members=[self.A]);self.advance()
        self.primary.model.state['host_connection']['device_id']=self.B
        self.co.command('start',members=[self.A],channels=[1,36]);self.advance()
        self.assertEqual(self.primary.model.state['host_connection']['device_id'],self.A)
        self.assertEqual(self.co.snapshot()['topology'],'single')
    def test_disk_failure_stops_task_with_visible_error(self):
        from types import SimpleNamespace
        self.start();self.primary.capture_sink=SimpleNamespace(error='capture sink size limit')
        self.advance()
        self.assertFalse(self.co.wanted)
        self.assertFalse(any(n['actual']['active'] for n in self.co.nodes.values()))
        self.assertTrue(any(d['error'] and d['error']['stage']=='capture' for d in self.co.snapshot()['devices']))
    def test_merge_preserves_sources_without_inheriting_offline_inference(self):
        self.start();a=self.co.nodes[self.A]['bridge'];b=self.co.nodes[self.B]['bridge']
        a.model.aps['ap']=dict(last=10,online=False,ssid='old')
        b.model.aps['ap']=dict(last=20,online=True,ssid='new')
        result=self.co.decorate({})['aps']
        self.assertEqual(len(result),1);self.assertEqual(result[0]['ssid'],'new')
        self.assertEqual(set(result[0]['sources']),{self.A,self.B})
        self.assertIsNone(result[0]['online']);self.assertTrue(result[0]['coverage_unknown'])
        self.assertFalse(a.model.aps['ap']['online'])
    def test_handoff_retains_known_name_and_combines_observation_counts(self):
        self.start();a=self.co.nodes[self.A]['bridge'];b=self.co.nodes[self.B]['bridge']
        a.model.aps['ap']=dict(first=1,last=10,named=True,ssid='lab',samples=4)
        b.model.aps['ap']=dict(first=8,last=20,named=False,ssid='隐藏网络',samples=3)
        a.model.buckets=[[9,3],[10,1]];b.model.buckets=[[10,2],[20,1]]
        result=self.co.decorate({});ap=result['aps'][0]
        self.assertEqual((ap['ssid'],ap['first'],ap['last'],ap['samples']),('lab',1,20,7))
        self.assertEqual(result['activity'],[[9,3],[10,3],[20,1]])
    def test_disable_retains_both_independent_connections(self):
        self.start();self.co.command('disable');self.advance()
        self.assertFalse(self.co.enabled);self.assertFalse(self.co.wanted)
        self.assertTrue(all(n['ready'] and n['bridge'].model.state['connected'] for n in self.co.nodes.values()))
        self.assertTrue(all(n['indicator_members']==[0,0] for n in self.co.nodes.values()))
        self.assertFalse(any(action=='array_release' for n in self.co.nodes.values() for action,kw in n['bridge'].calls))
    def test_interrupted_file_on_disconnected_member_does_not_stop_survivor(self):
        from types import SimpleNamespace
        self.start();self.primary.capture_sink=SimpleNamespace(error='capture end boundary unknown')
        self.primary.model.state['connected']=False
        self.advance()
        self.assertTrue(self.co.wanted);self.assertEqual(self.co.snapshot()['topology'],'single')
    def test_manual_ownership_fallback_and_restore(self):
        assignments={self.A:[36,149],self.B:[1,6]}
        self.co.native_command(f'scanall --array manual --assign {self.A}=36,149 --assign {self.B}=1,6')
        self.advance()
        self.assertEqual(self.co.assignment,assignments)
        self.assertTrue(all(n['indicator_members']==[2,2] for n in self.co.nodes.values()))
        self.present=[self.A];self.advance(2)
        self.assertEqual(self.co.assignment,{self.A:[1,6,36,149]})
        self.assertEqual(self.co.nodes[self.A]['indicator_members'],[2,1])
        self.present=[self.A,self.B];self.advance();self.advance(6)
        self.assertEqual(self.co.assignment,assignments)
        self.co.native_command('scancombined');self.advance()
        self.assertEqual(self.co.distribution,'manual');self.assertEqual(self.co.assignment,assignments)
        before=sum(action=='survey' and kw['operation']=='members' for n in self.co.nodes.values() for action,kw in n['bridge'].calls)
        self.advance(30)
        after=sum(action=='survey' and kw['operation']=='members' for n in self.co.nodes.values() for action,kw in n['bridge'].calls)
        self.assertEqual(before,after)
        self.co.command('stop');self.advance()
        self.assertTrue(all(n['indicator_members']==[2,2] for n in self.co.nodes.values()))
        self.co.command('disable');self.advance()
        self.assertEqual(self.co.nodes[self.A]['indicator_members'],[0,0])
    def test_invalid_manual_configuration_keeps_previous_task(self):
        self.start();prior=self.co.snapshot()
        with self.assertRaisesRegex(ValueError,'完整覆盖'):
            self.co.command('start',distribution='manual',manual_assignments={self.A:[1,6],self.B:[6,36,149]})
        self.assertEqual(self.co.snapshot(),prior)
    def test_per_device_metrics_are_not_primary_copies(self):
        self.start()
        for i,n in enumerate(self.co.nodes.values()):
            n['bridge'].model.metrics={'temperature_c':30+i,'uptime_ms':100*(i+1)}
            n['bridge'].model.metric_history=[[1,30+i,5,6]]
        snapshot=self.co.snapshot()
        self.assertEqual([d['performance']['metrics']['temperature_c'] for d in snapshot['devices']],[30,31])
        snapshot['devices'][0]['performance']['metrics']['temperature_c']=100
        self.assertEqual(self.co.snapshot()['devices'][0]['performance']['metrics']['temperature_c'],30)
    def test_native_sniff_command_uses_automatic_band_split(self):
        self.co.native_command('sniffpwn');self.advance()
        groups=list(self.co.assignment.values())
        self.assertEqual((self.co.mode,self.co.distribution),('sniffpwn','auto'))
        self.assertEqual(len(groups),2)
        self.assertTrue(all(max(c)<=14 or min(c)>14 for c in groups))
        self.assertTrue(any(c<=14 for group in groups for c in group) and any(c>14 for group in groups for c in group))
        self.co.native_command('sniffpmkid -c 11');self.advance()
        self.assertEqual(sorted(self.co.assignment.values()),[[11]])
    def test_point_batch_uses_the_other_boards_observation_and_keeps_the_plan(self):
        self.start();mac='aa:bb:cc:dd:ee:01';sta='02:aa:bb:cc:dd:11'
        a=self.co.nodes[self.A];b=self.co.nodes[self.B]
        b['bridge'].model.aps[mac]=dict(ssid='lab',channel=36,rssi=-40,last=20,named=True,security='WPA2')
        b['bridge'].model.stations[sta]=dict(mac=sta,ap=mac,rssi=-55,last=21,channel=36)
        before=dict(self.co.assignment);applied={i:n['applied'] for i,n in self.co.nodes.items()}
        result=self.co.assign_selection(self.A.upper(),[{'kind':'ap','mac':mac},{'kind':'sta','mac':sta}])
        self.assertEqual(result['device_id'],self.A)
        chosen=[kw for action,kw in a['bridge'].calls if action=='selection']
        self.assertEqual(len(chosen),1)
        self.assertEqual(chosen[0]['sources']['ap:'+mac]['ssid'],'lab')
        self.assertEqual(chosen[0]['sources']['ap:'+mac]['channel'],36)
        self.assertEqual(chosen[0]['sources']['sta:'+sta]['ap'],mac)
        self.assertFalse(any(action=='selection' for action,kw in b['bridge'].calls))
        self.assertTrue(a['ready']);self.assertEqual(a['phase'],'active');self.assertIsNone(a['error'])
        self.assertEqual(self.co.assignment,before)
        self.assertEqual({i:n['applied'] for i,n in self.co.nodes.items()},applied)
        b['bridge'].model.selection={'ap':{mac:{'index':7,'selected':False}},'sta':{}}
        merged=self.co.decorate({})['selection']['ap'][mac]
        self.assertEqual(merged['devices'],[self.A]);self.assertTrue(merged['selected']);self.assertEqual(merged['index'],0)
        self.advance();self.assertTrue(a['ready']);self.assertIsNone(a['error']);self.assertEqual(a['phase'],'active')
    def test_point_unknown_or_disconnected_device_is_refused(self):
        items=[{'kind':'ap','mac':'11:22:33:44:55:66'}]
        with self.assertRaisesRegex(ValueError,'请先连接该设备'):self.co.assign_selection('aa:bb:cc:dd:ee:ff',items)
        self.co.connection_command('connect');self.advance()
        self.co.connection_command('disconnect',self.B);self.advance()
        with self.assertRaisesRegex(ValueError,'请先连接该设备'):self.co.assign_selection(self.B,items)
        self.assertEqual(self.co.nodes[self.B]['phase'],'disconnected')
    def test_selection_error_does_not_drop_the_link(self):
        self.start()
        with self.assertRaisesRegex(ValueError,'观察记录已不存在'):
            self.co.assign_selection(self.A,[{'kind':'ap','mac':'aa:bb:cc:dd:ee:99'}])
        self.advance()
        self.assertTrue(self.co.nodes[self.A]['ready']);self.assertIsNone(self.co.nodes[self.A]['error'])
        self.assertTrue(self.co.wanted)

class WorkingStateTests(unittest.TestCase):
    def test_observed_mode_updates_even_during_manual_task(self):
        from types import SimpleNamespace
        from server import Model,Bridge
        b=SimpleNamespace(model=Model())
        b.model.state.update(mode='console',work_state={'active':True,'native_mode':89,'role':'5GHz'})
        Bridge.apply_observed_mode(b,{'wifi_mode':89,'ble_active':False})
        self.assertEqual(b.model.state['work_mode'],'scancombined')
        self.assertEqual(b.model.state['work_role'],'5GHz')
        Bridge.apply_observed_mode(b,{'wifi_mode':0,'ble_active':False})
        self.assertEqual(b.model.state['work_mode'],'idle')
        self.assertEqual(b.model.state['work_role'],'standalone')
        Bridge.apply_observed_mode(b,{'wifi_mode':49,'ble_active':False})
        self.assertEqual(b.model.state['work_mode'],'scanall')
        Bridge.apply_observed_mode(b,{'wifi_mode':6,'ble_active':False})
        self.assertEqual(b.model.state['work_mode'],'scanap')

if __name__=='__main__':unittest.main()
