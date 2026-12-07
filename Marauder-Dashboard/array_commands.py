"""One host-side command grammar shared by the console and terminal. JASON Studio."""
import argparse
import shlex
from passive_plan import MODES

# Same words as a single board, in the order operators already type them.
CONSOLE_ORDER=('scanap','scanall','scancombined','sniffbeacon','sniffprobe','sniffdeauth','sniffraw','sniffpmkid','sniffsae','sniffpwn','sniffpinescan','sniffmultissid')

HELP='''本机协同命令（由 Mac 调度，各板本地执行接收计划；写法与单板相同）：
  array status | stop | disable | retry | help
  '''+' | '.join(CONSOLE_ORDER)+'''
    [--array auto|manual] [--members ID,ID] [--channels 1,6,11,36,149]
    [--assign ID=1,6,11 --assign ID=36,149] [--dwell-ms 250] [--duration 30] [--host-only]
  sniffpmkid [-c <channel>]
没有 --assign 时自动分工。信道同时包含 2.4 GHz 和 5 GHz 时，两块板各守一个频段，不再来回跳频。
未写 --channels 时沿用当前信道表。sniffpmkid 的 -d / -l 会发送断开帧或只跟随已选 AP，协同不接受。
扫描仅接收。'''

class Parser(argparse.ArgumentParser):
    def error(self,message):raise ValueError(message+'；输入 array help 查看用法')

def channel_list(text):
    try:
        parts=text.split(',')
        if any(not p.strip().isascii() or not p.strip().isdigit() for p in parts):raise ValueError()
        return [int(p) for p in parts]
    except (ValueError,AttributeError):raise ValueError('信道须为逗号分隔的整数') from None

def _pmkid_channel(args):
    """Reuse the single-board -c flag. Active -d/-l stay on one board."""
    kept=[];channel=None;i=0
    while i<len(args):
        arg=args[i]
        if arg in {'-d','-l'}:raise ValueError('协同中的 sniffpmkid 只被动接收；-d 和 -l 请在单板控制台使用')
        if arg=='-c':
            if channel is not None:raise ValueError('重复参数：-c')
            if i+1>=len(args):raise ValueError('需要有效频道')
            channel=channel_list(args[i+1])
            if len(channel)!=1:raise ValueError('-c 只能指定一个信道')
            i+=2;continue
        kept.append(arg);i+=1
    return kept,channel

def parse(command,duration=0):
    if not isinstance(command,str) or len(command)>2048:raise ValueError('命令过长或格式无效')
    args=shlex.split(command)
    if not args:raise ValueError('请输入命令')
    name=args.pop(0)
    if name=='array':
        if len(args)!=1 or args[0] not in {'status','stop','disable','retry','help'}:raise ValueError(HELP)
        return args[0],{}
    if name=='stopscan' and not args:return 'stop',{}
    if name not in MODES:raise ValueError('该命令没有被动协同实现；输入 array help 查看用法')
    fixed=None
    if name=='sniffpmkid':args,fixed=_pmkid_channel(args)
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
    if fixed:
        if assignments or options['channels'] is not None:raise ValueError('sniffpmkid -c 不能和 --channels 或 --assign 一起使用')
        options['channels']=fixed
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
