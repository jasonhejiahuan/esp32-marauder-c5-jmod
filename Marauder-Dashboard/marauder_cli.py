#!/usr/bin/env python3
"""Control the existing local USB coordinator without opening another serial reader."""
import argparse
import json
import shlex
import sys
import time
import urllib.error
import urllib.request
from array_commands import HELP,parse
from passive_plan import MODES

def main(argv=None):
    parser=argparse.ArgumentParser(description='Marauder 被动多设备命令行；请先启动本机 Dashboard 服务',epilog=HELP,
                                   formatter_class=argparse.RawDescriptionHelpFormatter,allow_abbrev=False)
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--json',action='store_true',help='输出完整状态 JSON')
    parser.add_argument('--no-wait',action='store_true',help='提交后立即返回，不等待设备确认')
    parser.add_argument('--device',help='发送到指定设备 ID 的独立控制台')
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args(argv)
    if not 1<=args.port<=65535:parser.error('端口须为 1–65535')
    command=args.command or ['array','status']
    base='http://127.0.0.1:'+str(args.port)
    # Ignore system proxies for this loopback-only control channel.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(path,body=None,token=None):
        headers={'Origin':base}
        if body is not None:headers.update({'Content-Type':'application/json','X-Desk-Token':token})
        req=urllib.request.Request(base+path,None if body is None else json.dumps(body).encode(),headers)
        try:
            with opener.open(req,timeout=20) as response:return json.load(response)
        except urllib.error.HTTPError as error:
            try:message=json.load(error).get('error',str(error))
            except (ValueError,AttributeError):message=str(error)
            raise RuntimeError(message) from None
    try:
        if args.device:
            token=request('/api/session')['token']
            result=request('/api/console',{'device_id':args.device.lower(),'command':shlex.join(command)},token)
            if args.json:print(json.dumps(result,ensure_ascii=False,indent=2))
            else:
                print(args.device+' · '+result.get('work_state',{}).get('work_mode','unknown'))
                for line in result.get('console',[]):print(line['text'])
            return 0
        if command[0] in MODES and not any(x=='--array' or x.startswith('--array=') for x in command):
            # Bare terminal scans use the existing choice, or auto when no array is enabled.
            if not request('/api/array')['enabled']:command+=['--array','auto']
        operation,_=parse(shlex.join(command))
        if operation=='help':print(HELP);return 0
        token=request('/api/session')['token']
        result=request('/api/console',{'command':shlex.join(command)},token)
        state=result.get('array',result)
        if not args.no_wait and operation not in {'status','help'}:
            deadline=time.monotonic()+25
            while True:
                state=request('/api/array')
                selected=[d for d in state['devices'] if d['selected']]
                done=(state['wanted'] and state['phase']=='running') if operation=='start' else (
                    not state['wanted'] and not any(d.get('actual',{}).get('active') for d in selected if d.get('actual')) and state['phase']=='idle') if operation in {'stop','disable'} else state['phase']!='reconfiguring'
                if done:
                    uncertain=[d['device_id'] for d in selected if d.get('error') or (operation=='stop' and state['enabled'] and not d['ready'])]
                    if operation in {'stop','disable'} and uncertain:
                        raise RuntimeError('停止请求已提交，但以下设备未确认停止：'+', '.join(uncertain)+'；请用 array status 查看错误与恢复进度')
                    break
                errors=[d['error']['message'] for d in selected if d.get('error')]
                if time.monotonic()>=deadline:raise RuntimeError('等待设备确认超时。任务意图保留；请用 array status 核对。'+'；'.join(errors))
                time.sleep(.5)
        if args.json:print(json.dumps(state,ensure_ascii=False,indent=2))
        elif 'devices' in state:
            print(f"{state['phase']} · {state['active_devices']} 板工作 · {state['mode']} · {state.get('distribution','auto')}")
            for d in state['devices']:
                actual=d.get('actual') or {};mode=actual.get('work_mode','未知') if d['ready'] else '未知'
                role=('协同成员 · 空闲' if state['enabled'] and d['selected'] and mode=='idle' else actual.get('role','未知')) if d['ready'] else '未知'
                channels=actual.get('channels',[]) if d['ready'] else []
                print(f"{d['device_id']}  {d['port']}  {d['phase']}  {mode}  {role}  CH {','.join(map(str,channels)) or '—'}")
                if d.get('error'):print('  '+d['error']['message'])
        else:print(json.dumps(result,ensure_ascii=False))
        return 0
    except (ValueError,RuntimeError,OSError) as error:
        print('错误：'+str(error),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
