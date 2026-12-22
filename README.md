# zh-doc-narration · 纪录片中文讲述

面向 Codex 与其他支持 Agent Skills 的自动化 Agent，将外语纪录片、实地探访、旅行视频和访谈素材制作成自然、沉浸的中文第三人称讲述视频。

从用户选定的视频链接或本地原片开始，Skill 提供高速下载、镜头分析、人声分离、语音识别、本地化改写、精简剪辑、三版片头、免费配音粗版、豆包精修、音色调试、字幕混音、质量检查和费用核算的一整套工作流程。

**新 Agent 从 [SKILL.md](SKILL.md) 开始阅读，再按 [首次使用操作手册](references/first-run.md) 执行。** 所有脚本和文档均在本仓库内，示例使用独立虚构情境，无需历史作品、参考音频或上下文。

## 目录

- [主要功能](#主要功能)
- [安装方式](#安装方式)
- [环境与依赖](#环境与依赖)
- [快速使用与 Agent 指令](#快速使用与-agent-指令)
- [完整制作流程](#完整制作流程)
- [默认音色和后期参数](#默认音色和后期参数)
- [工程结构与交付文件](#工程结构与交付文件)
- [常见问题与适用范围](#常见问题与适用范围)
- [文档索引](#文档索引)

## 主要功能

| 功能 | 实现方式 |
|---|---|
| 原片高速下载 | yt-dlp + aria2c，默认 16 路连接，DASH/HLS 16 路分片并发，优先 1080p，断点续传、原码流合并及校验 |
| 镜头与时间线分析 | FFmpeg 自动抽帧，记录成片秒数与对应的原片秒数 |
| 人声分离和识别 | HTDemucs 分离原声和音乐环境，faster-whisper 本地识别并保留时间戳 |
| 中文本地化 | 按镜头组织第三人称叙述，保留真实信息、观点归属、伏笔与现场细节 |
| 精简剪辑 | 尽早进入行动，删减重复背景与故事，通过剪辑表同步画面和音轨 |
| 三版片头 | A 悬念、B 画面细节、C 人物故事，输出独立视频及连看视频 |
| 免费粗版 | Edge TTS 云扬在线试配，支持局部重配与审稿 |
| 付费精修 | 豆包 Seed TTS 3.0 渊博小叔，依据字密度调速，使用实际录音对齐字幕 |
| 音色调试 | 同稿等响度比较，基频、共振峰、EQ 和动态处理 |
| 视频交付 | H.264、AAC 立体声、中文字幕、章节和技术检查报告 |
| 版本与费用 | 保留原片、配置、历史成品及回执，缓存合成结果，按请求编号去重统计 |

主要媒体处理脚本在本机运行。视频分析、文案创作、情节取舍、片头选择和听审由 Agent 根据当前素材完成。脚本负责可重复的下载、音视频处理、时间线和交付工作。

## 安装方式

### 方式一：作为 Codex Skill 安装

当前仓库为私有仓库，请使用拥有仓库读取权限的 GitHub 账号。已配置 GitHub CLI 登录后，在支持 POSIX shell 的终端中执行：

```bash
SKILL_DIR="$HOME/.agents/skills/zh-doc-narration"
mkdir -p "$(dirname "$SKILL_DIR")"
gh repo clone ning708/zh-doc-narration "$SKILL_DIR"
```

也可以使用已配置 GitHub 认证的 Git：

```bash
git clone https://github.com/ning708/zh-doc-narration.git "$SKILL_DIR"
```

希望只在某一个项目中启用时，将 SKILL_DIR 设置为该项目下的 `.agents/skills/zh-doc-narration`。使用自定义技能目录或旧版客户端时，以宿主实际扫描的 Skill 目录为准，例如某些环境使用 `~/.codex/skills/`。安装后开启新会话，使用 `$zh-doc-narration` 调用。有关安装位置的信息见 [Codex Skills 文档](https://developers.openai.com/codex/skills)。

已安装的 Git 工作副本可用以下命令更新，先检查并保留自行修改的文件：

```bash
git -C "$SKILL_DIR" status --short
git -C "$SKILL_DIR" pull --ff-only
```

### 方式二：交给其他 Agent

下载或克隆完整仓库，保留以下结构：

```text
zh-doc-narration/
├── SKILL.md
├── README.md
├── agents/
├── references/
└── scripts/
```

- 支持 Agent Skills 的宿主可以把整个目录放入其技能目录。Claude Code 等宿主的路径请参照各自的安装说明。
- 通用 Agent 可以直接读取 `SKILL.md`，并从同一目录读取相应参考文档、执行脚本。
- 如果宿主只有对话能力，仍可按指南完成改写、片头方案和剪辑表。制作真实音视频需要可执行命令、读写文件、访问媒体及在线合成服务的运行环境。

仓库阅读权限需由所有者提供。GitHub 私有仓库的认证方式见 [GitHub 仓库克隆指南](https://docs.github.com/en/repositories/creating-and-managing-repositories/cloning-a-repository)。

## 环境与依赖

### 基础工具

| 类型 | 依赖 | 用途 |
|---|---|---|
| 通用 | Python 3.10+（新环境推荐 3.11 或 3.12）、Git | 安装、运行脚本 |
| 下载 | yt-dlp、aria2c | 下载原片 |
| 媒体 | FFmpeg、ffprobe、支持 libass 和 libx264 的编码器 | 分轨、抽帧、压制、字幕及验收 |
| 本地模型 | PyTorch、同版本 torchaudio、Demucs、safetensors、faster-whisper | 分轨、识别 |
| 混音 | NumPy、SciPy、soundfile、soxr | 人声调音、响度、混音 |
| 备用编码器 | imageio-ffmpeg | 系统 FFmpeg 缺少必要能力时选用 |
| 语音 | edge-tts、requests | 免费粗版与豆包 3.0 精修 |
| 模型下载 | huggingface-hub | 获取缺失的模型权重 |
| 可选调音 | praat-parselmouth | 基频测量及共振峰试验 |
| 字幕 | 可用的简体中文字体，例如 Noto Sans CJK SC、思源黑体 | 正确渲染中文硬字幕 |

macOS 使用 Homebrew 的安装示例：

```bash
brew install yt-dlp aria2 ffmpeg
```

Debian/Ubuntu 可先使用系统包管理器安装 aria2、FFmpeg 和中文字体，例如：

```bash
sudo apt-get install aria2 ffmpeg fonts-noto-cjk
```

yt-dlp 也可由下文中的下载阶段安装。Windows 使用对应的官方工具发行版，并将可执行文件路径加入 PATH。实际系统工具版本及包名以当前环境为准。脚本默认 CPU 推理，无需独立 GPU。首次安装软件和模型可能占用数 GB 磁盘空间。16 GB 内存机器建议先用自然情节段验证资源占用。

### 创建独立工程和 Python 环境

以下命令在同一个终端中依次执行。SKILL_DIR 指向已安装或克隆的技能根目录，P 是实际的工作目录，S 指向脚本目录。

```bash
S="$SKILL_DIR/scripts"
P="$PWD/video-work"
RUN_PY="$(python3 -c 'import sys; print(sys.executable)')"
mkdir -p "$P"
"$RUN_PY" -B "$S/runtime_tools.py"
```

如果用户已经选定视频链接，**先检查下载依赖并尽快下载原片**。不必等待 PyTorch 或模型权重安装。缺少 yt-dlp 时，可以先创建最小环境：

```bash
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage download
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage download --apply
RUN_PY="$P/.narration-venv/bin/python"
```

原片下载后，按需准备其余 Python 依赖。已有兼容环境时直接复用。setup_env.py 默认显示安装计划，显式加 `--apply` 才创建环境并联网安装。可以复用之前创建的虚拟环境。

```bash
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage full --models
"$RUN_PY" -B "$S/setup_env.py" "$P/.narration-venv" --stage full --models --apply
RUN_PY="$P/.narration-venv/bin/python"
```

不同安装阶段的用途：

| 安装选项 | 准备内容 |
|---|---|
| `--stage download` | 仅安装 Python 版 yt-dlp |
| `--stage media` | 混音、压制、Edge 和 HTTP 客户端 |
| `--stage prepare` | media 加分轨、识别和模型依赖 |
| `--stage full` | prepare 加 yt-dlp |
| `--models` | 获取缺少的公开模型权重 |
| `--pitch-tools` | 附加可选的 Praat 调音依赖 |

系统安装了多个 Python 时，以安装工具打印的 PYTHON_PATH 为准。macOS/Linux 的虚拟环境解释器通常在 `bin/python`，Windows 为 `Scripts\python.exe`。PowerShell 可使用如下方式设置路径：

```powershell
$RUN_PY = Join-Path $P ".narration-venv\Scripts\python.exe"
& $RUN_PY -B (Join-Path $S "runtime_tools.py") --stage draft
```

### 模型和分阶段检查

首次安装约需 1.6 GB 的公开模型权重，模型名称如下：

- HTDemucs，adefossez/HTDemucs 的 `955717e8.safetensors`
- faster-whisper-medium，Systran/faster-whisper-medium 的完整本地快照

```bash
"$RUN_PY" -B "$S/fetch_models.py"
# 仅在需要获取缺失模型时执行
"$RUN_PY" -B "$S/fetch_models.py" --download

"$RUN_PY" -B "$S/runtime_tools.py" --stage download
"$RUN_PY" -B "$S/runtime_tools.py" --stage prepare
"$RUN_PY" -B "$S/runtime_tools.py" --stage draft
"$RUN_PY" -B "$S/runtime_tools.py" --stage final
```

按实际任务运行对应阶段检查。脚本能检查本地模型缓存、工具是否可定位、Edge 是否支持字词边界以及编码器能力。模型可以预先下载或通过 HF_HUB_CACHE 配置独立缓存目录。需要使用已有权重时可通过 prepare.py 的 `--demucs` 与 `--whisper` 指定实际路径。详见 [首次使用指南](references/first-run.md)。

粗版使用在线 Edge TTS，无需火山引擎密钥。豆包 3.0 精修需要用户授权及有效 API Key，通过安全环境变量 `VOLCENGINE_TTS_API_KEY` 或受保护的 .env 文件提供。用户确认精修前可以完成下载、识别、三版片头和免费粗版。语音接口接收待朗读中文稿和发音参数，原始视频、参考音频及后期混音留在本地。

## 快速使用与 Agent 指令

可以直接把下面的请求发给已经安装 Skill 的 Agent，替换实际视频链接、路径和范围。

**从视频链接制作粗版**

> 使用 $zh-doc-narration 处理我选定的视频：〈视频链接〉。先高速下载整条源视频，制作其中前五分钟的中文讲述版。按情节精简冗余铺垫，给我三版片头和连看视频供选择。片头确认后用 Edge 云扬做完整粗版和中文字幕，我确认内容后再精修。

**处理已有本地素材**

> 使用 $zh-doc-narration 处理当前目录中的〈文件名〉。按故事推进重新组织中文讲述，允许精简重复段落，保留真实现场声和关键信息，先出 Edge 粗版供我审稿。

**定稿后精修**

> 使用 $zh-doc-narration 将我确认的粗版做成豆包 3.0 渊博小叔精修版。我授权本轮付费配音。沿用已选片头和剪辑时间线，核对读音、字幕与音画同步，交付成片和费用明细。

**测试音色**

> 使用 $zh-doc-narration 对我提供的短稿和参考声进行音色试音。先生成小样并做等响度对比，推荐最自然、最接近所需磁性和沉浸感的参数。

## 完整制作流程

```mermaid
flowchart TD
    A[已选定视频链接或本地原片] --> B[高速下载或核对已有原片]
    B --> C[抽帧、人声分离、语音识别]
    C --> D[情节划分、中文改写、剪辑表]
    D --> E[三版 Edge 片头]
    E --> F[用户选择或授权 Agent 自行选择]
    F --> G[Edge 全片粗版]
    G --> H[审稿与局部修改]
    H --> G
    H --> I{确认内容并授权精修}
    I -->|是| J[豆包渊博小叔精修]
    I -->|仅需粗版| L[交付已验收粗版]
    J --> K[音频预检、字幕混音和质量验收]
    K --> M[精修成片、稿件和费用明细]
```

以下为手动执行的主要命令。Agent 可以据此自动串联，但每个视频的剧情、文案及剪辑决策仍应依据实际素材。

### 1. 下载并确认原片

将 URL 设置为本次选定视频的真实链接，运行：

```bash
"$RUN_PY" -B "$S/download_source.py" "$URL" "$P/原片"
```

默认使用 aria2c 对 HTTP/HTTPS 文件分段下载，DASH/HLS 使用 yt-dlp 原生分片并发。完整媒体优先无损合并为 MP4，也支持兼容的其他容器。支持重试、断点和校验。

读取脚本打印的 `SOURCE_PATH=`，将 SRC 设置为其后的完整文件路径。若用户已提供本地视频，直接让 SRC 指向该文件。默认保留完整原片，后续制作时再截取指定片段。需要 4K 可传 `--height 2160`。详见 [高速下载指南](references/download.md)。

### 2. 原片抽帧、分轨和识别

下例使用视频前 60 秒。将 START 与 LENGTH 改为用户要求及素材实际允许的范围。选择新的 W 目录，准备脚本会建立工程。

```bash
W="$P/制作"
START=0
LENGTH=60
END=$("$RUN_PY" -c 'import sys; print(float(sys.argv[1]) + float(sys.argv[2]))' "$START" "$LENGTH")

"$RUN_PY" -B "$S/review_source.py" "$SRC" "$P/原片抽帧" --start "$START" --end "$END" --interval 5
"$RUN_PY" -B "$S/prepare.py" "$SRC" "$W" --start "$START" --seconds "$LENGTH" --language auto
```

抽帧图片和 frames.json 帮助 Agent 定位镜头，识别结果保存在识别.txt 与识别.jsonl。原声人声.wav 与音乐环境.wav 分别保存分离的人声及背景。

如果确认素材完全没有对白，可使用 `--ambient-only` 保留环境声或静音，跳过模型推理。普通有对白素材需要正常分轨及识别。原片路径和选定秒数记录在 source.json，勿把不同素材写进同一工程。

### 3. 情节划分、重排与中文改写

Agent 先理解镜头、原声与字幕，确定叙事核心和完整情节，记录关键数字、地名、人物关系与需要保留的事实限定。旅行探访类优先让观众尽早进入行动，背景信息跟随场景展开。重复故事集中讲述，在画面和声音上共同精简。

确需剪辑时，在项目目录写 cuts.json。以下 JSON 假设已经准备了至少 60 秒的连续素材，仅示例格式：

```json
{
  "video": [[0, 12], [20, 60]],
  "fade": 0.12
}
```

```bash
"$RUN_PY" -B "$S/recut.py" "$W" "$P/cuts.json" "$P/精简版"
W="$P/精简版"
```

重排后继续按新的成片时间写稿，可用 review_source.py 对 W 抽帧并读取对应原片时间。

在 W 下建立 UTF-8 的译稿.txt。每行依次填写**成片起点秒、结束秒、角色主、朗读正文**，用半角竖线分隔字幕意群。以下仅为虚构示范：

```text
0.15 5.50 主 明知道船漏水，|师傅怎么还把它往水里推？
5.75 11.50 主 看舱底这几颗水珠。|哪儿渗水，就先查哪儿。
12.00 17.50 主 他拿粉笔圈了个记号。|接下来，再看看这条板缝。
```

可选 chapters.json 用于按故事章节导航，每项包含成片起点和标题。章节由实际情节决定，首章从 0 开始。

```json
[[0, "试水"], [12, "寻找漏点"], [36, "修补"]]
```

详见 [中文改写和精简剪辑指南](references/editorial.md) 与 [本地制作手册](references/production.md)。

### 4. 三版片头

默认每部新视频制作三版独立切入方式：

| 版本 | 切入方式 |
|---|---|
| A | 具体悬念，让观众愿意继续看答案 |
| B | 让镜头中的细节、动作或变化先引出故事 |
| C | 从人物要完成的事、遇到的阻碍或真实经历开始 |

三版在同一时间窗口内制作，探访片可先考虑 10–15 秒。Agent 为实际素材写三份带时间稿 A.txt、B.txt、C.txt，保存在 `$W/片头/`，并把切点 T 之后的正文写入译稿.txt。

```bash
T=12
"$RUN_PY" -B "$S/runtime_tools.py" --stage draft
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T"
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --send
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --render
```

交付位于 `$W/片头/试看/`，包括 A、B、C 三条视频和三版片头连看.mp4。用户选定后，将实际选择合入正文，例如 B：

```bash
"$RUN_PY" -B "$S/openings.py" "$W" --seconds "$T" --select B
```

选定记录保存至片头/选定.json。需要先试听声音时可用 `--audio-only` 输出三条音频及字幕。已经确定过片头的同一作品在修句或精修时沿用选择。

### 5. Edge 免费粗版与审稿

确认完整中文稿、剪辑表和章节双向对应，再执行：

```bash
"$RUN_PY" -B "$S/check.py" "$W" --stage draft
"$RUN_PY" -B "$S/voices.py" "$W"
"$RUN_PY" -B "$S/voices.py" "$W" --send
"$RUN_PY" -B "$S/check.py" "$W" --ready
"$RUN_PY" -B "$S/render.py" "$W"
```

默认音色为云扬。产物在 `$W/粗版/交付/`。审稿时优先检查中文本地化程度、铺垫是否拖沓、音画一致性以及信息重复。修改译稿或字幕后再次执行，已有且请求参数相同的录音会自动复用。Edge 暂时不可用时，保留缓存并检查客户端和网络。

### 6. 豆包 TTS 3.0 精修

用户确认粗版内容并授权付费精修后，先预估增量字符和费用，再合成需要的新语音。默认音色为渊博小叔，单句语速根据字符密度调整。通过当前运行环境提供真实的 VOLCENGINE_TTS_API_KEY。

```bash
# 离线预估
"$RUN_PY" -B "$S/voices.py" "$W" --stage final

# 以下命令仅在已获得用户本次付费授权且提供真实凭据后执行
"$RUN_PY" -B "$S/voices.py" "$W" --stage final --approved --send
"$RUN_PY" -B "$S/check.py" "$W" --stage final --ready
"$RUN_PY" -B "$S/render.py" "$W" --stage final --audio-only
```

可通过 `--env` 指定受保护的 .env 文件，或通过 `--max-chars` 设置本轮预计合成字符的上限。音频预检完成后检查读音、语调、停顿、背景声、响度以及字幕对齐，尤其注意数字、专名和多音字。

```bash
"$RUN_PY" -B "$S/render.py" "$W" --stage final
```

精修成片位于 `$W/交付/中文讲述版.mp4`。使用同一时间线重做字幕和混音，沿用已选片头及剪辑点。

### 7. 质量验收、费用和对照

检查技术检查.json 中的视频编码、尺寸、帧率、时长、音频规格、字幕数量、章节、响度和解码结果。实际查看片头、中间、关键剪辑点与片尾，确认所有字幕正常显示、画面与旁白相符。调用对应阶段的音频预检可以单独复核声音和节奏。

获得服务当前每万计费字符价格后，将 RATE 设置为该实际数值，进行费用统计：

```bash
"$RUN_PY" -B "$S/costs.py" "本版=$W" --price "$RATE" --csv "$P/费用明细.csv"
```

试音尚未渲染时可增加 `--receipts-only`。统计依据服务实际合成回执，区分采用、未采用和重复引用，并给出估算人民币费用。单价以[火山引擎官方计费文档](https://docs.volcengine.com/docs/doubao-voice/billing-instructions?lang=zh)为准，实际账户账单可能包含预付费包、优惠或免费额度。

粗版和精修共用时间线时，可制作指定范围的对照视频：

```bash
"$RUN_PY" -B "$S/compare.py" \
  "$W/粗版/交付/中文粗版.mp4" "$W/交付/中文讲述版.mp4" \
  "$P/新旧对比.mp4" --span 开场 0 11.5
```

若两个版本曾经改变剪辑点，使用 `--pair` 分别指定旧版和新版的起止。本地交付文件见下文。

## 默认音色和后期参数

| 项目 | 免费粗版 | 精修版 |
|---|---|---|
| 合成服务 | Edge TTS | 豆包 Seed TTS 3.0 |
| 默认音色 | 云扬 | 渊博小叔 |
| 音色 ID | `zh-CN-YunyangNeural` | `multi_male_yuanboxiaoshu_v3_uranus_bigtts` |
| 语速 | 默认 +0%，审稿时可调整 | 基准 0.96，按句长和字符密度约 0.91–1.05 |
| 音调 | +0Hz | 0 |
| 高保真 | 客户端默认 | 开启 |

在工程目录创建可选配置文件，用于覆盖默认设置。

`edge.json` 示例如下：

```json
{"voice":"zh-CN-YunyangNeural","rate":"-8%","pitch":"+0Hz"}
```

`voice.json` 示例如下：

```json
{
  "voice": "multi_male_yuanboxiaoshu_v3_uranus_bigtts",
  "pitch": 0,
  "fidelity_boost": true,
  "overrides": {"6.00": {"speed": 0.94}}
}
```

overrides 的键为对应单句的成片起始秒，保留两位小数。可选的 mix.json 调整正式渲染的高通、EQ、压缩和人声电平。以下是当前标准生产设置：

```json
{
  "highpass_hz": 57,
  "eq": [[142, 0.85, 0.88], [330, -1.1, 0.9], [3150, 1.1, 0.92]],
  "compression_max_db": 5,
  "voice_level_db": -19.45
}
```

这一套处理兼顾声音厚度、字头清晰度和动态，成片参考响度约 −16 LUFS，真峰值低于 −1 dBTP，实际结果由技术检查报告记录。

要局部试音或比较不同音色，可通过 voice_tune.py 将候选与参考音频做等响度匹配，生成测量报告。例如将 CANDIDATE 与 REFERENCE 分别设为本次试音和参考干音的文件路径后执行：

```bash
"$RUN_PY" -B "$S/voice_tune.py" "$P/试听对照" \
  --candidate narrator="$CANDIDATE" --reference "$REFERENCE"
```

没有参考音频时可省略 --reference。可选安装 Praat 后还能比较基频、独立音高与共振峰调整。历史试音经验、不同音色特点、语速和音高试验、同稿等响度对比方法及后期参数详见 [完整音色调试指南](references/voice-tuning.md)。

## 工程结构与交付文件

一个典型的工程结构如下。选用重排、音频预检等功能时会生成相应文件。制作目录与 Skill 安装目录应分开。

```text
video-work/
├── 原片/
│   ├── <视频ID及格式>.mp4
│   └── <视频文件>.download.json
├── 原片抽帧/
│   └── frames.json
├── 制作/（或精简版/）
│   ├── source.json
│   ├── cuts.json                     # 有重排时
│   ├── 原声人声.wav
│   ├── 音乐环境.wav
│   ├── 识别.txt
│   ├── 识别.jsonl
│   ├── 译稿.txt
│   ├── chapters.json
│   ├── edge.json / voice.json / mix.json
│   ├── 片头/
│   │   ├── A.txt / B.txt / C.txt
│   │   ├── 选定.json
│   │   └── 试看/三版片头连看.mp4
│   ├── 粗版/
│   │   ├── 干音/
│   │   ├── 制作快照/
│   │   └── 交付/
│   │       ├── 中文粗版.mp4
│   │       ├── 中文字幕.srt
│   │       ├── 讲述稿.txt
│   │       └── 技术检查.json
│   ├── 干音/                          # 豆包精修录音及回执
│   ├── 音频预检/
│   ├── 制作快照/
│   ├── 历史版本/
│   └── 交付/
│       ├── 中文讲述版.mp4
│       ├── 中文字幕.srt
│       ├── 中文混音.m4a
│       ├── 中文人声.wav
│       ├── 讲述稿.txt
│       ├── 分章讲述稿.txt             # 配置章节时
│       └── 技术检查.json
└── 费用明细.csv
```

保留相应阶段的制作快照、剪辑表、语音缓存和回执，便于日后恢复已确认的版本。各阶段重新渲染时，已完成的旧交付会归档到历史版本。合成请求未改变时可复用原录音，纯字幕分隔和显示文字调整也可复用语音。

## 常见问题与适用范围

| 情况 | 处理方式 |
|---|---|
| 下载变慢、断开或出现 429 | 保留已有分片，使用相同链接、目录和下载器恢复，必要时降低并发 |
| 找不到模型或分轨依赖 | 用 setup_env.py 准备 prepare 环境，再运行 fetch_models.py |
| 找不到 Edge 客户端或词时间戳 | 用 runtime_tools.py 检查实际 Python，指定 EDGE_TTS_PYTHON 或 --edge-python |
| FFmpeg 缺少 libass/libx264 | 安装兼容的 imageio-ffmpeg，或用 --ffmpeg / ZH_DOC_FFMPEG 指定正确的编码器 |
| 中文字体显示异常 | 安装合适的简体中文字体，通过 --font 或 ZH_DOC_FONT 指定并查看实际画面 |
| 某个旁白句子超出时间窗 | 优先缩掉冗余词句或借用合适空白，再做受控微调 |
| 多音字错误或字幕时间差 | 修正朗读稿后局部重录，或根据实际发音重新校时并保留原始回执 |
| 豆包请求中断，存在 .pending | 核对服务端请求状态和用量，避免重复提交不明状态的付费请求 |
| 新机器找不到历史素材绝对路径 | 核对真实源片，在新目录恢复对应时间线和可验证的录音缓存 |

当前流程适用于横屏、普通 SDR、可正常解码的常见纪录片素材，并以单个连续工程为主要交付单位。实际测试过 Apple Silicon macOS 的新建环境、HTTP/HLS 下载、Edge 合成、本地分轨识别、字幕压制、剪辑与费用去重。

Windows 和 Linux 提供配置说明，尚未进行完整实机回归。竖屏、HDR、可变帧率和多音轨素材需要根据输入调整画面及媒体配置。超长视频适合按完整情节分工程处理，目前跨工程自动拼接、全局字幕重排及中间段无淡出控制仍需要单独操作。豆包的真实精修已在作品制作中使用，后续请求仍取决于用户服务权限、凭据及当时服务状态。

本仓库提供可独立安装的技能说明、工具与示例。使用者需要自行提供获得相应使用权限的素材、运行环境以及在线服务所需的授权。

## 文档索引

| 文档 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | Agent 的入口、完整工作规则及流程 |
| [首次使用操作手册](references/first-run.md) | 从空环境开始准备依赖、模型、工程与交付 |
| [原片高速下载指南](references/download.md) | 并发参数、格式选择、下载验证及故障恢复 |
| [中文改写指南](references/editorial.md) | 自然口语文案、三版片头、精简剪辑与审稿 |
| [本地制作手册](references/production.md) | 脚本、时间线、字幕、混音、版本、费用与命令 |
| [音色调试指南](references/voice-tuning.md) | 音色选择、合成参数、等响度试听及后期调音 |

首次运行时建议依次阅读 SKILL.md、first-run.md，再根据任务按需读取对应专项手册。
