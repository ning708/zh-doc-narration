# 首次使用与操作顺序

面向第一次使用 Skill、没有历史项目或现成 Python 环境的 Agent。根据用户要求决定需要做到哪里。收到选定的视频链接时，先做第 1 步中的下载，随后准备媒体和识别环境。只做试音、只写稿或只处理本地视频时，从相应步骤进入。

## 1. 准备位置及最小下载环境

选择一个可写的项目目录，将技能目录与项目内容分开。以下用 POSIX shell 展示命令，S 为当前加载的 SKILL.md 同级 scripts 绝对路径，P 为项目目录，RUN_PY 为实际解释器。先在技能目录执行第一行，再切换到项目目录。使用不同终端调用时，把这些变量重新设置为同一组绝对路径。

```sh
S="$PWD/scripts"
```

进入用户选定的项目目录后：

```sh
P="$PWD"
RUN_PY="$(python3 -c 'import sys; print(sys.executable)')"
"$RUN_PY" -B "$S/runtime_tools.py" --stage download
```

用户已经提供了本地原片时，跳过下载初检，直接让 SRC 指向该文件。若提供视频链接，先把 URL 设为实际链接，然后运行：

```sh
"$RUN_PY" -B "$S/download_source.py" "$URL" "$P/原片"
```

如果没有 yt-dlp、aria2c、ffmpeg、ffprobe，先查看阶段初检的缺项。在获得宿主必要权限后，用该系统的方法安装，示例如下。

- macOS 已有 Homebrew 时，可用 `brew install yt-dlp aria2 ffmpeg`。
- Debian/Ubuntu 可通过系统包管理器安装 `aria2`、`ffmpeg` 和中文字体（例如 `fonts-noto-cjk`）。Python 版本优先使用 3.11 或 3.12。
- Windows 可安装官方发行的 FFmpeg、aria2、yt-dlp，将可执行文件目录加入 PATH。使用 PowerShell 中的 `Get-Command ffmpeg,ffprobe,aria2c,yt-dlp` 验证实际路径。
- 如果机器已有 FFmpeg 和 aria2c，只有 yt-dlp 缺失，可通过下一节的 `setup_env.py ... --stage download --apply` 只准备下载环境，之后使用它返回的 Python 路径启动下载脚本。无须先安装语音模型。

下载依赖及恢复策略见 [高速下载手册](download.md)。这里采用全片下载，制作范围在后续确定。使用脚本打印的 SOURCE_PATH，而不是取目录中的第一个媒体文件。

## 2. 准备或复用兼容的 Python 环境

已有可用环境时优先复用，务必用同一个绝对 Python 路径执行后续脚本。先执行 `runtime_tools.py` 查看依赖和字体候选。Python 3.10+ 为脚本最低要求，首次安装推荐 3.11 或 3.12，以减少深度学习依赖与较新解释器不兼容的情形。若系统默认 Python 太新或缺少依赖，定位当前机器可用的兼容 Python，再创建隔离环境。不要仅依赖 PATH 上另一个同名 python。

环境脚本默认只列出计划。需要安装且具备授权时，再加 `--apply`。虚拟环境可放在项目的独立目录或用户指定的可复用环境目录。

```sh
# 首先查看计划
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage prepare --models
# 缺少依赖且允许下载安装时，执行实际准备
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage prepare --models --apply
```

不同阶段可以独立准备。同一虚拟环境可以逐步扩充。

| 选项 | 准备内容 |
|---|---|
| --stage download | Python 版 yt-dlp。aria2c、ffmpeg、ffprobe 仍由系统提供。 |
| --stage media | 混音处理、带 libass 的备用编码器、Edge TTS、豆包 HTTP 客户端、Hugging Face 客户端。适合已有分轨、无对白片或纯试音。 |
| --stage prepare | media 加本地分轨和转写依赖，CPU 推理。 |
| --stage full | prepare 加 yt-dlp。 |
| --models | 分轨/转写权重的查询和缺失文件下载。 |
| --pitch-tools | 附加可选的 Praat 调音和基频测量。 |

