"""Local chapter generation and staged delivery. No network calls."""
from pathlib import Path
import json,subprocess,time

def chapters(root,duration):
    p=root/'chapters.json'
    if not p.exists():return []
    rows=json.loads(p.read_text(encoding='utf-8'))
    prev=-1
    for t,title in rows:
        if not (prev<round(t*1000)<round(duration*1000) and t>=0 and isinstance(title,str) and title.strip()) or any(c in title for c in '\r\n\0'):
            raise ValueError('检查章节起点、顺序、标题和总时长')
        prev=round(t*1000)
    if not rows or rows[0][0]!=0:raise ValueError('章节应从 0 秒开始')
    return rows

def mux(video,rows,duration,report,dest):
    if not rows:return
    data=[';FFMETADATA1']
    lines=[]
    for j,(a,title) in enumerate(rows):
        b=rows[j+1][0] if j+1<len(rows) else duration
        escaped=''.join(('\\' if c in '\\;#=' else '')+c for c in title)
        data.extend(['[CHAPTER]','TIMEBASE=1/1000',f'START={round(a*1000)}',f'END={round(b*1000)}','title='+escaped])
        def tc(t):return f'{int(t)//3600:02d}:{int(t)//60%60:02d}:{int(t)%60:02d}'
        lines.append(f'【{tc(a)}】{title}')
        lines.extend(tc(r['start'])+'  '+r['script'].replace('|','') for r in report if a<=r['start']<b)
        lines.append('')
    (dest/'分章讲述稿.txt').write_text('\n'.join(lines),encoding='utf-8')
    meta=Path('chapters.ffmetadata')
    meta.write_text('\n'.join(data)+'\n',encoding='utf-8')
    tmp=Path('chaptered.mp4')
    subprocess.run(['ffmpeg','-nostdin','-y','-v','error','-i',video,'-f','ffmetadata','-i',meta,'-map','0:v:0','-map','0:a:0','-map_chapters','1','-c','copy','-movflags','+faststart',tmp],check=True)
    actual=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_chapters','-of','json',tmp]))['chapters']
    if len(rows)!=len(actual) or any(z['tags']['title']!=title or abs(float(z['start_time'])-a)>.002 for z,(a,title) in zip(actual,rows)):
        raise ValueError('章节回读校验失败')
    tmp.replace(video)

def publish(workspace,dest,preview=False):
    # Back up only after the staged set passes all checks. Roll back a failed swap.
    target=workspace/('音频预检' if preview else '交付')
    if target.is_symlink():raise ValueError('交付目录不能是符号链接')
    if preview:
        for name in ['配音记录.json','中文字幕.ass']:Path(name).replace(dest/name)
        Path('制作快照').replace(dest/'制作快照')
        files=[(dest,target)]
    else:
        files=[(p,workspace/p.name) for p in Path.cwd().iterdir() if p!=dest and p.name not in ('交付','chapters.ffmetadata')]
        files.append((dest,target))
    backup=workspace/'历史版本'/str(time.time_ns())
    moved=[];saved=[]
    try:
        for src,dst in files:
            if dst.exists():
                backup.mkdir(parents=True,exist_ok=True)
                old=backup/dst.name
                dst.replace(old)
                saved.append((old,dst))
            src.replace(dst)
            moved.append((dst,src))
    except BaseException:
        for a,b in reversed(moved):a.replace(b)
        for a,b in reversed(saved):a.replace(b)
        raise
    if saved:print('前版保存在',backup)
