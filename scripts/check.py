"""Offline readiness report before synthesis. No credentials or remote calls."""
import runtime_tools
import argparse,json,math,shutil,subprocess,wave
from pathlib import Path
from fractions import Fraction
from delivery import chapters
from voices import plan,stage_dir

def check(w,stage,ffmpeg=None,audio_only=False):
    import soundfile as sf
    from narration_audio import read_profile
    read_profile(w/'mix.json' if (w/'mix.json').exists() else None)
    meta=json.loads((w/'source.json').read_text(encoding='utf-8'))
    dur=meta['seconds']
    if not math.isfinite(dur) or dur<2:raise ValueError('无效的素材时长')
    src=Path(meta['source'])
    st=src.stat()
    if (st.st_size,st.st_mtime_ns)!=(meta['size'],meta['mtime']):raise ValueError('源片大小或修改时间变化')
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',src]))
    v=next(s for s in info['streams'] if s['codec_type']=='video')
    end=runtime_tools.video_duration(info)
    fps=Fraction(v['avg_frame_rate'])
    if fps<=0:raise ValueError('未知帧率')
    if 'edit' in meta and fps!=Fraction(v['r_frame_rate']):raise ValueError('非恒定帧率，请先转换并检查同步')
    cursor=0
    for left,right,t in meta.get('edit',[[meta['start'],meta['start']+dur,0]]):
        if not (0<=left<right<=end+.04 and abs(t-cursor)<.001 and round((t+right-left)*fps)>round(t*fps)):
            raise ValueError('检查时间线 '+str((left,right,t)))
        cursor=t+right-left
    if abs(cursor-dur)>.001:raise ValueError('重排总长不符')
    for f in ['原声人声.wav','音乐环境.wav']:
        i=sf.info(w/f)
        if i.samplerate!=44100 or i.channels!=2 or abs(i.frames-round(dur*44100))>1:raise ValueError(f+' 格式或时长不符')
    ch=chapters(w,dur)
    for fn in ('above','lower','location'):
        path=w/(fn+'.json')
        if not path.exists():continue
        for a,b,*opt in json.loads(path.read_text(encoding='utf-8')):
            if not (0<=a<b and (len(opt)==2 and -80<=opt[0]<=0 and 0<=opt[1]<=9 if fn=='location' else not opt)):raise ValueError(fn+' 区间错误')
            if b>dur:print('检查超出片段的区间',fn,a,b)
    rows=list(plan(w,stage))
    if not rows:raise ValueError('空稿')
    missing=set()
    for a,b,t,_,voice,req,code,path in rows:
        if len(''.join(c for c in t if c.isalnum()))/(b-a)>5:print('语速偏紧',a)
        if any(len(k)>19 for k in t.split('|')):print('长字幕',a)
        if not path:
            missing.add(code)
            continue
        with wave.open(str(path.with_suffix('.wav')),'rb') as f:
            if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(24000,1,2) or len(f.readframes(f.getnframes()))!=2*f.getnframes():raise ValueError('音频损坏 '+str(path))
        fix=stage_dir(w,stage)/'校时'/path.name
        receipt=json.loads(path.read_text(encoding='utf-8'))
        words=json.loads(fix.read_text(encoding='utf-8')) if fix.exists() else receipt['words']
        if ''.join(x['word'] for x in words)!=req['text']:raise ValueError('缺字或需校时 '+str(path))
        if not fix.exists() and receipt.get('timing')=='estimated':print('需抽查估算时间',a)
    pending=list((stage_dir(w,stage)/'干音').glob('*.pending'))
    if pending:raise ValueError(f'存在 {len(pending)} 个未确认请求，先核实用量')
    print(src.name,stage,dur,'秒',len(rows),'句',len(missing),'个待合成请求',len(ch),'章')
    print('磁盘可用 GiB',round(shutil.disk_usage(w).free/2**30,2))
    if not audio_only:
        print('压制工具',runtime_tools.render_ffmpeg(ffmpeg))
    return len(missing)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('work',type=Path)
    ap.add_argument('--stage',choices=['draft','final'],default='draft')
    ap.add_argument('--ready',action='store_true',help='检查是否已备齐录音')
    ap.add_argument('--ffmpeg')
    ap.add_argument('--audio-only',action='store_true')
    a=ap.parse_args()
    if check(a.work,a.stage,a.ffmpeg,a.audio_only) and a.ready:ap.error('仍有未合成的录音')
