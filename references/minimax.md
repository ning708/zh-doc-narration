# MiniMax 复刻音色可选通道

当用户已有已激活的 MiniMax 复刻音色（国内站 `https://api.minimaxi.com/v1/t2a_v2`）时，可直接用 `scripts/minimax_tts.py` 替代或补充 Edge / 豆包流程。

## 鉴权与安全

- 只从环境变量 `MINIMAX_API_KEY` 或工程外受保护的 `.env` 文件（默认 `~/.config/minimax.env`，权限 `600`）读取密钥。
- 不要在脚本、文档、日志或聊天回复中打印密钥。
- 已激活音色直接传 `--voice-id`，**不要重新复刻**，不要调用删除接口。

## 先离线估算，再授权合成

```sh
# 1. 离线检查字密度、超长字幕并预估费用（零 API 调用）
"$RUN_PY" -B "$S/minimax_tts.py" "$W" --voice-id "<VOICE_ID>" --model speech-2.6-hd

# 2. 用户确认报价后执行在线合成与压制
"$RUN_PY" -B "$S/minimax_tts.py" "$W" --voice-id "<VOICE_ID>" --model speech-2.6-hd --approved --send
```

## 实战优化要点

- **智能初始 `speed`**：按 `billed_chars * 0.108 + 0.35`（`speed=1.0` 经验时长）动态预估初始语速，可将超窗重跑率从 ~45% 压降到 ~12%。
- **计费参考**：HD 系列（如 `speech-2.6-hd`）约 **3.50 元/万字符**，Turbo 系列约 **2.00 元/万字符**（1 汉字 = 2 计费字符，标点 = 1 字符；实际以接口 `usage_characters` 和平台账单为准）。
- **限流退避**：遇 `status_code=1002`（RPM 限流）自动等待 12 秒重试，失败请求不计费。
- **缓存复用**：按 `model|voice_id|speed|text` SHA256 缓存在 `<work>/minimax/_cache/`；跨目录复用时可传 `--cache-dir`。
- **推荐混音电平（纪录片临场感）**：无旁白段 `--bg-base-db -0.5`，有旁白闪避段 `--bg-duck-db -9.5`。
- **先精剪再配音**：长视频务必先剔除赞助广告、频道自推、无关混剪并运行 `recut.py`，再编写新时间轴 `译稿.txt` 调用合成。
