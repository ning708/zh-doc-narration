"""Render an edited, time-coded third-person Mandarin narration. Local only."""
import runtime_tools
from narration_audio import db, process, read_profile
import tempfile,delivery
import argparse, json, os, re, shutil
from pathlib import Path
import numpy as np
import soundfile as sf
from voices import plan,stage_dir
from fractions import Fraction
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('work',type=Path)
ap.add_argument('--font',default=runtime_tools.font())
ap.add_argument('--ffmpeg',help='FFmpeg with libass and libx264')
ap.add_argument('--audio-only',action='store_true')
ap.add_argument('--stage',choices=['draft','final'],default='draft')
args=ap.parse_args()
os.chdir(args.work)
root=Path.cwd()
draft=args.stage=='draft'
meta=json.loads(Path('source.json').read_text(encoding='utf-8'))
duration=meta['seconds']
workspace=stage_dir(root,args.stage)
workspace.mkdir(exist_ok=True)
chapters=delivery.chapters(root,duration)
ff=None if args.audio_only else runtime_tools.render_ffmpeg(args.ffmpeg)
source=Path(meta['source'])
if source.stat().st_size!=meta['size'] or source.stat().st_mtime_ns!=meta['mtime']:
    raise ValueError('源片发生变化，请核对后再渲染')
staging=tempfile.TemporaryDirectory(prefix='.build-',dir=workspace)
os.chdir(staging.name)
dest=Path('交付')
dest.mkdir(exist_ok=True)
def config(name,default):
    p=root/(name+'.json')
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default
low=config('lower',[])
above=config('above',[])
location=config('location',[])
display=config('display',{})
mix_profile=read_profile(root/'mix.json' if (root/'mix.json').exists() else None)
def load_items():
    for a,b,t,line,voice,req,code,p in plan(root,args.stage):
        if not p:raise ValueError(f'{a}s 未找到缓存，请先运行 voices.py')
        d=json.loads(p.read_text(encoding='utf-8'))
        x,s=sf.read(p.with_suffix('.wav'))
        if x.ndim!=1 or s!=24000 or len(x)<.12*s:raise ValueError(p)
        align=workspace/'校时'/p.name
        if align.is_file(): d['words']=json.loads(align.read_text(encoding='utf-8'))
        if d.get('timing')=='estimated' and not align.is_file():print('粗版按语音长度估算字幕',a)
        words=d['words']
        if ''.join(w['word'] for w in words)!=req['text']:
            raise ValueError(f'{a}s 返回时间戳缺字，试听并在 {align} 提供校正词表')
        units=[]
        prev_start=0
        for w in words:
            if not prev_start<=w['startTime']<=w['endTime']<=len(x)/s+.12:raise ValueError(f'检查对齐 {p}')
            prev_start=w['startTime']
            units.extend([w]*len(w['word']))
        yield a,b,p.stem,t,x,s,d,units
