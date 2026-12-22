"""Plan, reuse, or generate one narrator's takes. No network without --send."""
import argparse,json,re,os,base64,uuid,wave,hashlib
from pathlib import Path
import edge_draft

def lines(work):
    last=0
    limit=json.loads((work/'source.json').read_text(encoding='utf-8'))['seconds']
    for i,raw in enumerate((work/'译稿.txt').read_text(encoding='utf-8').splitlines(),1):
        if not raw.strip():continue
        a,b,who,t=raw.split(maxsplit=3)
        a,b=float(a),float(b)
        if not last<=a<b<=limit or who!='主' or not all(s.strip() for s in t.split('|')):
            raise ValueError(f'检查第 {i} 行的时间、角色或空字幕')
        last=b
        yield a,b,t,raw

def settings(a,b,t,work):
    rate=len(re.sub(r'\W','',t))/(b-a)
    speed=.96+(.06 if rate>4.6 else -.05 if rate<3.45 else 0)+(.035 if rate>=4.1 else 0)
    config=work/'voice.json'
    cfg=json.loads(config.read_text(encoding='utf-8')) if config.exists() else {}
    voice=cfg.get('voice','multi_male_yuanboxiaoshu_v3_uranus_bigtts')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',voice):raise ValueError('无效的音色 ID')
    opt=dict(speed=cfg.get('speed',round(speed,2)),pitch=cfg.get('pitch',0),fidelity_boost=cfg.get('fidelity_boost',True))
    if 'instructions' in cfg:
        opt['instructions']=cfg['instructions']
    opt.update(cfg.get('overrides',{}).get(f'{a:.2f}',{}))
    if set(opt)-{'speed','pitch','fidelity_boost','instructions'}:
        raise ValueError('检查 voice.json 中的参数')
    if not (type(opt['speed']) in (int,float) and .5<=opt['speed']<=2 and
            type(opt['pitch']) is int and -12<=opt['pitch']<=12 and
            type(opt['fidelity_boost']) is bool):
        raise ValueError('检查 speed、pitch、fidelity_boost')
    if 'instructions' in opt:
        cues=opt['instructions']
        if not isinstance(cues,list) or any(not isinstance(c,str) or not c.strip() for c in cues):
            raise ValueError('instructions 应是非空字符串的数组')
        if not cues:opt.pop('instructions')
    req=dict(model_id='doubao-seed-tts-3.0',text=t.replace('|',''),output_format=dict(format='pcm',sample_rate=24000),enable_subtitle=True,voice_settings=opt)
    return voice,req

def identity(voice,req):
    return hashlib.sha256(json.dumps([voice,req],sort_keys=True).encode()).hexdigest()[:24]
def stage_dir(folder,stage):
    return folder/'粗版' if stage=='draft' else folder

def plan(folder,stage='draft'):
    available={}
    for p in sorted((stage_dir(folder,stage)/'干音').glob('*.json')):
        d=json.loads(p.read_text(encoding='utf-8'))
        code=identity(d['voice'],d['request'])
        if len(p.stem)==24 and re.fullmatch('[0-9a-f]+',p.stem) and p.stem!=code:
            raise ValueError(f'缓存文件名和请求内容不符 {p}')
        if not p.with_suffix('.wav').is_file():raise ValueError(f'缺少录音 {p}，先核对回执')
        available[code]=p
    for a,b,t,line in lines(folder):
        voice,req=(edge_draft.settings if stage=='draft' else settings)(a,b,t,folder)
        code=identity(voice,req)
        yield a,b,t,line,voice,req,code,available.get(code)
