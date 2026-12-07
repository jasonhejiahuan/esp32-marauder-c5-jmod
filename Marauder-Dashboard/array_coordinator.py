"""USB passive-survey membership, visible reconfiguration and bounded recovery."""
import concurrent.futures
import copy
import re
import threading
import time
from collections import deque
from passive_plan import MODES,DEFAULT_CHANNELS,validate,allocate,allocate_manual
from array_commands import parse as parse_command,HELP as COMMAND_HELP

class ArrayCoordinator:
    def __init__(self,primary,bridge_factory,enumerate_ports,autostart=True):
        self.primary=primary;self.factory=bridge_factory;self.enumerate=enumerate_ports
        self.lock=threading.RLock();self.changed=threading.Event();self.running=True
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=4,thread_name_prefix='array-device')
        self.nodes={};self.selected=[];self.enabled=False;self.wanted=False
        self.mode='scancombined';self.channels=list(DEFAULT_CHANNELS);self.dwell=250;self.deadline=None
        self.distribution='auto';self.manual_assignments={}
        self.generation=0;self.assignment={};self.signature=None;self.events=deque(maxlen=30)
        self.last_inventory=0;self.last_publish=None;self.event_seq=0
        self.console_logs=deque(maxlen=500);self.console_seq=0;self.console_cleared=0
        self.thread=threading.Thread(target=self._loop,daemon=True,name='array-coordinator')
        if autostart:self.thread.start()

    def event(self,message,level='info'):
        self.event_seq+=1;self.events.append(dict(id=self.event_seq,at=time.time(),level=level,message=message))
        self._log(message,'error' if level=='error' else 'system')

    def _log(self,message,kind='system'):
        self.console_seq+=1;self.console_logs.append(dict(id=self.console_seq,t=time.time(),kind=kind,text=message))

    def connection_command(self,operation,device_id=None):
        with self.lock:
            if device_id is not None and not isinstance(device_id,str):raise ValueError('设备 ID 格式无效')
            self._inventory()
            if operation not in {'connect','disconnect'}:raise ValueError('未知连接操作')
            ids=[device_id] if device_id else [i for i,n in self.nodes.items() if operation=='disconnect' or n['present'] or n['ready']]
            if (operation=='connect' and (not ids or len(ids)>4)) or any(i not in self.nodes for i in ids):raise ValueError('请选择 1–4 块已发现的设备')
            for identity in ids:
                n=self.nodes[identity]
                n['connection_wanted']=operation=='connect';n['manual_disconnected']=operation=='disconnect'
                n['error']=None;n['capture_error']=None;n['retry_at']=0
                if operation=='disconnect':n['phase']='disconnecting' if n['future'] or n['ready'] else 'disconnected'
            if operation=='disconnect' and set(self.selected).issubset(ids):
                self.enabled=False;self.wanted=False;self.deadline=None
            self.event(('正在连接 ' if operation=='connect' else '正在手动断开 ')+str(len(ids))+' 块设备。')
            self.changed.set();self.publish();return {'ok':True,'accepted':True,'array':self.snapshot()}

    def console_snapshot(self,identity,since=0):
        with self.lock:
            if identity=='array':
                return dict(instance='array',seq=self.console_seq,log_cleared=self.console_cleared,connected=True,
                    logs=[dict(x) for x in self.console_logs if x['id']>since],command_help=COMMAND_HELP.splitlines())
            n=self.nodes.get(identity);b=n and n['bridge']
            if not n:raise ValueError('设备不存在')
            if not b:return dict(instance=identity,seq=0,log_cleared=0,connected=False,logs=[],command_help=[])
            with b.model.lock:
                return dict(instance=b.model.instance,seq=b.model.seq,log_cleared=b.model.log_cleared,
                    connected=bool(n['ready'] and b.model.state.get('connected')),
                    logs=copy.deepcopy([x for x in b.model.logs if x['id']>since]),command_help=list(b.model.state.get('command_help',[])))

    def clear_console(self,identity):
        with self.lock:
            if identity=='array':
                self.console_logs.clear();self.console_seq+=1;self.console_cleared=self.console_seq;self.publish()
                return {'ok':True,'through':self.console_seq}
            n=self.nodes.get(identity);b=n and n['bridge']
            if not b:raise ValueError('设备尚未连接')
            with b.model.lock:
                b.model.logs.clear();b.model.log_cleared=b.model.seq;b.model.rev+=1
                return {'ok':True,'through':b.model.seq}

    def device_command(self,identity,command):
        if not isinstance(identity,str) or not isinstance(command,str) or not command.strip():raise ValueError('设备 ID 或命令格式无效')
        with self.lock:
            n=self.nodes.get(identity);previous=n and n['future']
            waitable=bool(n and n['operation'] in {'status','members'})
        if previous and waitable:
            previous.result(6)
            with self.lock:
                if n['future'] is previous:self._finish(n,time.monotonic())
        with self.lock:
            n=self.nodes.get(identity)
            if not n or not n['ready'] or n.get('manual_disconnected'):raise ValueError('请先连接该设备')
            if self.enabled and identity in self.selected and command.strip() not in {'info','help','deviceinfo','channel','protocolinfo'}:
                raise ValueError('该板正在协同管理中；请切到协同标签控制整个任务，或停用协同后单独控制')
            if n['future']:raise ValueError('该设备正在处理请求，请稍后再试')
            self._submit(n,'console',command);future=n['future']
        # Each board retains its own owner queue. No coordinator lock while waiting on I/O.
        result=future.result(20)
        self.changed.set()
        return dict(ok=True,device_id=identity,work_state=result['work_state'],console=result.get('console',[]))

    def assign_selection(self,identity,items,selected=True):
        if not isinstance(identity,str) or not identity.strip():raise ValueError('请选择要指向的 ESP32')
        if type(selected) is not bool or not isinstance(items,list) or not 1<=len(items)<=64:raise ValueError('无效选择')
        identity=identity.strip().lower()
        with self.lock:
            self._inventory()
            key=next((k for k in self.nodes if k.lower()==identity),None)
            n=self.nodes.get(key) if key else None
            previous=n and n['future']
            waitable=bool(n and n['operation'] in {'status','members'})
        if previous and waitable:
            previous.result(6)
            with self.lock:
                if n['future'] is previous:self._finish(n,time.monotonic())
        fallback=False
        with self.lock:
            key=next((k for k in self.nodes if k.lower()==identity),None)
            n=self.nodes.get(key) if key else None
            if not n or not n['ready'] or n.get('manual_disconnected') or not n.get('bridge'):
                primary_id=((self.primary.model.state.get('host_connection') or {}).get('device_id') or '').lower()
                if identity==primary_id and self.primary.model.state.get('verified'):fallback=True
                else:raise ValueError('请先连接该设备')
            elif n['future']:raise ValueError('该设备正在处理请求，请稍后再试')
            else:
                sources=self._observation_sources(items)
                self._submit(n,'selection',dict(items=items,selected=selected,sources=sources))
                future=n['future'];node_id=n['id']
        if fallback:return self.primary.call('selection',items=items,selected=selected)
        try:result=future.result(25)
        except Exception as error:raise ValueError(str(error)) from error
        self.changed.set()
        return dict(result,device_id=node_id)

    def _observation_sources(self,items):
        sources={}
        for item in items:
            if not isinstance(item,dict):continue
            kind,mac=item.get('kind'),(item.get('mac') or '').lower()
            if kind not in ('ap','sta') or not mac:continue
            best=None
            for node in self.nodes.values():
                bridge=node.get('bridge')
                if not bridge:continue
                with bridge.model.lock:
                    table=bridge.model.aps if kind=='ap' else bridge.model.stations
                    row=table.get(mac)
                    if row and (best is None or row.get('last',0)>=best.get('last',0)):best=copy.deepcopy(row)
            if best is None and self.primary:
                with self.primary.model.lock:
                    table=self.primary.model.aps if kind=='ap' else self.primary.model.stations
                    row=table.get(mac)
                    if row:best=copy.deepcopy(row)
            if best:sources[kind+':'+mac]=best
        return sources

    def _work_state(self,bridge):
        if 'passive-array-v1' in bridge.model.state.get('capabilities',[]):return bridge.call('survey',operation='status')
        with bridge.model.lock:
            return dict(active=False,work_mode=bridge.model.state.get('work_mode','unknown'),native_mode=(getattr(bridge.model,'metrics',None) or {}).get('wifi_mode'),role='standalone',channels=[])

    def command(self,operation='status',**options):
        with self.lock:
            if operation=='status':return self.snapshot()
            if operation in {'enable','start','configure'}:
                members=options.get('members',self.selected or [k for k,n in self.nodes.items() if n['present']][:4])
                if not isinstance(members,list) or not 1<=len(members)<=4 or len(set(members))!=len(members) or any(k not in self.nodes for k in members):
                    raise ValueError('请选择 1–4 块已发现的原生 USB C5；同一设备不能重复加入')
                mode=options.get('mode',self.mode)
                dwell=options.get('dwell_ms',100 if mode=='sniffraw' and mode!=self.mode else self.dwell)
                channels=validate(mode,options.get('channels',self.channels),dwell)
                duration=options.get('duration',0)
                if type(duration) not in (int,float) or not 0<=duration<=86400:raise ValueError('采集时长须为 0–86400 秒；0 为连续采集')
                distribution=options.get('distribution',self.distribution)
                if distribution not in {'auto','manual'}:raise ValueError('分工方式须为 auto 或 manual')
                preferred=options.get('manual_assignments',self.manual_assignments) if distribution=='manual' else {}
                if distribution=='manual':
                    if not isinstance(preferred,dict) or set(preferred)!=set(members):raise ValueError('手动分工须为每个所选成员指定信道')
                    preferred={i:validate(mode,c,dwell) for i,c in preferred.items()}
                    if sorted(c for group in preferred.values() for c in group)!=channels:raise ValueError('手动分工必须完整覆盖所选信道，且不能重复')
                for identity in members:
                    n=self.nodes[identity]
                    if n['future'] and n['operation'] in {'console','disconnect'}:raise ValueError('设备正在处理独立操作，请稍后再启用协同')
                    if n['ready'] and (n['actual'] or {}).get('native_mode',0) and not n['applied']:
                        raise ValueError('设备 '+identity+' 正在执行独立任务，请先在对应控制台停止')
                    if n['ready'] and 'passive-array-v1' not in n['bridge'].model.state.get('capabilities',[]):
                        raise ValueError('设备 '+identity+' 的固件不支持协同')
                self.selected=list(members);self.mode=mode;self.channels=channels;self.dwell=dwell
                if operation!='configure':self.enabled=True
                self.distribution=distribution;self.manual_assignments=copy.deepcopy(preferred)
                if operation=='start':
                    self.wanted=True;self.deadline=time.monotonic()+duration if duration else None
                    for n in self.nodes.values():n['capture_error']=None
                for n in self.nodes.values():
                    if self.enabled and n['id'] in members:
                        n['retry_at']=min(n['retry_at'],time.monotonic());n['connection_wanted']=True;n['manual_disconnected']=False
                self.event('正在核对成员并重新配置。界面只在固件确认后显示实际角色。')
            elif operation in {'stop','disable'}:
                self.wanted=False;self.deadline=None
                if operation=='disable':self.enabled=False
                self.event('正在停用协同并停止采集；各设备连接保留，可分别控制。' if operation=='disable' else '正在停止协同采集；设备重连不会重新启动已停止的任务。')
            elif operation=='retry':
                for n in self.nodes.values():
                    if n['id'] in self.selected:n['retry_at']=0;n['error']=None
                self.event('已请求重新核对设备状态；不重放结果不明的启动命令。')
            else:raise ValueError('未知协同操作')
            self.changed.set();self.publish();return {'ok':True,'accepted':True,'array':self.snapshot()}

    def native_command(self,command,duration=0):
        operation,options=parse_command(command,duration)
        result={'ok':True,'help':COMMAND_HELP} if operation=='help' else self.command(operation,**options)
        with self.lock:
            self._log('> '+command,'tx')
            if operation=='help':self._log(COMMAND_HELP)
            elif operation=='status':
                self._log('\n'.join(d['device_id']+' · '+d['phase']+' · '+str((d['actual'] or {}).get('work_mode','unknown')) for d in result['devices']))
            else:self._log('协同请求已接受；以各板实际状态为准。')
            self.publish()
        return result

    def _inventory(self):
        now=time.monotonic()
        if now-self.last_inventory<1:return
        self.last_inventory=now
        discovered={}
        for p in self.enumerate():
            identity=(p.get('serial') or '').lower()
            if p.get('label','').startswith('USB') and re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',identity):
                discovered[identity]=p['path']
        for identity,path in discovered.items():
            if identity not in self.nodes:
                self.nodes[identity]=dict(id=identity,port=path,present=True,bridge=None,ready=False,phase='detected',
                    future=None,operation=None,submitted=0,stable_at=now,seen=True,retry_at=0,error=None,actual=None,
                    applied=None,target=None,last_status=0,sampled_at=None,releases=0)
                self.nodes[identity].update(connection_wanted=False,manual_disconnected=False)
                self.event('发现 USB 设备 '+identity+'；加入前将核对固件能力。')
            n=self.nodes[identity]
            if not n['present']:
                n['stable_at']=now+5;n['phase']='disconnected' if n.get('manual_disconnected') else 'stabilizing'
                self.event(identity+' 已重新接入，正在等待连接稳定并核对身份。')
            n['present']=True;n['port']=path
        for identity,n in self.nodes.items():
            if identity not in discovered and n['present']:
                n['present']=False;n['ready']=False;n['phase']='offline';n['applied']=None
                if n.get('connection_wanted') and not n.get('manual_disconnected'):
                    n['error']=dict(stage='usb',message='USB 设备已拔出',hint='重新插入同一设备后将自动核对；独立任务不会自动重启。')
                    self.event(identity+' USB 已断开，正在核对剩余成员。','warning')
                else:n['error']=None

    def _bridge(self,n):
        if n['bridge'] is None:
            identity=((self.primary.model.state.get('host_connection') or {}).get('device_id') or '').lower()
            primary_used=any(x['bridge'] is self.primary for x in self.nodes.values())
            if not primary_used and (identity==n['id'] or not self.primary.model.state.get('connected')):n['bridge']=self.primary
            else:n['bridge']=self.factory()
        return n['bridge']

    def _submit(self,n,operation,plan=None):
        bridge=self._bridge(n);n['operation']=operation;n['submitted']=time.monotonic()
        n['future_plan']=copy.deepcopy(plan)
        if operation=='connect':
            n['phase']='connecting';n['error']=None
            def work():
                current=(bridge.model.state.get('host_connection') or {}).get('device_id')
                if current!=n['id'] or not bridge.model.state.get('verified') or not bridge.model.state.get('connected'):
                    bridge.call('connect',port=n['port'],mode='SINGLE_LINK',expected_device=n['id'],discovery_timeout=4)
                bridge.auto_link_enabled=False
                return self._work_state(bridge)
        elif operation=='disconnect':
            n['phase']='disconnecting'
            def work():return bridge.call('disconnect')
        elif operation=='console':
            def work():
                since=bridge.model.seq;bridge.call('console',command=plan)
                state=self._work_state(bridge)
                with bridge.model.lock:logs=copy.deepcopy([x for x in bridge.model.logs if x['id']>since])
                return dict(work_state=state,console=logs)
        elif operation=='selection':
            def work():return bridge.call('selection',**plan)
        elif operation=='release':
            graceful=n['ready'] and not (n['actual'] or {}).get('active') and not n['error']
            def work():return bridge.call('array_release',graceful=graceful)
        elif operation=='members':
            def work():return bridge.call('survey',operation='members',members=plan) if 'passive-array-v1' in bridge.model.state.get('capabilities',[]) else {'members':plan}
        elif operation=='status':
            def work():return self._work_state(bridge)
        else:
            if operation=='apply':n['phase']='configuring';n['applied']=None;self.event(n['id']+' 正在应用信道分工，等待固件确认。')
            elif operation=='stop':n['phase']='stopping'
            def work():return bridge.call('survey',operation=operation,**({'plan':plan} if plan else {}))
        n['future']=self.pool.submit(work)

    def _finish(self,n,now):
        future=n['future']
        if future is None or not future.done():return
        operation=n['operation'];plan=n.get('future_plan');n['future']=None;n['operation']=None
        try:
            result=future.result()
            if operation=='disconnect':
                n.update(ready=False,applied=None,actual=None,indicator_members=None,error=None,capture_error=None,phase='disconnected')
                self.event(n['id']+' 已手动断开。');return
            if operation=='members':n['indicator_members']=plan;return
            if operation=='selection':return
            if operation=='release':
                n['ready']=False;n['applied']=None;n['actual']=None
                n['indicator_members']=None
                n['phase']='disconnected' if n.get('manual_disconnected') else 'error' if n['error'] else 'detected' if n['present'] else 'offline'
                return
            state=result.get('work_state',result)
            if operation=='connect':n['indicator_members']=None
            n['actual']=state;n['sampled_at']=time.time();n['last_status']=now;n['ready']=n['present']
            if not n['present']:n['phase']='offline';return
            n['error']=None
            if operation=='apply':
                n['applied']=(plan['mode'],tuple(plan['channels']),plan['dwell_ms'])
                self.event(n['id']+' 已确认角色 '+state['role']+'，信道 '+', '.join(map(str,state['channels']))+'。')
            elif operation=='stop':n['applied']=None
            elif operation=='status' and n['applied'] and not state['active'] and self.wanted:
                raise RuntimeError('设备报告采集已停止，驱动错误 '+str(state['driver_error']))
            n['phase']='active' if state['active'] or state.get('native_mode') else 'ready'
        except Exception as error:
            if n.get('manual_disconnected'):
                n.update(ready=False,applied=None,actual=None,error=None,phase='disconnecting' if n['bridge'].model.state.get('connected') else 'disconnected')
                return
            if operation in {'console','selection'}:
                # A selection or CLI error stays on that operation. It is not a lost USB session.
                self._log(n['id']+'：'+str(error),'error');return
            n['ready']=False;n['applied']=None;n['phase']='error' if n['present'] else 'offline'
            n['error']=dict(stage=operation,message=str(error)[:500],hint='检查供电、USB 和对应板型固件；结果不明时先释放会话，再核对实际状态。')
            n['retry_at']=now+14;n['releases']+=1
            self.event(n['id']+'：'+str(error)[:200],'error')
            if operation!='release':self._submit(n,'release')

    def _step(self):
        now=time.monotonic();self._inventory()
        primary_id=((self.primary.model.state.get('host_connection') or {}).get('device_id') or '').lower()
        if primary_id in self.nodes and self.primary.model.state.get('connected') and self.primary.model.state.get('verified'):
            n=self.nodes[primary_id]
            if n['bridge'] is None and not any(x['bridge'] is self.primary for x in self.nodes.values()):
                n['bridge']=self.primary;n['connection_wanted']=True
        if self.deadline and now>=self.deadline:
            self.wanted=False;self.deadline=None;self.event('定时协同采集已结束，正在停止各板。')
        for n in self.nodes.values():self._finish(n,now)
        for identity,n in self.nodes.items():
            selected=self.enabled and identity in self.selected
            if n.get('manual_disconnected'):
                if not n['future']:
                    if n['bridge'] and n['bridge'].model.state.get('connected'):self._submit(n,'disconnect')
                    else:n.update(ready=False,applied=None,actual=None,error=None,phase='disconnected')
                continue
            if not n['present']:
                if n['bridge'] and n['bridge'].model.state.get('connected') and not n['future']:self._submit(n,'release')
                continue
            if n['ready'] and ((n['bridge'].model.state.get('host_connection') or {}).get('device_id') or '').lower()!=identity:
                n['ready']=False;n['applied']=None;n['actual']=None;n['retry_at']=0
            sink=getattr(n['bridge'],'capture_sink',None)
            if self.wanted and n['ready'] and n['bridge'].model.state.get('connected') and n['applied'] and sink and sink.error and not n.get('capture_error'):
                n['capture_error']=dict(stage='capture',message=sink.error,hint='采集已请求停止。保存已有 PCAP 并检查磁盘空间或文件大小限制，再开始新任务。')
                self.wanted=False;self.deadline=None;self.event(identity+' PCAP 写入失败：'+sink.error+'；正在停止协同采集。','error')
            if n.get('connection_wanted') and not n['ready'] and not n['future'] and now>=max(n['stable_at'],n['retry_at']):self._submit(n,'connect')
            if n['ready'] and not n['bridge'].model.state.get('connected'):
                n['ready']=False;n['applied']=None;n['actual']=None;n['retry_at']=now+5;n['phase']='error'
                n['error']=dict(stage='connection',message='设备会话已中断',hint='正在重新核对连接；协同任务按剩余成员调整，独立任务不会自动重启。')
                self.event(identity+' 会话中断，正在重新配置。','warning')
        eligible=[i for i,n in self.nodes.items() if self.enabled and i in self.selected and self._eligible(n)]
        assignments=(allocate_manual(self.manual_assignments,eligible,self.assignment) if self.distribution=='manual'
                     else allocate(self.channels,eligible,self.assignment)) if self.wanted else {}
        signature=(self.mode,self.dwell,tuple((i,tuple(c)) for i,c in sorted(assignments.items())))
        if signature!=self.signature:
            self.generation+=1;self.signature=signature;self.assignment=assignments
        for identity,n in self.nodes.items():
            channels=assignments.get(identity,[])
            target=(self.mode,tuple(channels),self.dwell) if channels else None;n['target']=target
            if n['future'] or not n['ready'] or n.get('manual_disconnected'):continue
            actual=n['actual'] or {}
            members=[len(self.selected),len(eligible)] if self.enabled and identity in self.selected else [0,0]
            if not target and actual.get('active') and n['applied']:
                self._submit(n,'stop')
            elif n.get('indicator_members')!=members:
                self._submit(n,'members',members)
            elif target and n['applied']!=target:
                self._submit(n,'apply',dict(generation=self.generation,mode=self.mode,channels=channels,dwell_ms=self.dwell))
            elif now-n['last_status']>=(1 if self.wanted else 2):self._submit(n,'status')

    def decorate(self,snapshot):
        with self.lock:
            if not self.enabled:return snapshot
            merged={'aps':{},'stations':{}};activity={}
            for identity,n in self.nodes.items():
                if identity not in self.selected or not n['bridge']:continue
                model=n['bridge'].model
                with model.lock:
                    for second,count in model.buckets:activity[second]=activity.get(second,0)+count
                    for kind,rows in [('aps',model.aps),('stations',model.stations)]:
                        for key,row in rows.items():
                            old=merged[kind].get(key);sources=(old or {}).get('sources',[])+[identity]
                            samples=(old or {}).get('samples',0)+row.get('samples',0)
                            chosen=old if old and old.get('last',0)>row.get('last',0) else copy.deepcopy(row)
                            if kind=='aps' and not chosen.get('named'):
                                named=old if old and old.get('named') else row if row.get('named') else None
                                if named:chosen['ssid']=named['ssid'];chosen['named']=True
                            chosen['sources']=sources;chosen['samples']=samples
                            if old and 'first' in old and 'first' in row:chosen['first']=min(old['first'],row['first'])
                            # No missing-observation inference across unequal channel coverage.
                            chosen['coverage_unknown']=True;chosen['online']=None;merged[kind][key]=chosen
            selection={'ap':{},'sta':{}}
            for identity,n in self.nodes.items():
                bridge=n.get('bridge')
                if not bridge:continue
                with bridge.model.lock:
                    board=getattr(bridge.model,'selection',None) or {}
                    for kind in ('ap','sta'):
                        for mac,info in (board.get(kind) or {}).items():
                            if not isinstance(info,dict):continue
                            slot=selection[kind].setdefault(mac,{'index':info.get('index'),'selected':False,'devices':[]})
                            if info.get('selected') and identity not in slot['devices']:
                                slot['selected']=True;slot['devices'].append(identity)
                            if slot.get('index') is None:slot['index']=info.get('index')
            snapshot['aps']=sorted(merged['aps'].values(),key=lambda x:x.get('last',0),reverse=True)[:2000]
            snapshot['stations']=sorted(merged['stations'].values(),key=lambda x:x.get('last',0),reverse=True)[:2000]
            snapshot['activity']=[list(item) for item in sorted(activity.items())[-120:]]
            snapshot['selection']=selection
            return snapshot

    def snapshot(self):
        with self.lock:
            devices=[];covered=set();active=0
            for identity,n in self.nodes.items():
                bridge=n['bridge'];state=n['actual'];matching=n['applied'] is not None and n['applied']==n['target']
                confirmed=n['ready'] and bool(state and state.get('active'))
                if confirmed:active+=1
                if confirmed and matching:covered.update(state.get('channels',[]))
                captures=[];performance={}
                if bridge:
                    with bridge.model.lock:
                        keys=('connected','verified','port','firmware','firmware_version','build_profile','work_mode','work_role',
                              'telemetry_enabled','telemetry_interval','idle_refresh_interval','work_refresh_interval','host_connection')
                        performance=dict(state={k:copy.deepcopy(bridge.model.state.get(k)) for k in keys},
                            metrics=copy.deepcopy(getattr(bridge.model,'metrics',None)),
                            metric_history=list(getattr(bridge.model,'metric_history',[])))
                        performance['state']['telemetry_enabled']=self.primary.model.state.get('telemetry_enabled',True)
                    for sink in list(bridge.capture_history):
                        item=sink.snapshot();item['id']=sink.id;item['download_url']='/api/array/capture/'+identity+'/'+sink.id;captures.append(item)
                devices.append(dict(device_id=identity,port=n['port'],present=n['present'],selected=identity in self.selected,
                    connection_wanted=bool(n.get('connection_wanted')),manual_disconnected=bool(n.get('manual_disconnected')),
                    cooperation_eligible=self._eligible(n),console_seq=getattr(bridge.model,'seq',0) if bridge else 0,
                    console_cleared=getattr(bridge.model,'log_cleared',0) if bridge else 0,
                    phase=n['phase'],ready=n['ready'],actual=copy.deepcopy(state),sampled_at=n['sampled_at'],error=copy.deepcopy(n['error'] or n.get('capture_error')),
                    target_channels=list(n['target'][1]) if n['target'] else [],confirmed=confirmed and matching,
                    preferred_channels=list(self.manual_assignments.get(identity,[])),performance=performance,
                    indicator_members=copy.deepcopy(n.get('indicator_members')),
                    indicator_supported=bool(bridge and 'passive-indicator-v1' in bridge.model.state.get('capabilities',[])),
                    elapsed_ms=int((time.monotonic()-n['submitted'])*1000) if n['future'] and n['operation']!='status' else 0,
                    pending=n['operation'] if n['operation']!='status' else None,retry_in=max(0,int(n['retry_at']-time.monotonic())) if n['error'] else 0,
                    version=bridge.model.state.get('firmware_version') or bridge.model.state.get('firmware') if bridge else None,
                    profile=bridge.model.state.get('build_profile') if bridge else None,
                    progress=bridge.model.state.get('link_status') if bridge and n['operation']=='connect' else None,
                    captures=captures,observations=dict(aps=len(bridge.model.aps),stations=len(bridge.model.stations)) if bridge else dict(aps=0,stations=0)))
            pending=any(d['pending'] not in (None,'console') for d in devices)
            missing=sorted(set(self.channels)-covered) if self.wanted else []
            phase='reconfiguring' if pending else 'degraded' if self.wanted and missing else 'running' if self.wanted else 'idle'
            return dict(enabled=self.enabled,wanted=self.wanted,phase=phase,mode=self.mode,channels=list(self.channels),dwell_ms=self.dwell,console_seq=self.console_seq,
                distribution=self.distribution,manual_assignments=copy.deepcopy(self.manual_assignments),
                generation=self.generation,active_devices=active,topology='single' if active==1 else 'dual' if active==2 else 'array' if active>2 else 'idle',
                missing_channels=missing,devices=devices,events=list(self.events),
                assumptions=['单块 C5 同时只接收一个信道；混合频段分配需要分时切换。','覆盖表示任务分配，不代表收到了所有无线帧。','跨板时间戳独立；每块板的 PCAP 分开保存。'])

    def publish(self):
        snapshot=self.snapshot()
        if snapshot!=self.last_publish:
            self.last_publish=copy.deepcopy(snapshot);self.primary.update(array=snapshot)

    def _eligible(self,n):
        # Managed member consoles accept only read-only commands. A slow reply must
        # not remove that board from the channel plan while reception continues.
        console_busy=n['future'] and n['operation']=='console' and not (self.enabled and n['id'] in self.selected)
        return bool(n['present'] and n['ready'] and not n.get('manual_disconnected') and
            n['bridge'].model.state.get('connected') and 'passive-array-v1' in n['bridge'].model.state.get('capabilities',[]) and
            (n['actual'] or {}).get('native_mode') is not None and
            (not n['actual']['native_mode'] or n['applied']) and not console_busy and not (n['future'] and n['operation']=='disconnect'))

    def _loop(self):
        while self.running:
            try:
                with self.lock:self._step();self.publish()
            except Exception as error:
                with self.lock:self.event('协调器错误：'+str(error),'error');self.publish()
            self.changed.wait(.2);self.changed.clear()

    def capture(self,identity,capture_id):
        with self.lock:
            node=self.nodes.get(identity);bridge=node and node['bridge']
            sink=next((s for s in bridge.capture_history if s.id==capture_id),None) if bridge else None
            if not sink or sink.running or sink.thread.is_alive():raise ValueError('该板捕获不存在或尚未完成')
            return sink.path

    def close(self):
        self.command('disable')
        if self.nodes:self.connection_command('disconnect')
        end=time.monotonic()+20
        while time.monotonic()<end:
            with self.lock:
                busy=any(n['future'] or (n['bridge'] and n['bridge'].model.state.get('connected')) for n in self.nodes.values())
            if not busy:break
            self.changed.set();time.sleep(.1)
        self.running=False;self.changed.set();self.thread.join(3);self.pool.shutdown(wait=True,cancel_futures=True)
        for n in self.nodes.values():
            b=n['bridge']
            if b and b is not self.primary:
                b.transfers.close();b.running=False;b.host_wake();b.thread.join(3);b.close()
