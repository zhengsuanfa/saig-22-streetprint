# 评委演示视频（逐题实机录屏 + 讲解配音）

九段视频：`00` 讲技术架构与前后端目录，`22-01` ～ `22-08` 各对应评委逐题实测一题（题面取自 `docs/fixtures/cases.json`）。
每段由三部分组成：标题卡（题面、预期、相关代码路径）、产品里的真实操作、评委专页「单题实测」的真实执行与判定。

## 一条命令

```bash
scripts/sp start          # 开发栈：前端 5122 · 后端 8122 · worker（视频录的就是它）
VIDEO_AI_PROJECT=prj_9464211543554ffc scripts/sp video   # 配音 → 录屏 → 合成，全部九段
scripts/sp video 03-05    # 只录某个脚本文件（参数原样传给 Playwright）；未设 VIDEO_AI_PROJECT 时跳过 22-01/22-02
```

输出在 `evidence/video/`：`<编号-题目>.mp4`（1600×900，H.264 + AAC，字幕烧录在画面下方 70 px 字幕条）、
同名 `.srt`，以及 `index.json`（时长、字节数、SHA-256、配音来源、录制时间、本次判定）。mp4 不入库，用同一命令可重新生成。

## 流程与文件

| 步骤 | 文件 | 说明 |
| --- | --- | --- |
| 讲解词 | `scripts/video/narration.json` | 每段视频分若干讲解段；改文字后重跑即可 |
| 配音 | `scripts/video/tts.py` | `--provider doubao`（豆包语音合成 `doubao-seed-tts-3.0`）或 `--provider say`（macOS 本机中文语音，免费）。按「文本 + 模型 + 音色 + 语速」缓存在 `var/video/tts-cache/`（不入库），重录视频不重复计费；`--probe 文本` 只发一次短句探测 |
| 录屏 | `frontend/playwright.video.config.ts`、`frontend/e2e-video/*.spec.ts` | 真实 Chrome 打开开发栈，经真实界面点击、输入、下载；CDP 截屏流按帧记录时间戳。每段操作至少停留到该段讲解说完 |
| 合成 | `scripts/video/mux.py` | 每段的画面与配音同时开始；配音更长时定格该段最后一帧；录制中标记的长等待（真实生成、导出）以「快进 ×N · 实际用时 M 秒」显示 |

录屏只加了一个视觉层：鼠标指针与点击波纹（`pointer-events: none`，不拦截任何操作）。卡片页（标题、架构图、目录树、ZIP 核验）
里的目录与测试数字在录制时从磁盘和 `evidence/test-report.md` 读取；ZIP 卡片的内容来自刚下载的文件和 `scripts/verify_package.py` 的实际输出。

## 各段内容与真实性

| 视频 | 会话 | 外部调用 | 说明 |
| --- | --- | --- | --- |
| 00 架构与目录 | 公开只读 | SAIG 模型列表 1 次（免费） | OpenAPI 文档、`/api/v1/ready` 实时结果、评委页「校验连通（免费）」 |
| 22-01 主题 | 设计师会话 | 无 | 新建「巴公房子」，本机程序生成三套（免费）；展示 SAIG 费用提示但不选用。再打开今天 REAL-02 已用 SAIG 真实生成的「咸安坊」项目（`scripts/video/with_viewer_token.py` 签发 30 分钟只在本机开发库有效的临时令牌，录完删除），查看三套 AI 方案与生成记录。最后在评委页单题实测（本机程序生成器，不调用 AI） |
| 22-02 换题 | 同一设计师会话 | 无 | 同一项目改为「黎黄陂路」，本机程序生成；历史版本切回巴公房子 |
| 22-03 ～ 22-05 尺寸 | 评委隔离演示（样本副本） | 无 | 印刷检查规格卡、校对视图、校对稿下载；评委页用 pypdf 独立读框 |
| 22-06 红线 | 评委隔离演示 | 无 | 清空一条来源证据 → 正式导出被拒并逐件列因 → 证据补回仍因原貌待审被拒 |
| 22-07 异常 | 评委隔离演示 | 无 | 宽 0、出血 −1 均被拒，原规格与规格历史不变 |
| 22-08 交付 | 评委隔离演示 | 无 | 演示操作员按流程填写原貌复核（**流程演示，不代表对真实建筑的正式复核**）→ 九件导出 → 下载 ZIP → 独立核验 → 一键重置本次演示 |

`VIDEO_SKIP_AI=1` 跳过 22-01/22-02（`scripts/sp video` 在未设 `VIDEO_AI_PROJECT` 时自动跳过）。

## 配音：豆包语音（AI 合成）

`tts.py --provider doubao` 读取 `.env`（git 忽略、不入库）里的变量。Key 从不打印，也不写进日志、字幕、`index.json` 或提交：

| 变量 | 说明 |
| --- | --- |
| `DOUBAO_TTS_API_KEY` | 火山引擎控制台的 API Key（请求头 `X-Api-Key`） |
| `DOUBAO_TTS_MODEL` | 默认 `doubao-seed-tts-3.0` |
| `DOUBAO_TTS_VOICE` | 默认 `multi_female_kefunvsheng_v3_uranus_bigtts`（中文女声） |
| `DOUBAO_TTS_SPEED` | 默认 `1.0` |

调用接口如下，按字符计费：
- 地址：`POST https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{音色}/streaming`。
- 请求头带 `X-Request-Id`；请求体是 `model_id`、`output_format`（mp3 24 kHz）和 `enable_inline_tag: false`。
- 返回 JSONL 事件：`ready` → 若干个 `audio`（base64）→ `final`；出错时返回 `error`。

`var/video/audio/doubao/manifest.json` 按段记录模型、音色、语速和累计调用次数 / 字数。每段视频的 `index.json` 记录 `voice: doubao`、模型与音色；画面右下角注明「AI 合成旁白」。
`--provider say` 是免费的 macOS 本机语音（Tingting），`index.json` 如实记为 `say`。

不重录、只换配音：

```bash
.venv-video/bin/python scripts/video/tts.py --provider doubao
.venv-video/bin/python scripts/video/mux.py --voice doubao
```

## 依赖

| 依赖 | 版本 | 来源 | 大小 | 许可 |
| --- | --- | --- | --- | --- |
| imageio-ffmpeg（自带 ffmpeg 7.1 arm64 静态二进制，含 libx264 / libass） | 0.6.0 | PyPI wheel（下载 21 MB），装在项目内 `.venv-video/`（不入库） | 安装后约 47 MB | 包本身 BSD-2-Clause；内置 ffmpeg 为 GPL 构建，仅本机用于生成视频，不随产品分发 |
| 字体 | — | macOS 系统字体 Hiragino Sans GB（字幕）、PingFang SC / Songti SC（卡片） | — | 系统自带，仅本机渲染 |
| macOS `say` | 系统自带 | — | — | 本机语音合成，免费 |
