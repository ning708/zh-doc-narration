"""Audit Doubao 3.0 receipts in one or more narration production directories."""
import hashlib, argparse, csv, json, wave
from pathlib import Path
from collections import Counter
from decimal import Decimal as D
def read(p):
    return json.loads(p.read_text(encoding="utf-8"))
def audit(folder,receipts_only=False):
    # A chosen take is identified by its recorded audio file, or the legacy mix log.
    log=[] if receipts_only else read(folder/'配音记录.json')
    takes=folder/'干音'
    if not receipts_only and not log:raise ValueError('没有配音记录，试音或渲染前可用 --receipts-only')
    if list(takes.glob('*.pending')):raise ValueError(f'{folder} 有待核实的付费请求，不能报完整总额')
    rows=[]
    hits=Counter()
    for p in sorted(takes.glob('*.json')):
        x=read(p)
        if x['request']['model_id']!='doubao-seed-tts-3.0':
            raise ValueError(f'不同计费模型，需单独核价 {p}')
        a,b,role,text=x['line'].split(maxsplit=3)
        if x['request']['text']!=text.replace('|',''):
            raise ValueError(p)
        chars=int(x['usage']['characters'])
        if chars<=0: raise ValueError(p)
        with wave.open(str(p.with_suffix('.wav')),'rb') as w:
            seconds=round(w.getnframes()/w.getframerate(),4)
        matches=[]
        for i,q in enumerate(log):
            if isinstance(q,dict):
                match=q['file']==p.stem
            else:
                match=(float(b)==q[1] and [role,text,x['voice'],x['request']['voice_settings']['speed']]==q[2:6])
            if match:
                matches.append(i)
                hits[i]+=1
        status='未对照成片' if receipts_only else '成片' if matches else '未采用'
        # Old receipts lack a service request ID. Only identical receipt + PCM count as copies.
        signature=hashlib.sha256(json.dumps([x['request'],x['voice'],x['usage']],sort_keys=True).encode()+p.with_suffix('.wav').read_bytes()).hexdigest()
        uid=x.get('request_id') or 'legacy-'+hashlib.sha256(p.read_bytes()+signature.encode()).hexdigest()
        rows.append((p.name,status,a,role,x['voice'],chars,seconds,uid,signature))
    if not receipts_only and (set(hits)!=set(range(len(log))) or (isinstance(log[0],list) and any(h!=1 for h in hits.values()))):
        raise ValueError('成片记录缺失或不唯一，先核对配音记录和原始回执')
    if not rows:raise ValueError(f'{folder} 没有可统计的豆包回执')
    return rows
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('jobs',nargs='+',help='名称=制作目录')
    ap.add_argument('--price',type=D,required=True,help='元/万计费字符')
    ap.add_argument('--csv',type=Path,required=True)
    ap.add_argument('--receipts-only',action='store_true',help='试音或渲染前统计已返回的回执，不判断是否采用')
    args=ap.parse_args()
    price=args.price/D(10000)
    if not price.is_finite() or price<0:ap.error('价格为负')
    data=[];seen={}
    for job in args.jobs:
        label,directory=job.split('=',1)
        r=audit(Path(directory),args.receipts_only)
        for flag in (('全部',) if args.receipts_only else ('成片','未采用','全部')):
            sel=[t for t in r if t[1]==flag or flag=='全部']
            k=sum(t[5] for t in sel)
            print(label,flag,len(sel),k,format(price*k,'.5f'))
        for t in r:
            uid,sig=t[-2:]
            if uid in seen and seen[uid]!=sig:raise ValueError('相同请求编号对应不同录音或用量 '+uid)
            dup=uid in seen
            seen[uid]=sig
            data.append([label,*t[:7],uid,'重复引用' if dup else '计入',0 if dup else t[5],format(0*price if dup else price*t[5],'.5f')])
    print('去重总计',len(seen),sum(t[-2] for t in data),sum(D(t[-1]) for t in data))
    with args.csv.open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f)
        wr.writerow(['版本','回执文件','采用情况','原始起点秒','角色','音色ID','计费字符','干音秒数','请求标识','汇总口径','去重计费字符','去重人民币估算'])
        wr.writerows([[("'"+x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x) for x in row] for row in data])
if __name__=='__main__':main()