import scipy.signal as sg,scipy.ndimage as ndi,subprocess,soxr,math
sr=48000
def tc(t,ass=False):
 s=round(t*100)
 h,m=divmod(s//6000,60)
 return (f'{h}:{m:02d}:{s//100%60:02d}.{s%100:02d}' if ass else f'{h:02d}:{m:02d}:{s//100%60:02d},{s%100*10:03d}')
ass='''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: CN,__ZH_FONT__,59,&H00FFFFFF,&H000000FF,&H180B0907,&H88000000,-1,0,0,0,100,100,1.1,0,1,3.2,1.8,2,60,60,66,1
Style: Low,__ZH_FONT__,56,&H00FFFFFF,&H000000FF,&H180B0907,&H88000000,-1,0,0,0,100,100,1.1,0,1,3.2,1.8,2,60,60,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
ass=ass.replace('__ZH_FONT__',args.font)
if above:
 cn=next(q for q in ass.splitlines() if q.startswith('Style: CN,'))
 ass=ass.replace(cn,cn+'\n'+cn.replace('CN,','Above,').replace('60,66,1','60,153,1'))
items=list(load_items())
# Keep local version inputs outside the published folder. Never copy credentials.
snapshot=Path('制作快照')
snapshot.mkdir()
for name in ('译稿.txt','source.json','cuts.json','chapters.json','edge.json' if draft else 'voice.json',
             'display.json','lower.json','above.json','location.json','mix.json','片头/选定.json'):
    f=root/name
    if f.is_file():shutil.copyfile(f,snapshot/f.name)
for item in items:
    fix=workspace/'校时'/(item[2]+'.json')
    if fix.exists():
        (snapshot/'校时').mkdir(exist_ok=True)
        shutil.copyfile(fix,snapshot/'校时'/fix.name)
(snapshot/'mix.resolved.json').write_text(json.dumps(mix_profile,ensure_ascii=False,indent=2),encoding='utf-8')
if not items:raise ValueError('未找到旁白')
dub=np.zeros(round(sr*duration),dtype='float32')
cap=[];report=[];lastend=0
for n,(a,b,stem,t,x,s,d,ws) in enumerate(items):
 nz=np.flatnonzero(abs(x)>.0025)
 if not len(nz):raise ValueError(stem)
 x=x[:max(int(ws[-1]['endTime']*s)+int(.09*s),nz[-1]+int(.08*s))]
 end=items[n+1][0]-.075 if n+1<len(items) else duration-.32
 avail=min(end,b+.08)-a
 factor=min(1.0 if draft else 1.048,avail/(len(x)/s))
 if draft and .78<=factor<.98:
    # Preserve pitch for review. Trim only padding after the last word.
    raw=subprocess.run(['ffmpeg','-v','error','-f','f32le','-ar',str(s),'-ac','1','-i','pipe:0','-af',f'atempo={1/(factor*.99):.6f}','-f','f32le','pipe:1'],input=x.astype('<f4').tobytes(),stdout=subprocess.PIPE,check=True).stdout
    adjusted=np.frombuffer(raw,dtype='<f4').astype(float)
    ratio=len(adjusted)/len(x)
    if len(adjusted)>round(avail*s):raise ValueError(f'{a}s 粗版语速需调整，请缩句或设置 edge.json')
    print(f'{a}s 粗版临时加速 {1/ratio:.2f} 倍，精修前核对句长')
    ws=[dict(w,startTime=w['startTime']*ratio,endTime=w['endTime']*ratio) for w in ws]
    x=adjusted
    factor=1.0

 if factor<.92:raise ValueError(f'{a}s 旁白太长，优先缩句或借用临近的空白')
 y=soxr.resample(x,s,sr*factor,quality='VHQ')
 y=process(y,mix_profile)
 y[:125]*=np.linspace(0,1,125);y[-880:]*=np.linspace(1,0,880)


 start=round(a*sr);assert start>=lastend,(a,lastend/sr)
 dub[start:start+len(y)]=y;lastend=start+len(y)
 report.append(dict(file=stem,start=a,end=round(lastend/sr,4),target=b,script=t,voice=d['voice'],speed=d['request']['voice_settings'].get('speed',d['request']['voice_settings'].get('rate')),factor=round(factor,5)))
 k=0
 for j,txt in enumerate(t.split('|')):
  b0=a+ws[k]['startTime']*factor
  e0=a+max(w['endTime'] for w in ws[k:k+len(txt)])*factor
  k+=len(txt)
  txt=display.get(txt,txt.rstrip('。，、'))
  if not txt or any(c in txt for c in ['{','}',chr(92),chr(10)]):raise ValueError('检查字幕 '+txt)
  if len(txt)>19:print('建议拆字幕',a,txt)
  cap.append([max(0,b0-.055),min(max(e0+.21,b0+.74),duration-.20),txt])
srt=''
for i,c in enumerate(cap):
 if i<len(cap)-1:
  nxt=cap[i+1][0]
  if nxt-c[1]<.2:c[1]=nxt-.02
 a,b,t=c
 if b-a<=.3 or b>duration or not np.any(abs(dub[round(sr*a):round(sr*b)])>.009):raise ValueError((a,b,t))
 if len(t)/(b-a)>9.5:print('reading',round(a,1),round(b-a,1),t)
 style='Low' if any(l<b and h>a for l,h in low) else 'CN'
 if any(l<b and h>a for l,h in above):style='Above'
 srt+=f'{i+1}\n{tc(a)} --> {tc(b)}\n{t}\n\n'
 ass+=f'Dialogue: 0,{tc(a,True)},{tc(b,True)},{style},,0,0,0,,{t}\n'
Path('中文字幕.ass').write_text(ass,encoding='utf-8');(dest/'中文字幕.srt').write_text(srt,encoding='utf-8')
Path('配音记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),encoding='utf-8')
shutil.copyfile('配音记录.json',snapshot/'配音记录.json')
print(len(cap),'captions',lastend/sr,'end')
sf.write(dest/'中文人声.wav',dub/max(1.,abs(dub).max()/.985),sr,subtype='PCM_24')
(dest/'讲述稿.txt').write_text(''.join(f"{tc(q['start'])}  {q['script'].replace('|','')}\n" for q in report),encoding='utf-8')

bed,s=sf.read(root/'音乐环境.wav',dtype='float32')
vo,vs=sf.read(root/'原声人声.wav',dtype='float32')
if vs!=44100 or s!=vs or vo.shape!=bed.shape or abs(len(bed)-round(duration*s))>1:
 raise ValueError('请先按成片时间线重排两条 44.1 kHz 分轨')
# Residual dialogue reduction in the centre, preserving the stereo ambience.
def midclean(a,v):
 f,t,B=sg.stft(a,fs=s,nperseg=2048,noverlap=1536)
 V=sg.stft(v,fs=s,nperseg=2048,noverlap=1536)[2]
 mask=abs(B)**2/(abs(B)**2+.06*abs(V)**2+1e-12)
 mask=ndi.gaussian_filter(mask,(1.25,1.55))
 band=np.interp(f,[0,70,160,6000,9200],[0,.1,1,1,.2])
 k=1-(1-mask)*band[:,None]*.83
 return sg.istft(B*k,fs=s,nperseg=2048,noverlap=1536)[1][:len(a)]
for l in range(0,len(bed),s*10):
 r=min(l+s*10,len(bed))
 seg=bed[l:r];mid=seg.mean(1)
 if len(mid)<4096:continue
 c=midclean(mid,vo[l:r].mean(1))
 alpha=np.ones_like(mid)
 alpha[:1200]=np.linspace(0,1,1200);alpha[-1200:]=np.linspace(1,0,1200)
 seg+=((c-mid)*alpha)[:,None]
bins=math.ceil(len(dub)/480)
def grid(x,hop):
    x=x.reshape(len(x),-1)[:bins*hop]
    return np.pad(x,((0,bins*hop-len(x)),(0,0))).reshape(bins,-1)
source_active=10*np.log10(1e-10+ndi.gaussian_filter1d((grid(vo,441)**2).mean(1),9))
# Restore only explicitly marked production sound, with tapered edges.
for st,en,g,boost in location:
 if not (0<=st<en and -80<=g<=0 and 0<=boost<=9):raise ValueError('检查 location.json')
 if st>=duration:continue
 x,y=round(s*st),round(s*min(duration,en))
 ramp=min(round(.20*s),(y-x)//2)
 if ramp<1:continue
 win=np.ones(y-x,dtype='float32')
 win[:ramp]=np.linspace(0,1,ramp)
 win[-ramp:]=np.linspace(1,0,ramp)
 bed[x:y]+=vo[x:y]*win[:,None]*db(g)
del vo
bed=soxr.resample(bed,s,sr,quality='VHQ')
bed=np.pad(bed,((0,max(0,len(dub)-len(bed))),(0,0)))[:len(dub)]
bed=sg.sosfilt(sg.butter(2,32,fs=sr,btype='highpass',output='sos'),bed,axis=0).astype('float32')
def env(x):
 e=(grid(x,480)**2).mean(1)
 return 10*np.log10(ndi.gaussian_filter1d(e,15)+1e-10)
# Restore depth during pauses, duck score around dialogue
act=ndi.gaussian_filter1d(ndi.maximum_filter1d(np.clip((env(dub)+45)/16,0,1),30),12)
level=env(bed)
gain=ndi.gaussian_filter1d(np.clip((-28-level)*.64,-11,4.5),15)-3.1*act+1.2*(1-act)
bleed=ndi.gaussian_filter1d(np.clip((source_active+36)/14,0,1)*(1-np.clip((env(dub)+47)/15,0,1)),13)
gain-=7.5*bleed
for st,en,g,boost in location:
 gain+=boost*ndi.gaussian_filter1d(((np.arange(bins)*.01>st+.22)&(np.arange(bins)*.01<en-.22)).astype(float),12)
bed*=db(np.interp(np.arange(len(dub))/480,np.arange(len(act)),gain))[:,None]
bed[:1920]*=np.linspace(0,1,1920)[:,None]
bed[-72000:]*=np.cos(np.linspace(0,np.pi/2,72000))[:,None]
sf.write('配乐与环境.wav',bed,sr,subtype='PCM_24')
print('rms',np.percentile(env(bed),[5,50,95]),np.percentile(env(dub),[5,50,95]))
mix=bed+dub[:,None]
print('peak',20*np.log10(np.max(abs(mix))))
sf.write('混合.wav',mix,sr,subtype='FLOAT')
def run(*cmd):
    subprocess.run([str(t) for t in cmd],check=True)
def probe(p):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
master=dest/'中文混音.m4a'
flt=f'volume=1.2dB,aresample=96000,alimiter=limit=0.80:attack=5:release=90:level=0:latency=1,aresample=48000,apad=whole_len={len(dub)},atrim=end_sample={len(dub)}'
run('ffmpeg','-nostdin','-v','error','-y','-i','混合.wav','-af',flt,'-c:a','aac','-b:a','256k',master)
logs=subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',str(master),'-af','ebur128=peak=true','-f','null','-'],stderr=subprocess.PIPE,text=True,check=True).stderr
print(logs.split('Summary:')[-1][:350])
if args.audio_only:
    delivery.publish(workspace,dest,preview=True)
    os.chdir(workspace)
    print(workspace/'音频预检')
    raise SystemExit(0)
source=Path(meta['source'])
if source.stat().st_size!=meta['size'] or source.stat().st_mtime_ns!=meta['mtime']:
    raise ValueError('视频文件发生变化，请核对源文件和时间范围')
video=dest/('中文粗版.mp4' if draft else '中文讲述版.mp4')
preview="scale=w='min(1280,iw)':h=-2,fps=30," if draft else ""
temp=Path('预压制.mp4')
with open('压制日志.txt','w') as log:
    filters=f'{preview}ass=中文字幕.ass,fade=out:st={duration-.72}:d=0.70'
    runargs=[ff,'-nostdin','-hide_banner','-y','-nostats']
    if 'edit' in meta:
        # All cuts use seconds in the original file. Sound and script use output time.
        source_info=probe(source)
        stream=source_info['streams']
        v0=next(q for q in stream if q['codec_type']=='video')
        source_duration=runtime_tools.video_duration(source_info)
        fps=Fraction(v0['avg_frame_rate'])
        if fps<=0 or fps!=Fraction(v0['r_frame_rate']):
            raise ValueError('重排画面前请先将变帧率源片归一为恒定帧率')
        rate=float(fps)
        graph=[];labels=[];count=0
        for j,(left,right,start) in enumerate(meta['edit']):
            if abs(start-count/rate)>.51/rate or not 0<=left<right<=source_duration+.001:
                raise ValueError(f'第 {j+1} 个剪辑点有空隙、重叠或越界')
            n=round((start+right-left)*rate)-count
            if n<1:raise ValueError('剪辑片段不足一帧')
            count+=n
            seek=round(left*rate)/rate
            runargs+=['-threads','2','-ss',f'{seek:.9f}','-t',str((n+3)/rate),'-i',str(source)]
            graph.append(f'[{j}:v:0]trim=end_frame={n},setpts=N/(({fps})*TB)[v{j}]')
            labels.append(f'[v{j}]')
        if not labels or count!=round(duration*rate):raise ValueError('剪辑表时长不符')
        graph.append(''.join(labels)+f'concat=n={len(labels)}:v=1:a=0,setpts=N/(({fps})*TB),{filters}[video]')
        runargs+=['-i',str(master),'-filter_complex_threads','4','-filter_complex',';'.join(graph),'-map','[video]','-map',f'{len(labels)}:a:0']
    else:
        runargs+=['-ss',str(meta['start']),'-i',str(source),'-i',str(master),'-map','0:v:0','-map','1:a:0','-vf',filters]
    runargs+=['-map_metadata','-1','-t',str(duration),'-c:v','libx264','-crf','23' if draft else '18','-preset','veryfast','-pix_fmt','yuv420p','-fps_mode','passthrough','-threads','8','-c:a','copy','-metadata:s:a:0','language=zho','-movflags','+faststart',str(temp)]
    subprocess.run(runargs,stderr=log,check=True)
for l in Path('压制日志.txt').read_text(encoding='utf-8').splitlines():
    if 'glyph' in l.lower() and ('failed' in l.lower() or 'not found' in l.lower() and 'selecting' not in l.lower()):raise ValueError('检查字幕缺字 '+l[:160])
    if 'fontselect:' in l or 'glyph' in l.lower():print(l[:180])
delivery.mux(temp,chapters,duration,report,dest)
run('ffmpeg','-nostdin','-v','error','-xerror','-i',temp,'-map','0:v','-map','0:a','-f','null','-')
check=probe(temp)
v,au=check['streams'][:2]
fps=float(Fraction(v['avg_frame_rate']))
if v['codec_name']!='h264' or au['codec_name']!='aac' or max(abs(float(q['duration'])-duration) for q in (v,au))>max(.05,1.5/fps):
    raise ValueError('核对音视频时长或编码')
temp.replace(video)
for ix in sorted({0,len(cap)//2,len(cap)-1}):
    a,b,_=cap[ix]
    run('ffmpeg','-nostdin','-v','error','-y','-ss',(a+b)/2,'-i',video,'-frames:v',1,'-vf','scale=960:-2',f'检查{ix}.jpg')
(dest/'技术检查.json').write_text(json.dumps(dict(stage=args.stage,seconds=duration,video=v['codec_name'],size=[v['width'],v['height']],fps=fps,audio=au['codec_name'],sample_rate=au['sample_rate'],channels=au['channels'],captions=len(cap),takes=len(report),chapters=len(chapters),decoded=True,loudness=logs.split('Summary:')[-1].split('[out#')[0].strip()),ensure_ascii=False,indent=2),encoding='utf-8')
delivery.publish(workspace,dest)
os.chdir(workspace)
print(video,v['width'],v['height'],v['duration'],au['duration'])
