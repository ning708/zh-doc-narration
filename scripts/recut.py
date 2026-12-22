"""Build a new local edit from a prepared continuous source and a list of time ranges."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
import soundfile as sf

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('source', type=Path, help='prepare.py 工作目录')
p.add_argument('ranges', type=Path, help='JSON，video 和可选 audio 均为局部秒区间数组')
p.add_argument('output', type=Path, help='新的工作目录')
args = p.parse_args()
meta = json.loads((args.source/'source.json').read_text(encoding='utf-8'))
if 'edit' in meta:
    p.error('请基于原始连续工程剪辑，避免嵌套时间偏移')
src = Path(meta['source']).stat()
if (src.st_size,src.st_mtime_ns) != (meta['size'],meta['mtime']):
    p.error('源片发生变化，请重新核对')
spec = json.loads(args.ranges.read_text(encoding='utf-8'))
rate = 44100
def ranges(data):
    pos = 0
    parts = []
    for a,b in data:
        if not 0 <= a < b <= meta['seconds'] or not math.isfinite(b):
            p.error(f'剪辑点超出准备范围 {a}–{b}')
        end = round(pos+b-a,9)
        if round(end*rate) <= round(pos*rate):
            p.error('区间不足一个采样点')
        parts.append([a,b,pos])
        pos = end
    if pos < 2:
        p.error('成片过短')
    return parts,pos

video,seconds = ranges(spec['video'])
audio,length = ranges(spec.get('audio',spec['video']))
if round(seconds*rate) != round(length*rate):
    p.error('画面和声音的总时长不一致')
result = dict(meta, seconds=seconds, edit=[[a+meta['start'],b+meta['start'],t] for a,b,t in video])
fade = float(spec.get('fade',0.04))
if not 0 <= fade <= 1:
    p.error('声音交叉淡化应在 0 到 1 秒之间')
args.output.mkdir(parents=True,exist_ok=False)
for name in ('音乐环境.wav','原声人声.wav'):
    with sf.SoundFile(args.source/name) as f:
        if (f.channels,f.samplerate)!=(2,rate):
            p.error('需要立体声 44.1 kHz 分轨')
        out = np.zeros((round(seconds*rate),2),dtype=np.float32)
        previous = 0
        for i,(a,b,t) in enumerate(audio):
            x = round(a*rate)
            y = round(t*rate)
            end = round((audio[i+1][2] if i+1<len(audio) else seconds)*rate)
            # Crossfade into the incoming clip's preroll. Never shorten the timeline.
            contiguous = i>0 and abs(a-audio[i-1][1])<1e-9
            n = 0 if contiguous else min(round(fade*rate),x,y-previous,end-y)
            f.seek(x-n)
            buf = f.read(end-y+n,dtype='float32')
            if len(buf)!=end-y+n:
                if len(buf)==end-y+n-1 and len(buf)>0:buf=np.vstack([buf,buf[-1:]])
                else:raise ValueError(f'{name} 分轨长度不足')
            if n:
                angle = np.linspace(0,np.pi/2,n)[:,None]
                out[y-n:y] *= np.cos(angle)
                buf[:n] *= np.sin(angle)
            elif y and fade and not contiguous:
                ramp=min(round(.005*rate),end-y,y-previous)
                if ramp:
                    out[y-ramp:y] *= np.linspace(1,0,ramp)[:,None]
                    buf[:ramp] *= np.linspace(0,1,ramp)[:,None]
            out[y-n:end] += buf
            previous = y
        sf.write(args.output/name,out,rate,subtype='PCM_24')
for name,obj in [('source.json',result),('cuts.json',spec)]:
    (args.output/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
print(f'{len(video)} 段，成片 {seconds:.3f} 秒。请按成片时间编写译稿。')