def synth(output,line,voice,body,code,key):
    import requests
    url='https://voice.cn-beijing.volces.com/api/v3/text-to-speech/'+voice+'/streaming'
    request_id=str(uuid.uuid4())
    if any((output/(code+suffix)).exists() for suffix in ('.wav','.json','.part','.pending')):
        raise RuntimeError(f'{code} 已有录音或未完成的请求，请先核对')
    pcm=bytearray()
    words=[]
    pending=output/(code+'.pending')
    with pending.open('x') as f:f.write(request_id)
    # Keep uncertain requests pending. Reconciliation prevents duplicate charges.
    try:
        r=requests.post(url,headers={'X-Api-Key':key,'X-Request-Id':request_id},json=body,timeout=(12,90),allow_redirects=False)
    except requests.RequestException as err:
        raise RuntimeError(f'{type(err).__name__} 核对 {request_id}') from None
    if r.status_code!=200:raise RuntimeError(f'HTTP {r.status_code} 核对 {request_id}')
    usage=None
    for raw in r.content.splitlines():
        if not raw.strip():continue
        e=json.loads(raw)
        kind=e.get('event')
        if kind=='audio':pcm.extend(base64.b64decode(e['audio'],validate=True))
        elif kind=='alignment':words.extend(e['words'])
        elif kind=='final' and e.get('reason')=='TTS_STREAM_FINAL_REASON_CLOSED':usage=e.get('usage')
        elif kind!='ready':raise RuntimeError('请核对本次合成 '+request_id)
    if not pcm or len(pcm)%2 or not usage or not usage.get('characters'):
        raise RuntimeError('合成缺失音频或用量 '+request_id)
    dst=output/(code+'.wav')
    with wave.open(str(dst.with_suffix('.part')),'wb') as w:
        w.setparams((1,2,24000,0,'NONE','not compressed'))
        w.writeframes(pcm)
    dst.with_suffix('.part').replace(dst)
    dst.with_suffix('.json.tmp').write_text(json.dumps(dict(request_id=request_id,line=line,voice=voice,request=body,usage=usage,words=words),ensure_ascii=False),encoding='utf-8')
    dst.with_suffix('.json.tmp').replace(dst.with_suffix('.json'))
    pending.unlink()
    return int(usage['characters'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('work',type=Path)
    p.add_argument('--send',action='store_true')
    p.add_argument('--env',type=Path)
    p.add_argument('--from-sec',type=float,default=0.)
    p.add_argument('--until',type=float,default=float('inf'))
    p.add_argument('--max-chars',type=int)
    p.add_argument('--stage',choices=['draft','final'],default='draft')
    p.add_argument('--approved',action='store_true',help='仅在用户已授权豆包精修时使用')
    p.add_argument('--edge-python',help='Python interpreter with edge-tts')
    args=p.parse_args()
    if args.stage=='draft' and (args.env or args.approved or args.max_chars is not None):
        p.error('当前为 Edge 粗版。豆包参数仅用于 --stage final')
    if args.stage=='final' and args.send and not args.approved:
        p.error('请先确认稿件与付费精修授权，未发起请求')
    out=stage_dir(args.work,args.stage)/'干音'
    rows=[q for q in plan(args.work,args.stage) if args.from_sec<=q[0]<args.until]
    if not rows:p.error('指定区间内没有旁白，请检查稿件和起止秒')
    if args.send:
        meta=json.loads((args.work/'source.json').read_text(encoding='utf-8'))
        if 'source' in meta:
            st=Path(meta['source']).stat()
            if (st.st_size,st.st_mtime_ns)!=(meta['size'],meta['mtime']):p.error('素材发生变化，未发送')
    todo={}
    for a,b,t,line,voice,body,code,cached in rows:
        if args.stage=='final' and (out/(code+'.pending')).exists():p.error(f'{code} 请求待确认')
        if cached:
            with wave.open(str(cached.with_suffix('.wav')),'rb') as w:
                if (w.getframerate(),w.getnchannels(),w.getsampwidth())!=(24000,1,2) or w.getnframes()<2880:
                    p.error(f'录音格式或长度异常 {cached}')
            continue
        if args.stage=='final' and any((out/(code+s)).exists() for s in ('.wav','.part','.json.tmp')):
            p.error(f'{code} 存在不完整的付费缓存，先核对回执')
        if (out/(code+'.pending')).exists():p.error(f'{code} 请求待确认，勿重复提交')
        count=len(body['text'])+len(re.findall(r'[\u3400-\u9fff]',body['text']))
        todo[code]=(line,voice,body,count)
    if args.stage=='draft':
        print(f'Edge 云扬粗版（音色可配置） {len(rows)} 段，新增 {len(todo)} 次，豆包调用 0')
        if args.send and todo:
            out.mkdir(parents=True,exist_ok=True)
            for code,(line,voice,body,_) in todo.items():
                edge_draft.synth(out,line,voice,body,code,args.edge_python)
        return
    total=sum(q[3] for q in todo.values())
    print(f'{len(rows)} 段，新增请求 {len(todo)} 次，预计 {total} 计费字符')
    if not args.send or not todo:return
    if args.max_chars is not None and total>args.max_chars:p.error('超过本轮字符上限')
    name='VOLCENGINE_TTS_API_KEY'
    key=os.getenv(name,'')
    if args.env:
        key=next((s.split('=',1)[1].strip().strip(chr(34)+chr(39)) for s in args.env.read_text(encoding='utf-8').splitlines() if s.startswith(name+'=')),'')
    if not key:p.error('未配置 VOLCENGINE_TTS_API_KEY')
    out.mkdir(exist_ok=True)
    tally=0
    for code,(line,voice,body,count) in todo.items():
        if args.max_chars is not None and tally+count>args.max_chars:p.error('停止于本轮用量上限')
        tally+=synth(out,line,voice,body,code,key)
        print('本轮已返回',tally,flush=True)
if __name__=='__main__':main()
