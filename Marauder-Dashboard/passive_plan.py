"""Receive-only array contract and deterministic band allocation. JASON Studio."""
import struct
from host_connection import Reader

MODES={'sniffraw':1,'sniffbeacon':2,'sniffprobe':3,'sniffdeauth':4,'sniffpmkid':5,'sniffsae':6,'sniffpwn':7,'sniffpinescan':8,'sniffmultissid':9,'scanall':10,'scancombined':11,'scanap':12}
CHANNELS=tuple(range(1,15))+tuple(range(36,65,4))+tuple(range(100,145,4))+tuple(range(149,178,4))
DEFAULT_CHANNELS=[1,6,11,36,40,44,48,149,153,157,161]

def validate(mode,channels,dwell_ms):
    if mode not in MODES:raise ValueError('协同模式只支持与单板相同的被动扫描和监听命令')
    if not isinstance(channels,list) or not 1<=len(channels)<=64:raise ValueError('请选择 1–64 个接收信道')
    if any(type(c) is not int or c not in CHANNELS for c in channels):raise ValueError('信道格式无效；具体可用范围还需固件按地区配置确认')
    if len(set(channels))!=len(channels):raise ValueError('信道不能重复')
    if type(dwell_ms) is not int or not 50<=dwell_ms<=5000:raise ValueError('每信道驻留时间须为 50–5000 ms')
    return sorted(channels)

def encode_plan(generation,mode,channels,dwell_ms):
    channels=validate(mode,channels,dwell_ms)
    if type(generation) is not int or not 1<=generation<=0xffffffff:raise ValueError('无效计划代次')
    return struct.pack('<IBHB',generation,MODES[mode],dwell_ms,len(channels))+bytes(channels)

def decode_status(payload):
    r=Reader(payload)
    version,generation,active,mode,channel,role,dwell,native,switches,bands,maximum,error,count=r.unpack('BIBBBBHHIIIiB')
    if version!=1 or active not in (0,1) or role not in (0,1,2,3) or count>64:raise ValueError('无效工作状态响应')
    channels=list(r.take(count));work_mode=r.string(32);r.end()
    return dict(generation=generation,active=bool(active),mode=next((k for k,v in MODES.items() if v==mode),'idle'),
                work_mode=work_mode,native_mode=native,channel=channel,role={0:'standalone',1:'mixed',2:'2.4GHz',3:'5GHz'}[role],
                dwell_ms=dwell,channels=channels,channel_switches=switches,band_switches=bands,max_switch_us=maximum,driver_error=error)

def allocate(channels,device_ids,previous=None):
    """Keep bands separate when possible; preserve ownership before ID tie breaks."""
    ids=sorted(device_ids);previous=previous or {}
    if not ids:return {}
    if len(ids)==1:return {ids[0]:sorted(channels)}
    bands=[c for c in (sorted(x for x in channels if x<=14),sorted(x for x in channels if x>14)) if c]
    counts=[1]*len(bands)
    for _ in range(min(len(ids),len(channels))-len(bands)):
        choices=[i for i,b in enumerate(bands) if counts[i]<len(b)]
        i=max(choices,key=lambda i:(len(bands[i])/counts[i],bands[i][0]>14))
        counts[i]+=1
    groups=[]
    for band,count in zip(bands,counts):
        for i in range(count):groups.append(band[i*len(band)//count:(i+1)*len(band)//count])
    result={}
    for group in groups:
        eligible=[i for i in ids if i not in result]
        identity=min(eligible,key=lambda i:(-len(set(previous.get(i,[]))&set(group)),i))
        result[identity]=group
    return result

def allocate_manual(preferred,device_ids,previous=None):
    """Preserve explicit ownership; temporarily distribute absent members' channels."""
    ready=set(device_ids)
    result={i:list(channels) for i,channels in preferred.items() if i in ready}
    missing=sorted(c for i,channels in preferred.items() if i not in ready for c in channels)
    for identity,channels in allocate(missing,list(ready),previous).items() if missing else []:
        result.setdefault(identity,[]).extend(channels)
    return {i:sorted(channels) for i,channels in result.items()}
