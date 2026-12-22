"""Compare identical moments in two completed cuts with burnt-in labels."""
import runtime_tools
import argparse,subprocess,shutil,tempfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('old',type=Path)
p.add_argument('new',type=Path)
p.add_argument('output',type=Path)
g=p.add_mutually_exclusive_group(required=True)
g.add_argument('--span',nargs=3,action='append',metavar=('TITLE','START','END'))
g.add_argument('--pair',nargs=5,action='append',metavar=('TITLE','OLD_IN','OLD_OUT','NEW_IN','NEW_OUT'))
p.add_argument('--font',default=runtime_tools.font())
p.add_argument('--ffmpeg')
args=p.parse_args()
ff=runtime_tools.render_ffmpeg(args.ffmpeg)
srcs=[args.old.resolve(strict=True),args.new.resolve(strict=True)]
def duration(src):
    return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(src)]))
limits=list(map(duration,srcs))
if args.output.exists():p.error('另选对比输出名，保留现有文件')
ass="""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: CN,FONT,47,&H00FFFFFF,&H000000FF,&H201C2118,&H88000000,-1,0,0,0,100,100,1,0,3,12,0,7,68,68,55,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""".replace('FONT',args.font)
def tc(t):
    n=round(t*100)
    return f'{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}'
cmd=[ff,'-n','-nostdin','-v','error']
filters=[]
concat=''
ix=0
elapsed=0
pairs=args.pair or [(label,a,b,a,b) for label,a,b in args.span]
for n,(label,left,right,newleft,newright) in enumerate(pairs,1):
    if not label.strip() or any(c in label for c in '{}\\\n'):p.error('检查标题')
    for version,src,limit,start,end in zip(['旧版','新版'],srcs,limits,[left,newleft],[right,newright]):
        a,b=float(start),float(end)
        if not 0<=a<b<=limit or b-a<.5:p.error('检查片段边界')
        d=b-a
        cmd+=['-ss',str(a),'-t',str(d),'-threads','2','-i',str(src)]
        filters.extend([f'[{ix}:v]setpts=PTS-STARTPTS,fps=30,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1[v{ix}]',f'[{ix}:a]asetpts=PTS-STARTPTS,afade=in:d=0.04,afade=out:st={d-.08}:d=0.08[a{ix}]'])
        concat+=f'[v{ix}][a{ix}]'
        ass+=f'Dialogue: 0,{tc(elapsed+.04)},{tc(elapsed+d-.05)},CN,,0,0,0,,{n:02}　{label}    /    {version}\n'
        elapsed+=max(d,round(d*30)/30)
        ix+=1
filters+=[concat+f'concat=n={ix}:v=1:a=1[v][a]','[v]ass=label.ass[final]']
with tempfile.TemporaryDirectory() as temp:
    (Path(temp)/'label.ass').write_text(ass,encoding='utf-8')
    subprocess.run(cmd+['-filter_complex',';'.join(filters),'-map','[final]','-map','[a]','-map_chapters','-1','-c:v','libx264','-crf','19','-preset','veryfast','-c:a','aac','-b:a','192k','-movflags','+faststart',str(args.output.resolve())],cwd=temp,check=True)
subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(args.output),'-f','null','-'],check=True)
print('对比视频秒数',duration(args.output))
