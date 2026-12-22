"""Free online Edge preview. Worker may run in a separate Python environment."""
import asyncio
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

def settings(a,b,t,work):
    cfg=work/'edge.json'
    cfg=json.loads(cfg.read_text(encoding='utf-8')) if cfg.exists() else {}
    voice=cfg.get('voice','zh-CN-YunyangNeural')
    opt={'rate':cfg.get('rate','+0%'),'pitch':cfg.get('pitch','+0Hz')}
    opt.update(cfg.get('overrides',{}).get(f'{a:.2f}',{}))
    if set(opt)!={'rate','pitch'} or not re.fullmatch(r'[+-]\d+%',opt['rate']) or not re.fullmatch(r'[+-]\d+Hz',opt['pitch']):
        raise ValueError('检查 edge.json 参数')
    return voice,dict(model_id='edge-tts',text=t.replace('|',''),voice_settings=opt)

def interpreter(explicit):
    if explicit:return explicit
    if os.getenv('EDGE_TTS_PYTHON'):return os.environ['EDGE_TTS_PYTHON']
    if importlib.util.find_spec('edge_tts') is not None:return sys.executable
    exe=shutil.which('edge-tts')
    if exe and Path(exe).with_name('python').exists():return str(Path(exe).with_name('python'))
    return sys.executable

async def worker():
    import edge_tts
    job=json.load(sys.stdin)
    service=edge_tts.Communicate(job['text'],job['voice'],boundary='WordBoundary',**job['options'])
    bounds=[]
    with open(sys.argv[1],'wb') as f:
        async for e in service.stream():
            if e['type']=='audio':f.write(e['data'])
            if e['type']=='WordBoundary':
                bounds.append([html.unescape(e['text']),e['offset']/1e7,(e['offset']+e['duration'])/1e7])
    print(json.dumps(bounds))

def cues(text,bounds,duration):
    # Distribute each returned token over its source characters, keeping pause gaps.
    src=[i for i,c in enumerate(text) if c.isalnum()]
    ticks=[]
    for token,start,end in bounds:
        chars=[c for c in token if c.isalnum()]
        for j,c in enumerate(chars):
            ticks.append((c,start+(end-start)*j/len(chars),start+(end-start)*(j+1)/len(chars)))
    exact=(src and ''.join(text[i] for i in src).lower()==''.join(t[0] for t in ticks).lower()
           and all(0<=a<=b<=duration+.1 for _,a,b in ticks)
           and all(x[1]<=y[1] for x,y in zip(ticks,ticks[1:])))
    if not exact:
        # Numbers, abbreviations and missing/partial timing data are approximate.
        if not src:raise ValueError('无可读文字')
        left=min(.08,duration*.1)
        step=(duration-2*left)/len(src)
        ticks=[('',left+j*step,left+(j+1)*step) for j in range(len(src))]
    by_index=dict(zip(src,ticks))
    words=[]
    prev=0.
    for i,c in enumerate(text):
        _,a,b=by_index.get(i,('',prev,prev))
        prev=min(b,duration)
        words.append(dict(word=c,startTime=min(a,duration),endTime=prev))
    return words,'word' if exact else 'estimated'

def synth(output,line,voice,body,code,python):
    payload={'voice':voice,'text':body['text'],'options':body['voice_settings']}
    with tempfile.TemporaryDirectory(dir=output) as td:
        path=Path(td)/'voice.mp3'
        env={k:v for k,v in os.environ.items() if k not in ('VOLCENGINE_TTS_API_KEY','MINIMAX_API_KEY')}
        res=subprocess.run([interpreter(python),'-I','-B',str(Path(__file__).resolve()),str(path)],
                           input=json.dumps(payload),text=True,env=env,capture_output=True,timeout=95)
        if res.returncode:
            raise RuntimeError('Edge 试配停止，未转付费。'+res.stderr.strip().splitlines()[-1][:180] if res.stderr.strip() else 'Edge 试配失败')
        bounds=json.loads(res.stdout)
        dst=output/(code+'.wav')
        tmp=path.with_suffix('.wav')
        subprocess.run(['ffmpeg','-v','error','-nostdin','-i',str(path),'-ac','1','-ar','24000','-c:a','pcm_s16le',str(tmp)],check=True)
        with wave.open(str(tmp),'rb') as w:duration=w.getnframes()/w.getframerate()
        if duration<.12:raise ValueError('Edge 音频过短')
        words,kind=cues(body['text'],bounds,duration)
        receipt=dict(line=line,voice=voice,request=body,words=words,timing=kind,seconds=duration)
        record=path.with_suffix('.json')
        record.write_text(json.dumps(receipt,ensure_ascii=False),encoding='utf-8')
        tmp.replace(dst)
        record.replace(dst.with_suffix('.json'))
        print('Edge',line.split()[0],round(duration,2),kind,flush=True)

if __name__=='__main__':
    asyncio.run(worker())
