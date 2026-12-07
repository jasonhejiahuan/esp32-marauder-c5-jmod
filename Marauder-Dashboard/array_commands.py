"""One host-side command grammar shared by the console and terminal. JASON Studio."""
import argparse
import shlex
from passive_plan import MODES

HELP = '''本机协同命令（由 Mac 调度，各板本地执行接收计划）：
  array status | stop | disable | retry | help
  scanap|scanall|scancombined|sniffbeacon|sniffprobe|sniffdeauth|sniffraw
    --array auto [--members ID,ID] [--channels 1,6,11,36,149]
    --array manual --assign ID=1,6,11 --assign ID=36,149
    [--dwell-ms 250] [--duration 30] [--host-only]
协同已启用时，直接输入扫描命令沿用当前分工；stopscan 停止全部成员。
手动分工在成员离线时临时转交信道，重连后恢复；扫描仅接收。
独立 USB 串口 CLI 只控制当前板，多板命令需在本机控制台或 marauder_cli.py 使用。'''

class Parser(argparse.ArgumentParser):
    def error(self,message):raise ValueError(message+'；输入 array help 查看用法')

def channel_list(text):
    try:
        parts=text.split(',')
        if any(not p.strip().isascii() or not p.strip().isdigit() for p in parts):raise ValueError()
        return [int(p) for p in parts]
    except (ValueError,AttributeError):raise ValueError('信道须为逗号分隔的整数') from None

def parse(command,duration=0):
    if not isinstance(command,str) or len(command)>2048:raise ValueError('命令过长或格式无效')
    args=shlex.split(command)
    if not args:raise ValueError('请输入命令')
    name=args.pop(0)
    if name=='array':
        if len(args)!=1 or args[0] not in {'status','stop','disable','retry','help'}:raise ValueError(HELP)
        return args[0],{}
    if name=='stopscan' and not args:return 'stop',{}
    if name not in MODES:raise ValueError('该命令没有被动协同实现；输入 array help 查看支持的命令')
    parser=Parser(add_help=False,allow_abbrev=False)
    parser.add_argument('--array',choices=['auto','manual'],dest='distribution')
    parser.add_argument('--members');parser.add_argument('--channels',type=channel_list)
    parser.add_argument('--assign',action='append',default=[])
    parser.add_argument('--dwell-ms',type=int);parser.add_argument('--duration',type=float,default=duration)
    parser.add_argument('--host-only',action='store_true')
    options=vars(parser.parse_args(args));assignments={}
    for item in options.pop('assign'):
        identity,separator,channels=item.partition('=');identity=identity.lower()
        if not separator or not identity or identity in assignments:raise ValueError('--assign 须为唯一的设备 ID=信道列表')
        assignments[identity]=channel_list(channels)
    if assignments:
        if options['distribution'] not in {None,'manual'}:raise ValueError('--assign 需要 --array manual')
        options['distribution']='manual';options['manual_assignments']=assignments
        if options['members'] is None:options['members']=','.join(assignments)
        if options['channels'] is None:options['channels']=sorted(c for v in assignments.values() for c in v)
    if options['members'] is not None:options['members']=[i.strip().lower() for i in options['members'].split(',')]
    options.pop('host_only')
    return 'start',dict(mode=name,**{k:v for k,v in options.items() if v is not None})

def explicit(command):
    """A local coordination command is recognized even before a board is connected."""
    args=shlex.split(command) if isinstance(command,str) else []
    return bool(args and (args[0]=='array' or '--array' in args or any(a.startswith('--array=') for a in args)))
