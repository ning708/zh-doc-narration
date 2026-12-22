"""Extract a sample-exact local mix, separate it and transcribe vocals offline."""
import runtime_tools
import argparse,json,os,subprocess,sys
from pathlib import Path
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('source',type=Path)
ap.add_argument('work',type=Path)
ap.add_argument('--start',default=0.,type=float)
ap.add_argument('--seconds',type=float)
ap.add_argument('--language',default='en')
ap.add_argument('--hint',default='')
ap.add_argument('--ambient-only',action='store_true',help='已核实片段无原对白，直接保留环境音或静音，跳过分轨识别')
ap.add_argument('--only-demucs',action='store_true',help='仅执行 HTDemucs 分轨，跳过 Whisper 识别')
ap.add_argument('--only-asr',action='store_true',help='仅执行 Whisper 识别，要求已完成分轨')
ap.add_argument('--refresh-asr',action='store_true',help='重新识别，沿用已有分轨')
ap.add_argument('--demucs',type=Path)
ap.add_argument('--whisper',type=Path)
a=ap.parse_args()
src=a.source.resolve(strict=True)
source_info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(src)]))
dur=runtime_tools.video_duration(source_info)
has_audio=any(st['codec_type']=='audio' for st in source_info['streams'])
if not has_audio and not a.ambient_only:ap.error('素材没有音轨，确认无对白后可使用 --ambient-only')
length=a.seconds if a.seconds is not None else dur-a.start
if not (a.start>=0 and length>=2 and a.start+length<=dur+.04):ap.error('片段不在素材范围内')
if a.only_demucs and a.only_asr:ap.error('--only-demucs 和 --only-asr 不能同时使用')
import importlib.util
if a.ambient_only:
    modules=('soundfile',)
elif a.only_demucs:
    modules=('numpy','torch','torchaudio','demucs','safetensors','soundfile')
elif a.only_asr:
    modules=('faster_whisper','soundfile')
else:
    modules=('numpy','torch','torchaudio','demucs','safetensors','faster_whisper','soundfile')
missing=[name for name in modules if importlib.util.find_spec(name) is None]
if missing and (a.only_demucs or a.only_asr or not (a.work/'source.json').is_file()):ap.error('缺少 '+', '.join(missing)+'，按 setup_env.py 的 prepare 阶段准备环境')
a.work.mkdir(exist_ok=True,parents=True)
def model_path(p,kind):
    if p:
        path=p.expanduser().resolve(strict=True)
        if kind=="demucs" and path.is_file():return path
        found=runtime_tools.model_at(kind,path)
    else:
        found=runtime_tools.local_model(kind)
    if not found:ap.error(f'缺少完整的 {kind} 模型。指定模型路径，或运行 fetch_models.py --download')
    return found
weights=None if a.ambient_only else model_path(a.demucs,'demucs')
asr=None if a.ambient_only else model_path(a.whisper,'whisper')
os.chdir(a.work)
meta=dict(source=str(src),size=src.stat().st_size,mtime=src.stat().st_mtime_ns,start=a.start,seconds=length,weights=str(weights),asr=str(asr))
if a.ambient_only:meta['audio_mode']='ambient-only'
info=Path('source.json')
if info.exists() and json.loads(info.read_text(encoding='utf-8'))!=meta:ap.error('工作目录已关联其他素材、范围或模型。请选择新目录')
if not info.exists() and any(Path('.').iterdir()):ap.error('请选择空工作目录')
info.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
mix=Path('原轨.wav')
if not mix.exists():
    base=['ffmpeg','-nostdin','-y','-v','error']
    audio_input=['-ss',str(a.start),'-i',str(src),'-map','0:a:0'] if has_audio else ['-f','lavfi','-i','anullsrc=r=44100:cl=stereo']
    # Keep the exact number of output frames, including a short original audio tail.
    subprocess.run(base+audio_input+['-vn','-af',f'aresample=44100,apad=whole_len={round(length*44100)},atrim=end_sample={round(length*44100)}','-ac','2','-c:a','pcm_s16le','原轨.tmp.wav'],check=True)
    Path('原轨.tmp.wav').replace(mix)
import soundfile as sf
def valid_track(fn,frames,channels):
    try:
        inf=sf.info(fn)
        return inf.samplerate==44100 and inf.channels==channels and inf.frames==frames
    except (OSError,RuntimeError):return False
frames=round(length*44100)
if not valid_track(str(mix),frames,2):ap.error('原音轨不完整，请另存工程重新提取')
if a.ambient_only:
    import shutil
    print('无对白模式：保留原环境声，跳过 HTDemucs 和 Whisper')
    if not valid_track('音乐环境.wav',frames,2):
        shutil.copyfile(mix,'音乐环境.tmp.wav')
        Path('音乐环境.tmp.wav').replace('音乐环境.wav')
    if not valid_track('原声人声.wav',frames,2):
        subprocess.run(['ffmpeg','-nostdin','-y','-v','error','-f','lavfi','-i','anullsrc=r=44100:cl=stereo',
                        '-af',f'atrim=end_sample={frames}','-c:a','pcm_s24le','原声人声.tmp.wav'],check=True)
        Path('原声人声.tmp.wav').replace('原声人声.wav')
    for name in ('识别.txt','识别.jsonl'):Path(name).write_text('',encoding='utf-8')
    Path('识别配置.json').write_text(json.dumps({'audio_mode':'ambient-only','segments':0},ensure_ascii=False),encoding='utf-8')
    raise SystemExit