PyTorch 默认选择已验证过的 2.10.0 与同版本 torchaudio，Linux/Windows 使用 CPU 软件包源，macOS 使用普通包索引。若当前系统不支持该组合，按 [PyTorch 官方兼容版本](https://pytorch.org/get-started/previous-versions/) 选择可用的成对版本，可传 `--torch-version`。Demucs 和 faster-whisper 使用实际验证过的主版本。需要联网安装时检查磁盘空间，首次模型与依赖可能占用数 GB。

安装后，复制脚本输出的 PYTHON_PATH 到 RUN_PY。在 macOS/Linux、Windows 上，新虚拟环境的解释器通常分别位于：

```sh
RUN_PY="$P/.narration-venv/bin/python"
```

PowerShell 对应设置为：

```powershell
$RUN_PY = Join-Path $P '.narration-venv\Scripts\python.exe'
& $RUN_PY -B (Join-Path $S 'runtime_tools.py') --stage draft
```

如果 Edge 必须独立安装，则用兼容解释器路径设置 EDGE_TTS_PYTHON，或在 voices.py/openings.py 命令上传 `--edge-python`。主环境已经安装 Edge 时通常可以直接运行。运行检查会确认该客户端支持 WordBoundary。先完成这一步，再生成三版片头。

环境检查支持按阶段返回错误码：

```sh
"$RUN_PY" -B "$S/runtime_tools.py" --stage prepare
"$RUN_PY" -B "$S/runtime_tools.py" --stage draft
"$RUN_PY" -B "$S/runtime_tools.py" --stage final
```

只检查本次所需的阶段。prepare 初检要求默认模型缓存，如果已经手动提供兼容模型路径，则直接按对应参数运行。draft 初检包含 Edge 客户端和硬字幕编码器，final 检查本地依赖、编码器和 HTTP 客户端，真正的火山凭据及授权在在线精修时确认。各项通过后仍须运行小样验证实际导入、推理、字幕字形和在线服务。

### 单独准备模型

如果环境已具备 Python 包，直接使用模型脚本即可。

```sh
"$RUN_PY" -B "$S/fetch_models.py"
"$RUN_PY" -B "$S/fetch_models.py" --download
```

第一条只检查现有完整模型，第二条会在缺失时联网获取。下载使用公共的 [adefossez/HTDemucs](https://huggingface.co/adefossez/HTDemucs/tree/main) safetensors 权重和 [Systran/faster-whisper-medium](https://huggingface.co/Systran/faster-whisper-medium/tree/main) 模型文件。只获取运行所需的文件，复用 HF_HUB_CACHE 等缓存路径。模型快照及显式模型路径需要各自保持完整。也可从合法已有的模型目录使用 `prepare.py --demucs ... --whisper ...`。模型文件不会随技能包分发。

### 先验证字幕压制

系统 ffmpeg 有时能编码视频，但缺少 libass、libx264。runtime_tools 会实际查询编码器和筛选器，发现缺项就依次尝试 imageio-ffmpeg 和 static-ffmpeg 兼容版本。若自备含相关能力的二进制，指定 `ZH_DOC_FFMPEG` 或对 check/render/openings/compare 统一传 `--ffmpeg`。需要字幕字体，请准备简体中文字库（例如 Noto Sans CJK SC、思源黑体），设置 `ZH_DOC_FONT` 或 `--font` 并检查出片字形。音频预检无需 libass。

## 3. 原片分析与建立工程

确认 SRC 指向真实的本地文件，W 指向尚未使用的制作目录。以下以素材前 60 秒作示范，实际秒数不能超出视频长度。用户要求固定时长时使用该范围。未指定制作范围且素材不长时可以使用整片。遇到超长素材评估内存和所需时长，必要时先建立自然章节和建议试剪区间。

```sh
W="$P/制作"
"$RUN_PY" -B "$S/review_source.py" "$SRC" "$P/原片抽帧" --interval 10
"$RUN_PY" -B "$S/prepare.py" "$SRC" "$W" --start 0 --seconds 60 --language auto
```

第一条在独立目录输出 JPG 和 frames.json，能在未装语音模型时执行。要仔细观察镜头切口、指向或屏幕字样，可用 `--at 0.5 2.5 6.2` 指定帧位置。也可传剪辑后的 W 作为 source，索引会保留成片秒与对应原片秒，便于按画面写稿。

使用当前环境的图片、视频或音频查看能力审查抽帧和音轨。批量抽帧（例如长片每章 15–30 帧）建议委托只读子代理返回文本镜头表（亮点、广告/水时长删减点、硬字幕/新闻条避让时间戳），避免大量图片占用主会话上下文。如果没有视频理解工具，用抽帧配合 `识别.txt`、`识别.jsonl` 和随片字幕核对场景。不能听见音频时，根据可用转写处理文本并标明声学判断未验证。抽帧和转写均无真实证据时，不杜撰视觉细节或人物情绪。

正常 prepare 生成 source.json、原轨、两条分轨、识别.txt 和带单词时间的识别.jsonl。再次执行相同命令会复用结果；改变识别语言、提示词或加 `--refresh-asr` 会重做识别而复用完整分轨。源文件被替换、制作范围改变时另建目录。模型未准备齐全时可以先用抽帧和已有字幕开展脚本改写，完成分轨后再正式混音。

若确认该段完全没有原对白（例如只有环境声或本身没有音轨），可显式加 `--ambient-only`。它保留真实环境音或静音并生成可用于后续混音的分轨占位，不需要 HTDemucs 和 Whisper。只有经过核对的无对白素材才适用。原片明明有对白但分轨失败时，应处理缺失的模型、依赖或有效音轨，避免把原语言全音量混入新旁白。

标准脚本针对横屏普通 SDR、可正常解码的常见视频。对于可变帧率导致剪辑表校验失败的横屏 SDR，可以单独准备一份恒定帧率的制作素材，使用用户指定或实际原帧率，例如 30 fps。在获得明确需要后运行下例，保留原始文件：

```sh
ffmpeg -nostdin -n -i "$SRC" -map 0:v:0 -map 0:a:0 -vf "fps=30,format=yuv420p" \
  -c:v libx264 -preset fast -crf 18 -c:a aac -b:a 256k "$P/恒定帧率素材.mp4"
```

检查帧率、时长和音画同步后，将 SRC 改为新素材。竖屏排版、HDR 色彩及特殊音轨的转换需单独检查，避免自动裁掉关键画面或破坏色彩。长视频的分轨和渲染会保留整段音频数组。16 GB 内存设备可先用约 5–10 分钟自然情节段试跑，实际按资源使用调整。分工程时记录全局秒数、衔接和同一旁白参数，当前没有自动多工程合并、全局字幕重排及跨章无淡出接口，需按[分段手册](production.md#章节只管审稿)处理。

## 4. 写稿、三版片头和选择

先决定是否重排画面。需要删去冗余段落时，按[重排镜头](production.md#重排镜头)写 cuts.json，调用 recut.py 生成新工程，再将 W 更新为这个新目录。原片抽帧和成片时间用 frames.json 对照。

创建 `$W/片头` 目录。把三个有实质不同的时间稿分别写成 A.txt、B.txt、C.txt，共用自然切点 T。把 T 之后的正文写入 W/译稿.txt。每个时间稿行包含成片起点、终点、角色主、正文，用半角 | 分字幕意群。按[中文改写指南](editorial.md)写作和审稿。先准备对应音色设置，使用已验证的 Edge 客户端，再执行：

```sh
T=12
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T"
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --send
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --render
```

T 由实际素材确定，下文不要跨过这个时间。输出位于 W/片头/试看，提供三条独立视频和连看文件。如果硬字幕工具暂不可用但 Edge 录音及分轨已经完成，可将最后一个命令换成 `--audio-only`，先提供 W/片头/试听 中的三条音频及字幕，再补齐视频。用户选定 B 时将 B 合入（换成实际选项）：

```sh
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --select B
```

确认 W/译稿.txt 包含选定片头及剩余正文。定义从 0 秒开始的 chapters.json。如用户授权自行选择片头，按镜头证据和叙事自然度选定。若用户要求直接完成精修，并未指定新音色，则使用默认音色，不强制重复全部测试。

## 5. 免费粗版、反馈与精修

先预估和检查稿件，然后送免费 Edge 合成，避免在依赖不全或稿件有误时提前发送。

```sh
"$RUN_PY" -B "$S/check.py" "$W" --stage draft
"$RUN_PY" -B "$S/voices.py" "$W"
"$RUN_PY" -B "$S/voices.py" "$W" --send
"$RUN_PY" -B "$S/check.py" "$W" --ready
"$RUN_PY" -B "$S/render.py" "$W"
```

粗版视频位于 W/粗版/交付/中文粗版.mp4，配套稿件与 SRT 在同一目录。若需修改，只改对应稿件和配置。再次预估时缓存命中会显示新增请求数量。压制环境不全时，`check.py --audio-only` 与 `render.py --audio-only` 可独立检查或输出混音、时间稿和字幕，正常硬字幕视频仍待工具到位。Edge 连接故障可有限重试并复用缓存，不自动使用付费语音。客户没有要求变更时，可参考[音色指南](voice-tuning.md)的默认设置。

精修必须已有用户本次授权。取得火山引擎豆包语音 3.0 服务的可用 API key 时，优先由宿主安全注入 VOLCENGINE_TTS_API_KEY，或提供工程外的受保护 .env 文件。文件中只需要相应变量名与凭据，勿把密钥放进示例、版本快照、聊天展示或技能包。先预估计费字符与费用。下面第二个命令仅在用户已授权且设好实际凭据时执行。

```sh
"$RUN_PY" -B "$S/voices.py" "$W" --stage final
"$RUN_PY" -B "$S/voices.py" "$W" --stage final --approved --send
"$RUN_PY" -B "$S/check.py" "$W" --stage final --ready
"$RUN_PY" -B "$S/render.py" "$W" --stage final --audio-only
"$RUN_PY" -B "$S/render.py" "$W" --stage final
```

先抽听音频预检再正式渲染，尤其核对专名、多音字、语气和字幕。如果需要调音或再合成，只重配发生改变的短句，并保留采用及未采用的回执。无付费权限或缺失凭据时交付当前已验收的粗版和稿件，并说明精修所缺条件。

## 6. 验收、交付与恢复

查看对应阶段交付目录的技术检查.json、中文讲述稿、SRT 和分章讲述稿，并核对实际成片。精修成片 W/交付/中文讲述版.mp4。费用需以真实回执和当前官方单价估算、回读实际输出；试音目录未渲染时可以使用 costs.py --receipts-only 统计已完成的回执。当前单价从[火山引擎价格页](https://docs.volcengine.com/docs/doubao-voice/billing-instructions?lang=zh)核实，按制作手册执行。

若某阶段失败，先保留已下载文件、已合成语音和已有交付，定位依赖、源片、时间线、字时间戳或网络具体错误。重新启动前查看源片、工作目录、当前脚本及切点选择，尽量复用之前的计算和回执。指定不兼容的 FFmpeg 时先修复环境。在没有已验收的视频或真实服务回执时，不能声称成片已完成或产生了确定费用。

移交其他 Agent 时提供技能包、允许访问的素材、当前工作目录和已作出的选择。完整恢复需要 source.json、剪辑表、分轨、识别、稿件、语音缓存、配置、制作快照和已选片头记录；按需交接。跨机器绝对路径变化时核对同一源片，重新建立工作目录，复用可核实的缓存，勿仅修改文件时间戳。分发 Skill 时只需技能目录内的文件即可。
