"""Prepare three authored openings, preview with Edge only, then adopt one by choice."""
import runtime_tools
import re, argparse, json, shutil, subprocess, sys, time
from pathlib import Path
from voices import lines, plan

names={'A':'悬念','B':'画面','C':'人物'}
base=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('work',type=Path)
p.add_argument('--seconds',required=True,type=float)
p.add_argument('--edge-python')
p.add_argument('--ffmpeg')
p.add_argument('--font',default=runtime_tools.font())
action=p.add_mutually_exclusive_group()
action.add_argument('--send',action='store_true')
action.add_argument('--render',action='store_true')
action.add_argument('--audio-only',action='store_true',help='仅生成三版音频预检和字幕')
action.add_argument('--select',choices=names)
args=p.parse_args()
w=args.work.resolve()
root=w/'片头'
meta=json.loads((w/'source.json').read_text(encoding='utf-8'))
d=args.seconds
if not 2<=d<=meta['seconds']:p.error('开场时间超出片段范围')
meta['seconds']=d
if 'edit' in meta:
    meta['edit']=[[a,min(b,a+d-t),t] for a,b,t in meta['edit'] if t<d]
master=w/'译稿.txt'
body=[]
if master.exists():
    for a,b,txt,line in lines(w):
        if a<d<b:p.error(f'正文句子横跨切点 {a}–{b}，请移动切点或拆句')
        if a>=d:body.append(line)
drafts={}
for key in names:
    src=root/(key+'.txt')
    if not src.is_file():p.error(f'缺少 {src}')
    q=root/'工作'/key
    q.mkdir(parents=True,exist_ok=True)
    (q/'source.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
    shutil.copyfile(src,q/'译稿.txt')
    for fn in ['edge.json','display.json','lower.json','above.json','location.json','mix.json']:
        if (w/fn).is_file():shutil.copyfile(w/fn,q/fn)
        else:(q/fn).write_text('[]' if fn in ('lower.json','above.json','location.json') else '{}',encoding='utf-8')
    row=list(lines(q))
    if not row:p.error('开场不能为空')
    drafts[key]=(q,row)
if len({re.sub(r'[\W_]+','',''.join(i[2] for i in row)).casefold() for q,row in drafts.values()})!=3:
    p.error('三版需要不同的旁白')
def cache(src,dst):
    if not src.is_file():return
    dst.parent.mkdir(parents=True,exist_ok=True)
    for suffix in ('.wav','.json'):
        target=dst.with_suffix(suffix)
        if not target.exists():shutil.copyfile(src.with_suffix(suffix),target)
shared=w/'粗版'/'干音'
if args.select:
    q,row=drafts[args.select]
    replacement='\n'.join([x[3] for x in row]+body)+'\n'
    if master.exists() and master.read_text(encoding='utf-8')!=replacement:
        shutil.copyfile(master,root/f'定稿前-{time.time_ns()}.txt')
    temp=root/'选稿.tmp'
    temp.write_text(replacement,encoding='utf-8')
    temp.replace(master)
    for *_,code,hit in plan(q):
        if hit:
            cache(hit,shared/hit.name)
            correction=q/'粗版/校时'/hit.name
            if correction.exists():
                target=w/'粗版/校时'/hit.name
                target.parent.mkdir(parents=True,exist_ok=True)
                if not target.exists():shutil.copyfile(correction,target)
    (root/'选定.json').write_text(json.dumps(dict(choice=args.select,seconds=d,lines=[x[3] for x in row]),ensure_ascii=False,indent=2),encoding='utf-8')
    print('已选',args.select,'正文保留',len(body),'句。未调用付费服务。')
    raise SystemExit
release=root/('试听' if args.audio_only else '试看')
encoder=runtime_tools.render_ffmpeg(args.ffmpeg) if args.render else None
clips=[]
for key,(q,row) in drafts.items():
    local=q/'粗版'/'干音'
    for *_,code,hit in plan(q):
        if not hit:cache(shared/(code+'.json'),local/(code+'.json'))
    if not (args.render or args.audio_only):
        cmd=[sys.executable,'-B',str(base/'voices.py'),str(q),'--stage','draft']
        if args.edge_python:cmd+=['--edge-python',args.edge_python]
        if args.send:cmd+=['--send']
        print(key,names[key],flush=True)
        subprocess.run(cmd,check=True)
        continue
    import soundfile as sf
    for fn in ('原声人声.wav','音乐环境.wav'):
        with sf.SoundFile(w/fn) as r:
            n=round(d*r.samplerate)
            if len(r)<n-1:p.error('分轨长度不足')
            sf.write(q/fn,r.read(n,dtype='float32'),r.samplerate,subtype='PCM_24')
    cmd=[sys.executable,'-B',str(base/'render.py'),str(q),'--stage','draft','--font',args.font]
    if encoder:cmd+=['--ffmpeg',encoder]
    if args.audio_only:cmd+=['--audio-only']
    subprocess.run(cmd,check=True)
    release.mkdir(exist_ok=True)
    if args.audio_only:
        audio=q/'粗版/音频预检'
        for suffix,name in [('m4a','中文混音.m4a'),('srt','中文字幕.srt')]:
            shutil.copyfile(audio/name,release/f'{key}-{names[key]}.{suffix}')
    else:
        clip=f'{key}-{names[key]}.mp4'
        shutil.copyfile(q/'粗版/交付/中文粗版.mp4',release/clip)
        clips.append(clip)
if args.render:
    # Keep individual files clean. Only the review reel has A/B/C labels.
    ff=encoder
    labels=(q/'粗版/中文字幕.ass').read_text(encoding='utf-8').split('Dialogue:')[0]
    labels=labels.replace('1,3.2,1.8,2,60,60,66,1','3,10,0,7,60,60,48,1').replace('&H180B0907','&H40101010')
    def tc(t):
        h=round(t*100)
        return f'{h//360000}:{h//6000%60:02}:{h//100%60:02}.{h%100:02}'
    for i,k in enumerate(names):
        labels+=f'Dialogue: 0,{tc(i*d+.03)},{tc((i+1)*d-.06)},CN,,0,0,0,,{k}　{names[k]}版\n'
    (root/'工作/labels.ass').write_text(labels,encoding='utf-8')
    cmd=[ff,'-y','-nostdin','-v','error']
    for clip in clips:cmd+=['-i',str(release/clip)]
    graph=''.join(f'[{i}:v][{i}:a]' for i in range(3))+'concat=n=3:v=1:a=1[v][a];[v]ass=labels.ass[video]'
    final=release/'三版片头连看.mp4'
    subprocess.run(cmd+['-filter_complex',graph,'-map','[video]','-map','[a]','-c:v','libx264','-preset','veryfast','-crf','19','-c:a','aac','-b:a','192k','-movflags','+faststart',str(final)],cwd=root/'工作',check=True)
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(final),'-f','null','-'],check=True)
    print(final)

if args.audio_only:print(release)