run_settings=dict(language=a.language,hint=a.hint)
config=Path('识别配置.json')
if not a.refresh_asr and config.exists() and all(valid_track(fn,frames,2) for fn in ['原声人声.wav','音乐环境.wav']):
    saved=json.loads(config.read_text(encoding='utf-8'))
    if saved.get('settings')==run_settings and all(Path(fn).exists() and Path(fn).stat().st_size==saved.get(fn) for fn in ('识别.txt','识别.jsonl')):
        print('已复用相同素材、分轨和识别配置',saved['segments'],'段')
        raise SystemExit
if not all(valid_track(fn,frames,2) for fn in ['原声人声.wav','音乐环境.wav']):
    if missing:ap.error('缺少 '+', '.join(missing)+'，无法完成分轨')
    import numpy as np, torch,soundfile as sf, json,time
    from fractions import Fraction
    from demucs.htdemucs import HTDemucs
    from demucs.apply import apply_model
    from safetensors import safe_open
    from safetensors.torch import load_file
    torch.set_num_threads(5)
    torch.manual_seed(17)
    p=weights
    kw=json.loads(safe_open(p,framework='pt').metadata()['kwargs'])
    kw['segment']=Fraction(39,5)
    model=HTDemucs(**kw)
    model.load_state_dict(load_file(str(p)));model.eval()
    print('model ready',flush=True)
    x,sr=sf.read('原轨.wav',dtype='float32')
    assert sr==44100
    out=Path('分轨');out.mkdir(exist_ok=True)
    with torch.inference_mode():
     for i in range(0,len(x),40*sr):
      dst=out/f'{i//sr:04}.flac'
      left=max(0,i-3*sr);right=min(len(x),i+43*sr)
      if dst.exists() and valid_track(str(dst),right-left,4):continue
      z=torch.tensor(x[left:right].T.copy())
      r=z.mean(0); mu=r.mean();sd=r.std().clamp_min(1e-7)
      sep=apply_model(model,((z-mu)/sd)[None],device='cpu',shifts=0,split=True,overlap=.28,progress=False)[0]*sd+mu
      bg=sep[:3].sum(0)
      sig=torch.cat([sep[3],bg]).T.numpy()
      sf.write(out/'tmp.flac',sig,sr,subtype='PCM_24')
      (out/'tmp.flac').rename(dst)
      print(time.ctime(),i//sr, len(sig)/sr,flush=True)
    weights=np.zeros(len(x),np.float32)
    mix=np.zeros((len(x),4),np.float32)
    for i in range(0,len(x),40*sr):
     off=max(0,i-3*sr);z,_=sf.read(out/f'{i//sr:04}.flac',dtype='float32');z=z[:len(x)-off]
     w=np.minimum(1,np.minimum(np.arange(len(z))+1,np.arange(len(z),0,-1))/(sr*3))
     mix[off:off+len(z)]+=z*w[:,None];weights[off:off+len(z)]+=w
    mix/=weights[:,None]
    sf.write('原声人声.wav',mix[:,:2],sr,subtype='PCM_24')
    sf.write('音乐环境.wav',mix[:,2:],sr,subtype='PCM_24')

    del x, mix, weights, model

if a.only_demucs:
    print('分轨完成，按 --only-demucs 跳过识别',length)
    raise SystemExit
if "faster_whisper" in missing:ap.error("缺少 faster-whisper，无法重新识别")
from faster_whisper import WhisperModel
m=WhisperModel(str(asr),device='cpu',compute_type='int8',cpu_threads=5,local_files_only=True)
gen,info=m.transcribe('原声人声.wav',beam_size=3,language=None if a.language=='auto' else a.language,word_timestamps=True,initial_prompt=a.hint or None,condition_on_previous_text=False)
with open('识别.tmp.jsonl','w',encoding='utf-8') as f,open('识别.tmp.txt','w',encoding='utf-8') as t:
    for z in gen:
        print(round(z.start,2),round(z.end,2),z.text,file=t,flush=True)
        print(json.dumps([z.start,z.end,z.text,[[w.start,w.end,w.word,round(w.probability,3)] for w in z.words or []]],ensure_ascii=False),file=f)
for ext in ('jsonl','txt'):Path('识别.tmp.'+ext).replace('识别.'+ext)
stats={fn:Path(fn).stat().st_size for fn in ('识别.txt','识别.jsonl')}
stats.update(settings=run_settings,segments=len(Path('识别.jsonl').read_text(encoding='utf-8').splitlines()))
config.write_text(json.dumps(stats,ensure_ascii=False),encoding='utf-8')
if not stats['segments']:print('未识别到语音，请结合原声及字幕检查无对白区间、语言和音轨')
print('识别完成',length,info.language)
