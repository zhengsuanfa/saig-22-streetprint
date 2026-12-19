<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.jpg">
  <img src="docs/readme/banner-light.jpg" width="880" alt="街印 · 老街文创图案设计助手（右侧三套图案由 SAIG AI 生成）">
</picture>

# 街印 · 老街文创图案设计助手

A print-ready pattern studio for Wuhan's old Jiang'an streets: one theme in, three designs and nine production PDFs out.<br>
输入老街主题，出三套可直接打样的文创图案 · SAIG 黑客松赛题 #22

[![SAIG](https://img.shields.io/badge/SAIG-%E7%9C%9F%E5%AE%9E%E6%8E%A5%E5%85%A5-2ea44f?style=flat-square)](#真实接入-api-声明)
![模型](https://img.shields.io/badge/%E6%A8%A1%E5%9E%8B-qwen--image--2.0%20%C2%B7%20qwen4--max-e8632b?style=flat-square)
![火山方舟](https://img.shields.io/badge/%E7%81%AB%E5%B1%B1%E6%96%B9%E8%88%9F-Seedream%204.0%20%E5%A4%87%E7%94%A8-8a5a44?style=flat-square)
[![测试](https://img.shields.io/badge/%E6%B5%8B%E8%AF%95-285%20%E9%A1%B9%E9%80%9A%E8%BF%87-brightgreen?style=flat-square)](#测试)
[![线上演示](https://img.shields.io/badge/%E7%BA%BF%E4%B8%8A%E6%BC%94%E7%A4%BA-%E5%8F%AA%E8%AF%BB%E5%BF%AB%E7%85%A7-0f766e?style=flat-square)](https://saig-22-streetprint.netlify.app)
![Python](https://img.shields.io/badge/Python-%E2%89%A5%203.9-3776AB?style=flat-square&logo=python&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-%E2%89%A5%2018-339933?style=flat-square&logo=nodedotjs&logoColor=white)
![仓库](https://img.shields.io/badge/%E4%BB%93%E5%BA%93-%E4%B8%8D%E5%90%AB%E5%AF%86%E9%92%A5-lightgrey?style=flat-square)

[在线演示](https://saig-22-streetprint.netlify.app) · [评委页面](https://saig-22-streetprint.netlify.app/judge) · [演示视频](https://bcn0wztihsfk.feishu.cn/file/HAKLbDJXvoT5RNxDxh0cOZSSnwb) · [界面预览](#界面预览) · [快速开始](#快速开始) · [真实接入声明](#真实接入-api-声明)

</div>

> [!IMPORTANT]
> **评委 3 分钟路线**
> 1. 打开[线上演示](https://saig-22-streetprint.netlify.app)（只读快照，不调用模型）。「咸安坊」三套方案都标「AI 生成」；点方案名右边的「⋯」→「版本与生成记录」，能看到模型 `qwen-image-2.0`、seed、上游请求 ID 和提示词。
> 2. 打开线上[打样导出页](https://saig-22-streetprint.netlify.app/?project=prj_9464211543554ffc&tab=export)：显示「可生产 0/9」。三套都涉及真实建筑，还没有人工原貌复核，所以不能正式出稿（本地运行时正式导出返回 409，只能导出校样包）。
> 3. 想看实时出图：按[快速开始](#快速开始)在本机运行，`.env` 填好 SAIG 地址和密钥，打开 `http://127.0.0.1:5122/judge` 点「开始 5 分钟演示」，或在创作页换一个主题点「生成三套图案」。

> [!NOTE]
> - 线上站是 2026-12-19 部署的静态只读快照（提交 `60c6178`）：不连后端、不调用模型，生成、导出等写操作一律拒绝。之后的改动（火山方舟选项、评委 AI 默认开启、公开评委模式）还没有重新部署。
> - 本地运行时实时调用模型。SAIG 出图失败（限流、超时、连不上等）时，配了火山方舟密钥就改用火山方舟画一次，并在版本记录写明原因；两家都失败任务就失败，不悄悄换成程序生成。评委 8 题实测里 AI 失败时降级为程序生成重跑一次，并标「AI 失败，已降级为程序生成（非 AI）」。
> - 题图和截图里「咸安坊」的三套图案由 SAIG `qwen-image-2.0` 生成，建筑原貌还没有经过人工复核；样本库和部分截图里的图案是本机程序绘制，标「程序生成 · 非 AI」。

## 一眼看懂

- **解决什么**：老街文创要做得快又能直接印。输入一个江岸主题，出三套图案，自动套到明信片、帆布袋、冰箱贴，导出带出血的生产 PDF 和素材来源表。
- **给谁用**：文创设计师和印前人员。评委另有独立的 `/judge` 页面，可以逐题实测 8 道考题。
- **AI 做了什么**：SAIG `qwen-image-2.0` 实时画三套图案（朱砂木刻、蓝晒线稿、四方连续纹样），`qwen4-max` 拆解主题元素，并对出图做视觉自检。SAIG 限流或失败时，自动改用火山方舟 `doubao-seedream-4-0-20260415`。
- **最值得看的一处**：本地打开 `/judge`，点「开始 5 分钟演示」；或在创作页换一个新主题，点「生成三套图案」。卡片上会标「AI 生成」和出图服务，版本记录里能看到模型、请求 ID 和提示词。
- **怎么保证可靠**：9 份 PDF 用独立解析器复核裁切框和出血框（误差 ≤ 0.1 mm）。AI 图逐张标识并写进来源表。涉及真实建筑的方案没有经过人工原貌复核时，正式导出返回 409。

街印是给设计师和印前人员用的文创设计台。输入一个江岸老街主题（如巴公房子、黎黄陂路），它生成三套构图不同的图案，用同一几何变换套到明信片、帆布袋印花区和冰箱贴上，做印刷预检（出血、安全区、分辨率、来源、AI 标识、建筑原貌），最后导出 9 份独立的生产 PDF、素材来源表和校验和。目标是让一批老街文创能直接拿去打样，同时守住「只用自有或公有领域素材、AI 内容加标识、建筑尊重原貌」三条红线。

发单方：江岸区墨以文化；验收导师席：T04 文化创意与内容。

| 评审入口 | 地址 |
|---|---|
| 在线演示 | https://saig-22-streetprint.netlify.app （静态只读快照，不调用模型，见「线上演示版」） |
| 代码仓库 | https://github.com/zhengsuanfa/saig-22-streetprint/tree/feat/saig-22 |
| 演示视频 | 见下方「赛题对应」 |
| 评委页面 | 线上 https://saig-22-streetprint.netlify.app/judge （只读）；本地 `http://127.0.0.1:5122/judge`；评委手册 [JUDGE.md](JUDGE.md) |

## 界面预览

第一张是主界面：左边写这道题做什么、AI 用在哪，右边是「咸安坊」三套 SAIG 方案，以及其中一套的版本与生成记录（模型、seed、上游请求 ID、耗时）。后两张把一套图案从套用到打样包的四步、3D 样机和手机页面拼在一起。截图都来自本仓库 `evidence/`，标「AI 生成」的图案是当时 SAIG 实时生成的。

<p align="center"><img src="docs/readme/preview-22.jpg" width="880" alt="#22 主界面：三套 SAIG 方案和版本与生成记录"></p>
<p align="center"><img src="docs/readme/preview-22-flow.jpg" width="880" alt="从图案到打样包：套到三类商品、来源登记、原貌未复核被拦下、校验包"></p>
<p align="center"><img src="docs/readme/preview-22-mobile.jpg" width="880" alt="3D 样机预览和线上静态版的手机页面"></p>

配图由 [docs/readme/make_art.py](docs/readme/make_art.py) 生成。

## 真实接入 API 声明

> 本项目接入了真实的 SAIG 大模型 API（OpenAI 兼容接口，`/chat/completions`、`/images/generations`），另接入火山方舟图像 API（`/images/generations`）作为可选项和备用。界面上标「AI 生成」的图案，都是服务端用 `.env` 里的密钥实时调用模型得到的，不是 mock，也不是预录。模型不可用时界面标「程序生成 · 非 AI」，不会冒充 AI。仓库里不含任何密钥，只在 [.env.example](.env.example) 里列出变量名。

| AI 能力 | 模型 | 调用入口 | 代码位置 | 模型不可用时 |
|---|---|---|---|---|
| 三套图案生成、单套重生成（默认） | SAIG `qwen-image-2.0` | `POST /api/v1/projects/{id}/generations`、`POST /api/v1/designs/{id}/versions`（worker 任务） | [`saig.py` image](backend/app/services/saig.py#L476)、[`providers.py` run_saig](backend/app/services/providers.py#L186)、[`generation.py`](backend/app/services/generation.py#L214) | 限流、超时、连不上、凭据或上游故障时，改用火山方舟画一次，并在版本记录写明原因。两家都失败时任务失败，写明两处原因，不悄悄换成程序生成 |
| 图案生成（可选，或 SAIG 的备用） | 火山方舟 `doubao-seedream-4-0-20260415` | 同上；创作页「生成方式」选「火山方舟 AI 生成」 | [`volc.py` image](backend/app/services/volc.py#L72) | 失败时反过来改用 SAIG 一次。账户欠费、模型未开通时给出可读提示 |
| 出图视觉自检（辅助） | SAIG `qwen4-max`（视觉） | 随 SAIG 出图自动执行 | [`providers.py` vision_selfcheck](backend/app/services/providers.py#L151)、[`saig.py` vision_json](backend/app/services/saig.py#L459) | 只记录自检出错的原因，不影响出图。只作提示，不替代人工原貌复核。火山方舟出图不做自检 |
| AI 拆解元素建议 | SAIG `qwen4-max`（JSON Schema 结构化输出） | `POST /api/v1/ai/brief`、`POST /api/v1/ai/projects/{id}/brief` | [`ai_routes.py` _run_brief](backend/app/api/ai_routes.py#L159) | 返回错误和 requestId，用户手写元素。评委实测里改用规则拆分，并写明「改用规则拆分」 |
| 评委 8 题实测里的生成 | 同上（服务端选择） | `POST /api/v1/judge/runs` | [`judge.py` _ai_motifs / _generate](backend/app/services/judge.py#L142) | AI 生成失败时降级为程序生成重跑一次，结果写明「AI 失败，已降级为程序生成（非 AI）」 |
| 连通自检 | SAIG `qwen4-max` | `POST /api/v1/ai/ping`（只回复「SAIG OK」） | [`ai_routes.py` ping](backend/app/api/ai_routes.py#L72) | 显示失败原因 |
| 通用对话接口（只有 API，界面未使用） | SAIG `qwen4-max` | `POST /api/v1/ai/chat`（仅设计师 / 管理员；公开评委模式关闭） | [`ai_routes.py` chat](backend/app/api/ai_routes.py#L99) | 返回错误 |

以下由代码确定性完成，不调用模型：本地程序生成的三套构图（[`procedural.py`](backend/app/services/procedural.py)，界面标「程序生成 · 非 AI」）、提示词拼装与预览、商品套用的几何变换、印刷 PDF（裁切框、出血框、裁切标记、安全线）、印刷预检、素材来源表 CSV、SHA-256 校验和打样包 ZIP、评委 8 题的核验与判定。豆包语音合成只在本机录制演示视频时生成旁白，产品不使用。

真实调用证据：SAIG 的真实联调和完整业务链路记录在 [evidence/saig/](evidence/saig/)，例如 [business-run.json](evidence/saig/business-run.json)、[test-real-backend.json](evidence/saig/test-real-backend.json)，逐次请求统计见 [docs/saig.md](docs/saig.md)。火山方舟在 2026-12-19 本机实测出图：1 次校验和 1 组三套方案，都成功，记录在本机审计表 `ai_calls`，不入库。

线上站当前状态：https://saig-22-streetprint.netlify.app 是 2026-12-19 部署的静态只读快照（提交 `60c6178`）。它不连后端、不调用模型，展示的是录制好的真实页面数据，包括「咸安坊」三套 SAIG AI 方案和生成记录。在线上点生成等写操作，会提示不支持（HTTP 501）。之后的改动还没有重新部署，包括火山方舟选项、评委 AI 默认开启和公开评委模式。要实时调用 SAIG 和火山方舟，请在本地运行：`scripts/sp start`，再打开 `http://127.0.0.1:5122/`。

## 赛题对应

| 赛题 | 做了什么 | 演示入口 | 演示视频 |
|---|---|---|---|
| #22 老街文创图案设计助手 | 输入主题出三套图案，自动套到三类商品，出带出血的印刷 PDF，附素材来源表 | 线上 https://saig-22-streetprint.netlify.app ；本地 `http://127.0.0.1:5122/`（评委页 `/judge`） | [观看](https://bcn0wztihsfk.feishu.cn/file/HAKLbDJXvoT5RNxDxh0cOZSSnwb) |

题面原文见 [BRIEF.md](BRIEF.md)。

## 功能亮点

### 🏮 #22 老街文创图案设计助手

- 三套方案构图和视觉语言各不相同（朱砂木刻、蓝晒线稿、四方连续纹样），模板只定画法，画面主体按主题本身决定。默认用 SAIG 图像模型真实生成，可选火山方舟（Seedream）；一家限流或失败时自动改用另一家并写明原因；两家都不可用时才用本地程序生成，界面、版本记录和来源表标注「程序生成 · 非 AI」。
- 一套图案自动适配冰箱贴 60×60、明信片 148×100、帆布袋印花区 200×240（mm），导出 9 件生产 PDF，出血 3 mm、300 ppi；用独立 PDF 解析器复核成品尺寸、出血和像素，与规格一致。
- 生产就绪检查：真实建筑未经人工原貌复核时，正式导出返回 409 拒绝，只能导出校样包。
- AI 提示词可见可改：选 SAIG 时，创作页按 A/B/C 显示服务端实际发送的提示词，可直接修改；改过的方案按你的文字生成，单套重试沿用，并写进版本记录。原貌与“画面无文字、无水印”两条约束由服务端固定附加，不能删除。换主题时，若元素仍属于旧主题，页面会提示，并在确认前阻止生成。
- 打样包含 9 件 PDF、校样、样机图、素材来源表、规格清单和 SHA-256 校验文件，独立 shasum 核对通过。
- 自动化回归 285 项（后端 266、浏览器 E2E 18、静态 1）；另有 SAIG 真实联调 7 项，火山方舟真实出图已验证；评委 8 题实测默认实时调用 AI，AI 失败时降级为程序生成并标注；三品类 3D 样机预览按需加载，WebGL 不可用时静态降级。

## 快速开始

### ⅰ. 环境要求

- macOS 或 Linux。
- `python3` ≥ 3.9。
- Node ≥ 18。`scripts/sp` 会自动把 `$HOME/.local/node/bin` 加入 PATH。
- 本机 Google Chrome。Playwright 用 `channel: chrome`，不另外下载浏览器。
- 能联网：`scripts/sp init` 要从 PyPI、npm 安装依赖，并下载字体。
- SAIG 网关地址和密钥可选。不配置时，程序生成和全部默认测试照常可用。

### ⅱ. 安装与启动

```bash
git clone https://github.com/zhengsuanfa/saig-22-streetprint && cd saig-22-streetprint && git checkout feat/saig-22
scripts/sp init     # 建 .venv 装锁定依赖、下载并校验字体、npm ci、迁移开发库并载入样本、从 .env.example 生成 .env
scripts/sp start    # 开发环境：API 8122 + worker + 前端 5122（日志在 var/dev/logs）
scripts/sp status   # 查看 dev / test 两套环境的 /ready
```

启动后：
- 产品首页：`http://127.0.0.1:5122/`
- 评委专页：`http://127.0.0.1:5122/judge`
- API：`http://127.0.0.1:8122/api/v1/`，OpenAPI 实时文档在 `/api/v1/docs`、`/api/v1/openapi.json`

数据都在 `var/<环境>/`：SQLite `streetprint.db`、`files/`、`tmp/`、`run/`、`logs/`。开发与测试分库、分目录、分端口：dev 用 5122/8122，test 用 6122/9122，测试辅助端口只用 7220–7229。重启后项目、版本、文件和签名下载链接都能读回。

### ⅲ. 配置模型密钥

`scripts/sp init` 会把 [.env.example](.env.example) 复制成 `.env`。`.env.example` 里只有变量名和无敏感意义的示例值。要实时调用模型，至少填 `SAIG_BASE_URL` 和 `SAIG_API_KEY`；要火山方舟备用，再填 `VOLC_ARK_API_KEY`。后端启动时读取 `.env`，改完要重启（`scripts/sp stop`、`scripts/sp start`）。

<details>
<summary>全部 34 个环境变量</summary>

| 变量 | 用途 |
| --- | --- |
| `STREETPRINT_ENV` | `dev` / `test`。测试桩和故障演练只在 test 或评委演示中可用 |
| `STREETPRINT_HOST` / `STREETPRINT_PORT` | API 监听地址与端口 |
| `STREETPRINT_DATA_DIR` | 数据目录，默认 `var/<env>` |
| `STREETPRINT_ADMIN_TOKEN` | 管理令牌。留空 = 不启用管理入口 |
| `STREETPRINT_CORS_ORIGINS` | 允许的前端源，逗号分隔 |
| `SAIG_BASE_URL` / `SAIG_API_KEY` | SAIG 网关地址与密钥。留空 = 界面与 `/ready` 显示「未配置」 |
| `SAIG_KEYCHAIN_ACCOUNT` / `SAIG_KEYCHAIN_SERVICE` | 可选。`SAIG_API_KEY` 为空时，从 macOS 钥匙串读密钥用的账户名和服务名；两个都填才会读，留空 = 不读钥匙串 |
| `SAIG_MODEL` / `SAIG_VISION_MODEL` / `SAIG_IMAGE_MODEL` / `SAIG_IMAGE_SIZE` | 文本 / 视觉 / 图像模型与图像尺寸。默认 `qwen4-max` / 同文本 / `qwen-image-2.0` / `2048x2048`。改值后重启即切换 |
| `SAIG_TIMEOUT_S` / `SAIG_IMAGE_TIMEOUT_S` | 文本 / 图像超时（秒） |
| `SAIG_MAX_CONCURRENCY` / `SAIG_RATE_PER_MIN` / `SAIG_MAX_RETRIES` | 并发上限、每分钟调用上限、文本重试上限 |
| `SAIG_VISION_CHECK` | 生成后是否做视觉自检（1/0，只作辅助提示） |
| `VOLC_ARK_API_KEY` / `VOLC_ARK_BASE_URL` / `VOLC_ARK_IMAGE_MODEL` | 火山方舟图像备用：SAIG 出图失败（限流、无额度、凭据或上游故障、超时、连不上）时自动改用。key 留空 = 不启用；地址默认北京区 `ark.cn-beijing.volces.com/api/v3`，模型默认 `doubao-seedream-4-0-20260415`（须是账号已开通的模型） |
| `STREETPRINT_ALLOW_JUDGE_AI` | 评委演示会话是否实时调用收费 AI（SAIG / 火山方舟图像生成与「AI 拆解元素建议」），默认 1；设 0 则评委会话只用程序生成并在版本里写明原因；改后需重启后端 |
| `DOUBAO_TTS_API_KEY` / `DOUBAO_TTS_MODEL` / `DOUBAO_TTS_VOICE` / `DOUBAO_TTS_SPEED` | 只在本机录制评委演示视频时用于旁白，由 `scripts/video/tts.py` 读取，产品和后端不读。为空时改用 macOS 本机语音 |
| `STREETPRINT_PUBLIC_JUDGE` | 公开评委模式开关，`scripts/sp start-public` 自动设为 1 |
| `STREETPRINT_CLIENT_IP_HEADER` | 隧道或反向代理写入的访客 IP 头，例如 `CF-Connecting-IP`；留空则所有访客算同一个 IP |
| `STREETPRINT_PUBLIC_RPM_PER_IP` / `STREETPRINT_PUBLIC_COSTLY_PER_IP_HOUR` / `STREETPRINT_PUBLIC_COSTLY_PER_HOUR` / `STREETPRINT_PUBLIC_DEMOS_PER_IP_HOUR` | 公开评委模式的限流，默认值见「ⅴ. 公开评委模式」 |

</details>

前端构建变量：`VITE_API_BASE`（API 地址，默认同源）、`VITE_STATIC_DEMO`（=1 时构建线上静态演示版）。前端不需要、也不持有任何 SAIG 变量。

密钥规则：
- 密钥只放本地 `.env`。`.gitignore` 忽略 `.env*`，只放行 `.env.example`，所以 `.env` 不进 Git。
- 后端只在服务端读取密钥，不写进前端、日志、截图、报告或提交。
- `SAIG_API_KEY` 在进程环境和 `.env` 里都为空、且 `SAIG_KEYCHAIN_ACCOUNT` 和 `SAIG_KEYCHAIN_SERVICE` 都填了时，`scripts/sp start` 会静默尝试 macOS 钥匙串，失败即视为「未配置」，从不打印密钥。仓库里不写任何账户名。

### ⅳ. 停止与重置

```bash
scripts/sp stop        # 停止开发环境
scripts/sp reset-demo  # 只清除所有「评委演示」会话的数据，设计师数据和样本不动
scripts/sp clean-test  # 停止测试栈并删除 var/test、var/test-pytest
```

测试栈也可以单独启停：`scripts/sp start-test`、`scripts/sp stop-test`。worker 意外退出后，任务租约到期（默认 45 s）由新 worker 接手。

### ⅴ. 公开评委模式（给外部评委用的后端）

```bash
scripts/sp start-public   # 构建前端，起后端 + worker + 前端预览：http://127.0.0.1:7224/judge（API 7225）
scripts/sp stop-public
```

- 独立数据目录 `var/public`、独立端口 7224/7225，与开发、测试互不影响。仍只监听 127.0.0.1：**不开隧道、不部署**。对外访问要另行配置隧道或反向代理，需要用户另行授权。
- 只开放评委演示会话：`POST /sessions`（设计师会话）和自由对话 `/ai/chat` 返回 403 `PUBLIC_JUDGE_ONLY`。直接打开产品首页会自动进入一个新的隔离演示。旧的设计师令牌也一律 403。
- 管理令牌一律不认，即使 `.env` 里设了 `STREETPRINT_ADMIN_TOKEN`（启动日志会写明「已设置但一律不认」）。
- 限流（在路由之前计数，超出返回 429 `RATE_LIMITED` 和 `Retry-After`）：

  | 项 | 默认 | 变量 |
  | --- | --- | --- |
  | 每个 IP 每分钟请求 | 300 | `STREETPRINT_PUBLIC_RPM_PER_IP` |
  | 每个 IP 每小时高成本操作 | 20 | `STREETPRINT_PUBLIC_COSTLY_PER_IP_HOUR` |
  | 全站每小时高成本操作 | 60 | `STREETPRINT_PUBLIC_COSTLY_PER_HOUR` |
  | 每个 IP 每小时新建演示 | 10（全站 6 倍） | `STREETPRINT_PUBLIC_DEMOS_PER_IP_HOUR` |

  高成本操作指生成三套、单套重生成、九件导出、评委单题实测、AI 拆解和连通自检；评委批量重测按 8 次计。
- 隧道后面所有请求都来自 127.0.0.1：把 `STREETPRINT_CLIENT_IP_HEADER` 设成隧道写入的访客 IP 头（例如 `CF-Connecting-IP`），按 IP 的限制才分得开；不设时所有访客算一个 IP，限制只会更严。
- 这个模式下评委演示默认实时调用 AI（`STREETPRINT_ALLOW_JUDGE_AI=1`），费用上限就是上表的高成本次数。

## 测试

```bash
scripts/sp test        # 全量：静态交接检查 → pytest（单元 / API 契约 / 集成 / 独立验收 / 盲测）→ 隔离测试栈 6122/9122 上的 Playwright
scripts/sp test-real   # 真实 SAIG 联调：后端 6 项 + 浏览器「只回复 SAIG OK」；未配置时报告 BLOCKED，不伪造结果
```

默认的 `scripts/sp test` 不触网，不调用付费接口：测试环境忽略 `.env`，只用本机假网关或注入的假传输。原始日志写到 `evidence/test-runs/<时间戳>/`，该目录不入库。

分层结果取自 [evidence/test-report.md](evidence/test-report.md) 记录的 2026-12-19 17:37 全量运行（加入火山方舟备用之后）：

| 层 | 用例 | 通过 | 失败 |
| --- | --- | --- | --- |
| 静态交接检查（`python3 tests/verify.py`） | 1 | 1 | 0 |
| 单元（含 SAIG 客户端 17 项） | 148 | 148 | 0 |
| API 契约与接口 | 77 | 77 | 0 |
| 进程级集成（真实 uvicorn + worker，SIGKILL / 重启 / 并发） | 9 | 9 | 0 |
| 独立验收（pypdf / pypdfium2 解析，评委 8 题等） | 15 | 15 | 0 |
| 盲测（5 个开发中未用过的主题） | 6 | 6 | 0 |
| 浏览器端到端（Playwright，含 3D 动效 E2E-M1–M4、换主题旧元素 E2E-09、提示词编辑 E2E-10） | 18 | 18 | 0 |
| 真实 SAIG（单独命令，默认不调用） | 7 | 7 | 0 |
| 人工验收（原貌对照、实物打样、商业吸引力） | 3 | — | 待人工 |

- 之后 2026-12-19 18:17 又跑了一次全量：默认命令共 285 个自动用例（静态 1 + pytest 266 + E2E 18），通过 285、失败 0、跳过 0（记录 `evidence/test-runs/20261219-181727`，不入库；这次只记了总数，分层见上表）。Playwright `retries: 0`，没有靠重试才通过的用例。
- 真实 SAIG 7 项 = 后端 6 项（约 7 次请求，用独立的 `var/test-real` 数据目录）+ 浏览器 REAL-01（经本后端发「只回复 SAIG OK」，1 次极小调用，需先 `scripts/sp start`）。证据写到 `evidence/saig/`。完整业务链路 REAL-02（三套 AI 方案 → 校验包）要显式运行：`cd frontend && SAIG_REAL_BUSINESS=1 npx playwright test -c playwright.real.config.ts business.spec.ts`。结果和调用次数见 [docs/saig.md](docs/saig.md#7-真实-api-测试结果2026-12-19)。
- 打样包可以单独核验：`.venv/bin/python scripts/verify_package.py <zip>`（pypdf / pypdfium2）。
- 线上静态版的检查命令见「线上演示版」。

## 架构与目录

- **前端**：React 18 + TypeScript + Vite。唯一的 API 客户端是 `frontend/src/api/client.ts`，带超时、GET 退避重试和 `Idempotency-Key`。业务规则只在服务端。前端的几何镜像只用于拖动时的即时反馈，松手后以服务端返回为准。
- **后端**：FastAPI + Pydantic + SQLAlchemy 2 + Alembic。实体有 Project、Revision、Design、DesignVersion、Source、SourceLink、ArchitectureReview、ProductSpec、SpecVersion、Placement、Preflight、Export、Job、File、Owner、AccessToken、JudgeRun。
- **数据库**：SQLite（WAL、外键开启）。选它是因为本地单机演示、零安装、可随仓库重建。写接口按资源串行化，并有唯一约束兜底：并发冲突返回 409，不会 500。改用 PostgreSQL 需要替换 `backend/app/db.py` 里的 SQLite 连接与 pragma，本版未做。
- **任务**：数据库队列 + 独立 worker 进程（`python -m app.worker`）。有租约、心跳、指数退避（≤30 s）、协作取消、幂等键、重复提交拦截和租约过期恢复。
- **图像生成**：三种提供方，严格区分。
  - `procedural`：默认，始终可用。本机确定性程序绘制朱砂木刻 / 蓝晒立面 / 窗格图案三种构图不同的版式，seed 可复现，标注「程序生成 · 非 AI」，来源类型为自有。
  - `saig`：SAIG 真实 AI 生成，见「SAIG 大模型与外部服务」。
  - `test-stub`：只在 `STREETPRINT_ENV=test` 下存在，用于测试 AI 标识链路。生产或开发环境请求会被拒绝。
- **PDF**：ReportLab 生成，按 mm 建模，1 pt = 25.4/72 mm。TrimBox = 成品，BleedBox = 成品 + 出血，MediaBox 外扩放裁切标记和版心说明。位图正好铺满 BleedBox，像素 ≥ ceil(含出血 mm × dpi / 25.4)。校对稿另出，带出血、裁切、安全线和关键内容框；生产稿不含参考线、样机或界面。色彩输出 sRGB。
- **独立校验**：用生成器之外的库复核。pytest 用 pypdf + pypdfium2，浏览器端到端用 pdf-lib + JSZip。

```
saig-22-streetprint/
├── backend/
│   ├── app/            FastAPI 应用：api/（路由）、services/（生成、合成、预检、导出、SAIG 客户端）、models.py、worker.py
│   ├── migrations/     Alembic 迁移
│   ├── tests/          单元 / API / 集成 / 独立验收 / 盲测
│   └── tests_real/     真实 SAIG 联调（只由 scripts/sp test-real 运行）
├── frontend/
│   ├── src/            product/（五个主画面与 3D 预览）、judge/（评委专页）、api/、ui/
│   ├── e2e/            默认的 Playwright 端到端；e2e-real/、e2e-static/、e2e-video/ 分别用于真实联调、线上检查、录视频
│   └── scripts/        线上静态演示版的录制与构建
├── scripts/            sp 一键脚本、包核验、静态演示预览、视频流水线
├── docs/               接口、SAIG、动效、验收矩阵、控件矩阵、演示稿；交接原件（index.html、design/、fixtures/）
├── evidence/           截图、脱敏测试报告、SAIG 联调证据、线上检查截图、视频字幕
└── tests/verify.py     交接包静态检查
```

| 文档 | 内容 |
| --- | --- |
| [docs/api.md](docs/api.md) | 接口清单、错误码、可运行的 curl 示例 |
| [docs/saig.md](docs/saig.md) | SAIG 接入：改动文件、配置与切换模型、调用示例、网关兼容性实测、错误分类与重试、真实 API 测试结果与调用次数 |
| [docs/motion.md](docs/motion.md) | 动效与 3D 样机预览：three.js 版本与许可、包体增量、降级与暂停策略、测试 |
| [docs/acceptance-matrix.md](docs/acceptance-matrix.md) | 验收矩阵：考题 / 红线 / 主画面 / 接口 → 测试编号 → 自动或人工 |
| [docs/control-matrix.md](docs/control-matrix.md) | 每个按钮：控件 → 方法 + URL → 请求 / 响应 → 数据库 / 文件 → 异常 → 测试编号 |
| [docs/demo-script.md](docs/demo-script.md) | 5 分钟演示稿与现场失败备用方案 |
| [evidence/test-report.md](evidence/test-report.md) | 脱敏测试报告 |

## SAIG 大模型与外部服务

**SAIG 网关（OpenAI 兼容）**

- 用到的模型：文本 `qwen4-max`（连通自检、多轮对话、结构化元素建议）；视觉默认同文本模型（生成图的辅助自检）；图像 `qwen-image-2.0`，尺寸 `2048x2048`。都可用环境变量切换。
- 调用层：只有后端调用。浏览器只请求本项目的 `/api/v1/*`。统一模型服务是 `backend/app/services/saig.py`，负责并发与限流、错误分类、有上限的退避重试、请求 ID 审计和脱敏；每次调用记进 `ai_calls` 审计表。
- 接口：`GET /ai/status`、`POST /ai/ping`、`POST /ai/chat`、`POST /ai/projects/{id}/brief`，以及 `provider: saig` 的生成任务。
- AI 生成路径：`backend/app/services/compose.py` 把 2048 px 原图合成三套印刷母版。AI 像素只 1:1 或缩小，从不放大，所以预检算出的有效 ppi 是真实的。每套登记「AI 原图 + 印刷母版」两条来源。

**出错时怎么处理**

- 401 / 403 / 其他 4xx 不重试，返回可读错误。429、5xx、超时、连接失败按指数退避重试，有上限。结构化输出不合格时修复 1 次，仍不合格返回 502 `UPSTREAM_SCHEMA_INVALID`，不使用未校验的内容。
- 文本调用最多重试 `SAIG_MAX_RETRIES` 次。图像调用在单次任务内不重试，由任务队列重试，最多 3 次。重试不会重复计件。
- 未配置时返回 409 `PROVIDER_NOT_CONFIGURED`，界面显示「未配置」。这时仍可用默认的程序生成，产品主流程不依赖 SAIG。
- 界面和 `/ready` 显示四种状态：未配置、已配置（尚未实测）、真实可用、上游故障。
- SAIG 限流（429）时，任务至少等 10 秒（或按网关的 Retry-After，最多 60 秒）再重试，不再 2–3 秒就重试。

**火山方舟图像备用（可选）**

- 配了 `VOLC_ARK_API_KEY` 时，SAIG 出图失败（限流 / 无额度 / 凭据或上游故障 / 超时 / 连不上）会把同一提示词发给火山方舟 Seedream，每套 1 次。SAIG 拒绝提示词（400）不改用，换模型解决不了。
- 版本记录照实写：服务「火山方舟」、实际模型（取接口返回值）、方舟请求 ID、为什么改用（例如 SAIG 429）；不向方舟发送 seed，所以 seed 记为「未发送」。来源表的两条记录（AI 原图与印刷母版）也写火山方舟，不写 SAIG。
- 改用后不做 SAIG 视觉自检（SAIG 刚失败），版本记录注明；人工原貌复核照旧必需。
- 只有后端调用，key 只在 `.env`；方舟错误里的账号号码会被脱敏。测试环境默认不调用方舟，备用路径由注入的假网关测试（`tests/api/test_volc_fallback.py`）。
- 2026-12-19 本机实测：`doubao-seedream-5-5` 账号未开通（404，不会自动开通）；`doubao-seedream-4-0-20260415` 返回 2048×2048 图，约 19 秒。

**评委演示与默认关闭的能力**

- 评委演示默认实时调用 AI（`STREETPRINT_ALLOW_JUDGE_AI=1`）：评委 8 题实测里的生成不指定 provider，由服务端选 SAIG（未配置时选火山方舟），元素用 `/ai/brief` 拆解。
  AI 生成失败时自动降级为程序生成重跑一次，结果和运行记录写明「AI 失败，已降级」及原因，不当作 AI 结果。设 0 则评委会话只用程序生成并标注。
- 测试环境不调用真实 SAIG：默认测试忽略 `.env`，未显式开启时返回 403 `PROVIDER_DISABLED`。真实联调只走 `scripts/sp test-real`。
- 完整业务链路（约 3 次图像 + 3–6 次视觉调用）要显式设 `SAIG_REAL_BUSINESS=1` 才会运行。
- 2026-12-19 实际发往 SAIG 的请求共 40 次（image 7、chat 22、models 11），逐项见 [docs/saig.md](docs/saig.md)。

**其他外部服务**

- 火山方舟 Seedream：SAIG 出图失败时的图像备用，见上文。
- 豆包语音合成（`doubao-seed-tts-3.0`）：只在本机录制评委演示视频时生成旁白，产品不使用。
- Netlify：只托管线上静态演示版，见下一节。
- 安装时用到 PyPI 和 npm registry；字体从 google/fonts 仓库下载并校验 SHA-256。

## 线上演示版

线上地址 https://saig-22-streetprint.netlify.app 是公开的只读静态站，给没有本地环境的人浏览。它不是产品本身，完整功能需要在本地运行。

- 形态：纯静态。构建时打开 `VITE_STATIC_DEMO=1`，前端不连接任何后端，只读 `/demo/` 下的预置快照。Netlify 上不构建、不建 Functions、不设环境变量，只用 Netlify CLI 上传本地构建好的目录。
- 部署：2026-12-19，Netlify 站点 ID `f0eded9f-1396-454c-93ee-4a49d45001ff`，内容对应提交 `60c6178`。
- 每页顶部有固定横幅：「线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）」。
- 线上检查：1440 和 390 两个宽度都通过。横幅可见，控制台无报错，没有请求本机后端、模型网关或 `/api`，未打包的文件返回 404。截图在 `evidence/deploy/`，例如 [1440 宽度的图案创作页](evidence/deploy/static-1440-01-create.png)。

| 线上能看到的（预置快照） | 只有本地运行才有 |
| --- | --- |
| 「咸安坊」三套 SAIG AI 方案，带「AI 生成」标识，以及生成记录（模型、seed、上游请求 ID、自检结论） | 新建项目、生成或重试方案（程序生成与 SAIG） |
| 商品套用页：9 个品类与方案组合的预览，以及 3D 预览 | 改缩放、位移、锁定等写操作 |
| 印刷检查页、预检结果：建筑原貌待人工复核 | 生成校对稿、重新预检 |
| 素材来源表与凭证 | 上传素材、补证据、原貌复核 |
| 打样导出页：「可生产 0/9」和逐件预检原因（快照） | 导出（线上一律拒绝，不重放任何结果）、下载约 98 MB 的打样 ZIP |
| 评委专页：题面、状态快照、8 题、测试材料下载 | 加载演示、单题实测、批量重测、报告导出 |

禁用的操作：所有写操作（非 GET 请求，包括生成、自定义主题、修改提示词、导出）在线上一律拒绝。当前部署的 `60c6178` 快照提示「线上静态演示版不支持这个操作（不写数据、不调用模型）；完整功能请本地运行（见 README）」（HTTP 501）。代码里已改为「线上演示版不调用模型、不写数据：生成、自定义主题与导出等操作请本地运行（见 README）」，重新部署后生效。线上不保存、也不重放任何写操作的结果，输入任何主题都不会返回预置图案。印刷母版（每张 11–12 MB）只放缩小的显示预览；体积超预算的原图、PDF 和 ZIP 都提示「本地运行可得」，不会拿首页内容冒充文件。

快照由真实 Chrome 打开本地开发栈上的真实页面录制，不手写数据，总量约 40 MB。重新生成与检查：

```bash
.venv/bin/python scripts/video/with_viewer_token.py prj_9464211543554ffc -- node scripts/capture-static-demo.mjs  # 需开发栈
.venv/bin/python scripts/static_demo_previews.py
cd frontend && scripts/build-static-demo.sh                                   # → frontend/dist-static/（不入库）
STATIC_BASE=<地址> npx playwright test -c playwright.static.config.ts          # 1440 / 390 两个宽度
```

`frontend/netlify.toml` 和 `dist-static/_redirects` 只写 SPA 回退：未打包的 `/demo/*` 返回 404，不会退回首页。本地默认构建（`dist/`）和 `scripts/sp test` 的行为不受这个开关影响。

## 安全、隐私与红线

**密钥**
- 只写变量名，值放本地 `.env`（不入库）。前端不出现任何密钥。
- 服务端日志和评委请求日志对令牌、签名参数脱敏（替换为 `***`），有单元测试和独立验收断言。

**角色与权限**
- 设计师：首次打开产品时自动创建匿名会话（Bearer 令牌存在浏览器 localStorage），只能看到自己的项目；访问他人资源一律 404。
- 评委：`/judge` 的公开材料无需登录。「一键加载演示」会创建隔离的演示会话（复制样本项目，带演示 ID），只能重置本次演示，且需输入 RESET。
- 管理：只能用 `STREETPRINT_ADMIN_TOKEN`，界面不暴露管理入口。
- 文件下载：签名 URL（HMAC，密钥在 `var/<env>/secret.key`，已 gitignore）或所有者令牌。
- 上传：按文件头只放行 JPEG / PNG / WebP，单个 ≤ 15 MB，必须可解析，短边 ≥ 64 px。临时文件到期清理。
- 本地版的 API 和前端只绑定 `127.0.0.1`，外部主机无法访问。

**素材红线**
- 图案只来自三处：本机程序绘制（自有）；评委或设计师上传的自有拍摄、可核实的公有领域素材（需填写依据）；授权后的 AI 生成（自动标识）。
- `docs/design/*.png` 是交接视觉参考，不作为任何生产素材。
- 每件来源都记录哈希、作者或工具、许可或生成凭证、来源路径、取得时间、使用范围、AI 标识及位置、原貌审核与复核人。缺证据或原貌待复核时，预检阻止，正式出稿返回 409 `EXPORT_BLOCKED` 并逐件列出原因。
- AI 标识：AI 方案在版本、卡片、来源表和印面右下角安全区内都标「AI 生成」；程序生成标「程序生成 · 非 AI」；混合时标「混合：n 套 AI 生成 · m 套程序生成」。
- 生成图不是史料。涉及建筑的方案必须由人对照可靠依据复核原貌后才能生产。视觉自检只是辅助提示，系统不会代人通过复核。

**演示数据**
- 样本库由程序按 `docs/fixtures/briefs.json` 的主题预生成，标注「样本 · 预生成」。
- 评委视频 22-08 里的原貌复核是演示操作员按流程填写的，只是流程演示，不代表对真实建筑的正式复核。
- 测试报告里的判定是自动比对或待人工确认的结果，不是老师打分。

## 依赖与许可

| 依赖 | 来源 | 大小（本机） | 许可 |
| --- | --- | --- | --- |
| Python 包（`backend/requirements.lock`：FastAPI、uvicorn、Pydantic、SQLAlchemy、Alembic、Pillow、NumPy、ReportLab、httpx、python-multipart；测试用 pytest、pypdf、pypdfium2、jsonschema） | PyPI | `.venv` 约 84 MB | MIT / BSD / Apache-2.0 / HPND（Pillow）/ BSD（ReportLab） |
| npm 包（`frontend/package-lock.json`：React、react-router-dom、lucide-react、Vite、TypeScript、@playwright/test、pdf-lib、JSZip） | npm registry | `node_modules` 约 151 MB | MIT / ISC / Apache-2.0；JSZip 选用 MIT |
| three 0.187.0（3D 样机预览，懒加载）、@types/three 0.187.0（开发） | npm registry | 安装约 23 MB（另 @types/three 4.7 MB）；构建后独立分块 570 kB（gzip 146 kB），首屏包不变 | MIT |
| 字体 ZCOOL XiaoWei Regular | google/fonts，`scripts/sp init` 下载并校验 SHA-256 | 6.3 MB | SIL OFL 1.1（[backend/assets/fonts/OFL.txt](backend/assets/fonts/OFL.txt)） |
| 浏览器 | 本机已装的 Google Chrome | — | 不随仓库分发 |
| imageio-ffmpeg 0.6.0（内置 ffmpeg 7.1 arm64，只用于录制评委视频） | PyPI，装在项目内 `.venv-video/`（不入库） | wheel 21 MB，安装后约 47 MB | BSD-2-Clause（内置 ffmpeg 为 GPL 构建，只在本机生成视频，不随产品分发） |

未安装系统级软件。

<a id="8-依赖安全审计与残余风险2026-12-19"></a>

### 依赖安全审计（2026-12-19）

审计方式（「级别」取自 npm advisory 与 OSV）：前端用 `npm audit`；后端用 `pip-audit 2.9.0` 扫描 `.venv` 的 site-packages，pip-audit 装在临时目录，不进项目依赖。

**已升级**：只升到不跨主版本、且仍支持 Python 3.9 的版本，随后全量回归，结果见 [evidence/test-report.md](evidence/test-report.md)。

| 包 | 旧 → 新 | 消除的公告 |
| --- | --- | --- |
| vite | 5.4.11 → 5.4.21 | 5.4.12～5.4.21 回补的开发服务器修复（`server.fs` 访问限制绕过等） |
| @playwright/test、playwright | 1.49.1 → 1.66.1 | 浏览器下载不校验证书（high；本项目用本机 Chrome，不下载浏览器） |
| react-router、react-router-dom（@remix-run/router） | 6.28.0 → 6.30.6（1.21.0 → 1.23.4） | @remix-run/router ≤ 1.23.2 的 high 公告 |
| fastapi | 0.115.14 → 0.128.8 | 本身无公告；放开 starlette 的版本上限 |
| starlette | 0.46.2 → 0.49.3 | 修复版本为 0.47.2、0.49.1 的两条 |
| pillow | 11.2.1 → 11.3.0 | 修复版本为 11.3.0 的一条（支持 Python 3.9 的最后版本） |
| annotated-doc（fastapi 新增依赖） | — → 0.0.5 | MIT |

**残余公告**：暂不升级的原因有两类，一是需要跨主版本，二是修复版本要求 Python ≥ 3.10（本机是 macOS 自带的 Python 3.9.6，已于 2025-10 停止维护）。下表「能否被利用」基于两个已核实的事实：`scripts/sp` 和 `vite.config.ts` 都只绑定 `127.0.0.1`；上传先按文件头只放行 JPEG / PNG / WebP，再交给 Pillow 解码（`backend/app/api/routes.py`），单个 ≤ 15 MB 且需要会话。

| 包（当前版本） | 级别（条数） | 修复需要 | 本项目能否被利用 | 暂不升级原因 |
| --- | --- | --- | --- | --- |
| vite 5.4.21（含 esbuild 0.21.5） | critical 1（`.map` 路径穿越；另两条 launch-editor 问题仅影响 Windows）；esbuild moderate 1 | vite 8 | 只涉及开发服务器，且只绑定本机。esbuild 那条针对其自带的 serve 模式，vite 只把 esbuild 当编译器用 | 跨 3 个主版本，配置、插件与 Node 要求都变 |
| react-router / react-router-dom 6.30.6 | high 1 / moderate 1（反斜杠开放重定向、SSR 水合 `deserializeErrors`、`redirect()` 制表符绕过） | v7 | 不可利用：只用声明式 `<BrowserRouter>`，没有数据路由、SSR 或 loader 里的 `redirect()`；所有 `navigate()` 与 `<Link to>` 的目标都是常量（`/`、`/judge`、`/?tab=create&new=1`），URL 参数 `project`、`tab` 只当状态读 | v6 → v7 主版本迁移 |
| pillow 11.3.0 | 59 条：critical 6、high 35、moderate/medium 18 | 12.x / 13.0（Python ≥ 3.10） | 部分可达：已登录的本机用户上传特制 JPEG/WebP 可能触发解码器缺陷；McIdas、FlashPix、TIFF、EPS 路径被文件头过滤挡住，本项目也不写 TIFF。另外会解码 SAIG 返回的图 | 需要升级 Python |
| python-multipart 0.0.20 | 6 条：high 3、moderate 1、low 2 | ≥ 0.0.22（Python ≥ 3.10） | 「任意文件写」需要非默认配置，本项目用 FastAPI 默认的 `UploadFile`，不适用。查询串与分段头的 CPU / 内存耗尽只有本机能触发 | 需要升级 Python |
| starlette 0.49.3 | 5 条：high 2、moderate 2、low 1 | 1.x（Python ≥ 3.10） | BadHost 路径校验绕过不适用：鉴权按路由依赖做，不按路径，`request.url.path` 只用于日志。表单 `max_fields` 耗尽只有本机能触发。StaticFiles 的 Windows 问题不适用：未使用 StaticFiles，也不是 Windows | 需要升级 Python |
| anyio 4.12.1 | critical 1（TLSStream 的 IDNA 2003 主机名编码）、moderate 1（进程池） | 4.14.2（Python ≥ 3.10） | 不可利用：未使用 TLSStream 与进程池；SAIG 客户端用同步 `httpx.Client` | 需要升级 Python |
| pypdf 5.7.0 | 67 条：high 20、moderate 43、low 4 | 6.x | 不可利用：只在评委执行器（`services/judge.py`）和测试里解析本系统刚生成的 PDF，从不解析用户提供的 PDF | 主版本升级；独立核验的解析逻辑要重新验证 |
| pytest 8.4.1 | moderate 1 | 9.0.3 | 仅测试工具 | 主版本升级 |
| pip 26.0.1 / setuptools 58.0.4 | pip moderate 4；setuptools high 3、moderate 1、low 1 | pip 26.2 / setuptools 84（Python ≥ 3.10） | 只是 venv 的安装工具，运行时不加载 | 需要升级 Python |

结论：后端只在本机运行（线上是不含后端的静态站）。在这个前提下，react-router、anyio、pypdf、python-multipart 的文件写入、starlette 的 BadHost 都不可利用；仍可达的是 Pillow 解码缺陷和 multipart / 表单资源耗尽，且只有本机已登录用户能触发。

## 已知限制

- CMYK / ICC / PDF/X 没有接入真实转换。色彩输出 sRGB，界面已禁用相关选项并说明，交印厂时按其 ICC 转换。
- 还没有实物打样（裁切、纸张、印花、冰箱贴），需要用 ZIP 里的 `print/*.pdf` 交印厂验证。
- 建筑原貌对照和图案商业吸引力只能由人判断。「咸安坊」三套 AI 方案的原貌复核需要有资质的人员对照可靠依据完成，系统不会代为通过。
- 浏览器只测了 Chrome，Safari、Firefox 未测。
- 数据库是单机 SQLite，没有做 PostgreSQL 适配。
- 运行时是 Python 3.9，部分依赖公告暂时修不了。部署后端或多人共用之前，必须先升级到 Python 3.11+，再升级 pillow 13、python-multipart、starlette 1.x、anyio，迁移到 vite 8 与 react-router 7，然后重新审计、全量回归。
- SAIG 费用按网关计价，本仓库查不到单价。
- 火山方舟按张计费，账户需要有余额。欠费时出图返回 403，界面提示账户欠费、需到火山方舟控制台充值；本服务不会代为充值。
- 只给图像模型一个主题名、不填元素时，模型可能不认识这个名字，画成泛泛的街景。界面会提示先用「AI 拆解元素建议」或手写几个元素。
- 线上演示版只读，不含后端，不调用模型，而且仍是 `60c6178` 的旧快照，见「线上演示版」。公开评委模式（`scripts/sp start-public`）只在本机可用，还没有对外开放。

### 有意不做

以下几项评估后决定不做，不是遗漏：

- **代人通过建筑原貌复核**：视觉自检只作辅助提示；原貌复核必须由人对照可靠依据完成，系统不会代为通过。
- **AI 失败时悄悄换成程序生成**：创作页两家出图服务都失败时任务失败并写明原因；评委实测降级时结果里写明「非 AI」。
- **在线上回放生成或导出结果**：线上静态版拒绝一切写操作，输入任何主题都不会返回预置图案。
- **放大 AI 原图凑分辨率**：AI 像素只 1:1 或缩小，预检算出的有效 ppi 是真实的。
- **假装做了 CMYK / PDF/X 转换**：没有真实转换前，界面禁用相关选项，输出 sRGB，交印厂按其 ICC 转换。

## 鸣谢

- [马善政毛笔楷书 Ma Shan Zheng](https://github.com/googlefonts/mashanzheng)：本页题图和预览卡的标题用字，SIL Open Font License 1.1。
- [思源黑体 Noto Sans SC](https://github.com/notofonts/noto-cjk)：本页题图和预览卡的正文用字，SIL Open Font License 1.1。
- [站酷小薇 ZCOOL XiaoWei](https://github.com/google/fonts/tree/main/ofl/zcoolxiaowei)：生产 PDF 和程序生成图案里的文字，SIL Open Font License 1.1。
- [three.js](https://github.com/mrdoob/three.js)：三品类 3D 样机预览，MIT。
- FastAPI、SQLAlchemy、Alembic、Pillow、ReportLab、pypdf、pypdfium2、React、Vite、pdf-lib、JSZip、Playwright 等开源项目，版本与许可见「依赖与许可」。
- SAIG 黑客松提供的大模型接口（qwen-image-2.0、qwen4-max）；火山方舟图像接口（Seedream 4.0）作为出图备用。
- 赛题发单方江岸区墨以文化和验收导师席 T04 提供的题面与交接包（[BRIEF.md](BRIEF.md)、`docs/design/`、`docs/fixtures/`）。

## 附录

### 交接原件

以下是赛题交接包里的文件，保留未改：
- [docs/index.html](docs/index.html)：离线评审页。可直接打开，或 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`。
- `docs/design/01.png`～`05.png`：五个主画面的交接视觉参考，不是实测截图。
- [figma-map.json](figma-map.json)、`docs/fixtures/*`、[tests/verify.py](tests/verify.py)。
- [BRIEF.md](BRIEF.md)（题面）、[JUDGE.md](JUDGE.md)（评委手册）。
- [Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3)，只读参考。

根目录的 [CLAUDE.md](CLAUDE.md)、[COORDINATOR.md](COORDINATOR.md) 是开发任务书原件。

### 关键截图

真实应用截图（不是设计稿）。截图拍摄于 2026-12-19 下午，当时创作页默认「本地程序化生成」，所以 01–05 的三套方案是程序生成（图中标「程序生成 · 非 AI」）；真实 AI 生成的三套方案见「01 SAIG AI 三套方案」。现在默认生成方式是 SAIG AI（另可选火山方舟），截图没有重拍。

| 画面 | 截图 |
| --- | --- |
| 01 图案创作（程序生成 · 非 AI，拍摄时的默认） | [evidence/01-图案创作.png](evidence/01-图案创作.png) |
| 01 SAIG AI 三套方案（真实 AI 生成） | [evidence/saig/business-01-ai-designs.png](evidence/saig/business-01-ai-designs.png) |
| 02 商品套用 | [evidence/02-商品套用.png](evidence/02-商品套用.png) |
| 03 印刷检查 | [evidence/03-印刷检查.png](evidence/03-印刷检查.png) |
| 04 素材来源 | [evidence/04-素材来源.png](evidence/04-素材来源.png) |
| 05 打样导出 | [evidence/05-打样导出.png](evidence/05-打样导出.png) |
| 06 评委专页 | [evidence/06-评委专页.png](evidence/06-评委专页.png) |

3D 样机各宽度截图在 `evidence/motion/`，SAIG 真实联调证据在 `evidence/saig/`。

### 评委演示视频的录制

本机分段录制了 9 段视频：00 技术架构与目录，22-01～22-08 对应评委逐题实测。

```bash
VIDEO_AI_PROJECT=prj_… scripts/sp video   # 豆包旁白 → 开发栈实机录屏 → 合成字幕，输出 evidence/video/
```

- 录制不调用 SAIG 生成。22-01 复看的是已用 SAIG 生成的「咸安坊」项目。
- mp4 不入库；字幕 `.srt`、`index.json` 和时长、哈希清单在 `evidence/video/`，见 [evidence/video/README.md](evidence/video/README.md)。
- 流程、讲解词和配音说明见 [scripts/video/README.md](scripts/video/README.md)。
