"""Extract accurately timed local frames for an agent's visual review, even before ASR setup."""
import argparse
import json
import math
from pathlib import Path
import subprocess

import runtime_tools


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="完整原视频，或包含 source.json 的制作目录")
    p.add_argument("output", type=Path, help="新的抽帧目录")
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--end", type=float, help="工作时间线内的终点秒，默认片段末尾")
    how=p.add_mutually_exclusive_group()
    how.add_argument("--interval", type=float, default=10, help="抽帧间隔，默认 10 秒")
    how.add_argument("--at", type=float, nargs="+", help="显式指定多个工作秒数")
    p.add_argument("--width", type=int, default=960)
    a=p.parse_args()
    src=a.source.expanduser().resolve(strict=True)
    if src.is_dir():
        meta=json.loads((src/"source.json").read_text(encoding="utf-8"))
        src=Path(meta["source"]).resolve(strict=True)
        st=src.stat()
        if (st.st_size,st.st_mtime_ns)!=(meta["size"],meta["mtime"]):
            p.error("源片发生变化，请重新核对工程")
        duration=meta["seconds"]
        edit=meta.get("edit",[[meta["start"],meta["start"]+duration,0]])
    else:
        info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(src)]))
        duration=runtime_tools.video_duration(info)
        edit=[[0,duration,0]]
    end=duration if a.end is None else a.end
    if not 0<=a.start<end<=duration or not 160<=a.width<=1920 or not math.isfinite(a.interval) or a.interval<=0:
        p.error("核对时间范围、抽帧间隔和宽度")
    if a.at is None:
        count=math.ceil((end-a.start)/a.interval)
        if count>300:p.error("请增大间隔或缩小区间，单次至多抽 300 张")
        times=[a.start+i*a.interval for i in range(count)]
    else:
        times=sorted(set(a.at))
    if not times or len(times)>300 or any(not a.start<=t<end for t in times):
        p.error("抽帧时间需在指定范围内（终点不包含）")
    output=a.output.expanduser().resolve()
    output.mkdir(parents=True,exist_ok=False)
    index=[]
    for n,t in enumerate(times):
        for i,(left,right,start) in enumerate(edit):
            stop=edit[i+1][2] if i+1<len(edit) else duration
            if start<=t<stop:
                source_t=left+t-start
                break
        else:raise ValueError(f"剪辑表未覆盖 {t}")
        file=output/f"{n+1:03d}-{t:09.3f}s.jpg"
        subprocess.run(["ffmpeg","-nostdin","-v","error","-ss",str(source_t),"-i",str(src),
                        "-frames:v","1","-vf",f"scale=w='min({a.width},iw)':h=-2",
                        "-q:v","3",str(file)],check=True)
        if not file.is_file() or not file.stat().st_size:
            raise ValueError(f"无法提取 {t} 秒，试用该时间之前的帧")
        index.append({"file":file.name,"timeline_seconds":round(t,3),"source_seconds":round(source_t,3)})
    (output/"frames.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"已输出 {len(index)} 帧",output)


if __name__=="__main__":main()
