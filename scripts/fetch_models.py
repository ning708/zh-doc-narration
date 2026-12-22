"""Find or explicitly fetch the public model files used by prepare.py."""
import argparse
import json

import runtime_tools


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--download", action="store_true", help="允许从 Hugging Face 获取缺失权重")
    args = p.parse_args()
    paths = {}
    for key in ("demucs", "whisper"):
        repo, files = runtime_tools.MODELS[key]
        found = runtime_tools.local_model(key)
        if not found and args.download:
            from huggingface_hub import snapshot_download
            snapshot = snapshot_download(repo, allow_patterns=list(files), cache_dir=str(runtime_tools.hub()))
            found = runtime_tools.model_at(key, snapshot)
        if found:
            paths[key] = str(found)
        else:
            print(f"缺少 {repo} 中的 {', '.join(files)}")
    print(json.dumps(paths, ensure_ascii=False, indent=2))
    if len(paths) != 2:
        p.exit(1, "准备缺少的权重后再运行，或显式使用 --download\n")


if __name__ == "__main__":
    main()
