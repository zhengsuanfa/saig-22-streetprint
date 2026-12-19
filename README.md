# 街印 · 老街文创图案设计助手（SAIG #22）

**T04 文化创意与内容 · 江岸区墨以文化**　面向设计师与印前人员的文创设计台：输入江岸主题 → 三套不同构图的图案 → 同一几何变换套到明信片 / 帆布袋印花区 / 冰箱贴 → 印刷预检（出血、安全区、分辨率、来源、AI 标识、建筑原貌）→ 9 份独立生产 PDF + 来源表 + 校验和打包。

本地可运行版本，**不部署、不推送**。产品首页 `http://127.0.0.1:5122/`，评委专页 `http://127.0.0.1:5122/judge`，API `http://127.0.0.1:8122/api/v1/`。

| 文档 | 内容 |
| --- | --- |
| [docs/api.md](docs/api.md) | 接口清单、错误码、可运行的 curl 示例；OpenAPI 实时见 `/api/v1/openapi.json`、`/api/v1/docs` |
| [docs/motion.md](docs/motion.md) | 动效与 3D 样机预览：three.js 版本与许可、包体增量、降级与暂停策略、测试 |
| [docs/saig.md](docs/saig.md) | SAIG 大模型接入：改动文件、配置与切换模型、调用示例、网关兼容性实测、错误分类与重试、真实 API 测试结果与调用次数 |
| [docs/acceptance-matrix.md](docs/acceptance-matrix.md) | 验收矩阵（考题 / 红线 / 主画面 / 接口 → 测试编号 → 自动或人工） |
| [docs/control-matrix.md](docs/control-matrix.md) | 每个按钮：控件 → 方法 + URL → 请求/响应 → 数据库/文件 → 异常 → 测试编号 |
| [docs/demo-script.md](docs/demo-script.md) | 5 分钟演示稿与现场失败备用方案 |
| [scripts/video/README.md](scripts/video/README.md) | 评委演示视频：00 技术架构与目录 + 22-01～22-08 逐题实机录屏与讲解配音（`scripts/sp video`，输出 `evidence/video/`） |
| [evidence/](evidence/) | 真实应用截图 01–05（另附 06 评委页）、[脱敏测试报告](evidence/test-report.md)、`evidence/saig/` SAIG 真实联调证据；`evidence/test-runs/` 为本机测试日志，不入库 |
| [JUDGE.md](JUDGE.md) · [BRIEF.md](BRIEF.md) | 评委手册、题面（交接原件，未改） |

## 1. 从新工作副本开始

前置：macOS / Linux，`python3` ≥ 3.9，Node ≥ 18（本机 `~/.local/node/bin` 也会被脚本自动加入 PATH），浏览器测试使用本机 Google Chrome（Playwright `channel: chrome`，不下载浏览器）。

```bash
git clone https://github.com/zhengsuanfa/saig-22-streetprint && cd saig-22-streetprint && git checkout feat/saig-22
```

```bash
scripts/sp init        # 建 .venv 装锁定依赖、下载并校验字体、npm ci、迁移开发库并载入样本、生成 .env
```

```bash
scripts/sp start       # 开发环境：API 8122 + worker + 前端 5122（日志 var/dev/logs）
```

```bash
scripts/sp status      # 查看 dev / test 两套环境的 /ready
```

```bash
scripts/sp stop        # 停止开发环境
```

```bash
scripts/sp reset-demo  # 只清除所有「评委演示」会话的数据（设计师数据和样本不动）
```

```bash
scripts/sp test        # 全量：静态交接检查 → pytest（单元/API 契约/集成/独立验收/盲测）→ 隔离测试栈 6122/9122 上的 Playwright
```

```bash
scripts/sp test-real   # 真实 SAIG 联调：后端 6 项 + 浏览器「只回复 SAIG OK」；未配置时报告 BLOCKED，不伪造结果
```

```bash
scripts/sp clean-test  # 停止测试栈并删除 var/test、var/test-pytest
```

```bash
VIDEO_AI_PROJECT=prj_… scripts/sp video   # 评委演示视频：豆包旁白 → 开发栈实机录屏 → 合成字幕，输出 evidence/video/（不调用 SAIG 生成；22-01 复看已有 AI 项目）
```

数据都在 `var/<环境>/`（SQLite `streetprint.db`、`files/`、`tmp/`、`run/`、`logs/`）。开发与测试分库、分目录、分端口：dev 5122/8122，test 6122/9122，测试用辅助端口只用 7220–7229。重启后项目、版本、文件、签名下载链接仍可读回；worker 意外退出后租约到期（默认 45 s）任务由新 worker 接手。

## 2. 架构与取舍

- **前端** React 18 + TypeScript + Vite（`frontend/`），唯一的 API 客户端 `src/api/client.ts`（`VITE_API_BASE` 可配；超时、GET 退避重试、`Idempotency-Key`）。业务规则只在服务端，前端的几何镜像只用于拖动时的即时反馈，松手后以服务端返回为准。
- **后端** FastAPI + Pydantic + SQLAlchemy 2 + Alembic（`backend/app`）。实体：Project、Revision、Design、DesignVersion、Source、SourceLink、ArchitectureReview、ProductSpec、SpecVersion、Placement、Preflight、Export、Job、File、Owner、AccessToken、JudgeRun。
- **数据库** SQLite（WAL、外键开启、Alembic 迁移 `backend/migrations`）。选择原因：本地单机演示、零安装、可随仓库重建；写接口按资源串行化并有唯一约束兜底（并发冲突返回 409，不会 500）。数据库路径由 `STREETPRINT_DATA_DIR` 决定；改用 PostgreSQL 需替换 `backend/app/db.py` 中的 SQLite 连接与 pragma（本版未做）。
- **任务** 数据库队列 + 独立 worker 进程（`python -m app.worker`）：租约、心跳、指数退避（≤30 s）、协作取消、幂等键、重复提交拦截、租约过期恢复。
- **图像生成** 两个提供方，严格区分：
  - `procedural`（默认、始终可用）：本机确定性程序绘制，朱砂木刻 / 蓝晒立面 / 窗格图案三种**构图不同**的版式，seed 可复现，标注「程序生成 · 非 AI」，来源类型为自有。
  - `saig`（AI，已接通 SAIG 网关）：统一模型服务 `backend/app/services/saig.py`（文本 / 结构化 / 视觉 / 图像、并发与限流、错误分类、有上限的退避重试、请求 ID 审计、脱敏），`compose.py` 把 2048 px 原图合成印刷母版（AI 像素不放大）。三套方案标「AI 生成」，每套登记「AI 原图 + 印刷母版」两条来源，涉及建筑仍须人工原貌复核。评委演示默认不调用收费生成（`STREETPRINT_ALLOW_JUDGE_AI=0`），可做「只回复 SAIG OK」连通自检。详见 [docs/saig.md](docs/saig.md)。
  - `test-stub`：只在 `STREETPRINT_ENV=test` 下存在，用于测试 AI 标识链路，生产/开发环境请求会被拒绝。
- **PDF** ReportLab 生成；mm 建模，1 pt = 25.4/72 mm；TrimBox = 成品，BleedBox = 成品 + 出血，MediaBox 外扩放裁切标记和版心说明；位图正好铺满 BleedBox，像素 ≥ ceil(含出血 mm × dpi / 25.4)；校对稿另出，带出血/裁切/安全线与关键内容框，生产稿不含参考线、样机或界面。色彩输出 sRGB，**CMYK / ICC / PDF/X 未接入真实转换，界面已禁用并说明**。
- **校验** 生成器之外的库独立复核：pytest 用 pypdf + pypdfium2，浏览器端到端用 pdf-lib + JSZip。

## 3. 环境变量（`.env.example` 只有变量名与无敏感意义的示例值）

| 变量 | 作用 |
| --- | --- |
| `STREETPRINT_ENV` | `dev` / `test`（测试桩与故障演练只在 test 或评委演示中可用） |
| `STREETPRINT_HOST` / `STREETPRINT_PORT` | API 监听地址与端口 |
| `STREETPRINT_DATA_DIR` | 数据目录，默认 `var/<env>` |
| `STREETPRINT_ADMIN_TOKEN` | 管理令牌（可留空 = 无管理入口） |
| `STREETPRINT_CORS_ORIGINS` | 允许的前端源 |
| `SAIG_BASE_URL` / `SAIG_API_KEY` | SAIG 网关地址与密钥（只在服务端使用，不进前端/日志/报告；为空时 `sp start` 静默尝试钥匙串，失败 = 未配置） |
| `SAIG_MODEL` / `SAIG_VISION_MODEL` / `SAIG_IMAGE_MODEL` / `SAIG_IMAGE_SIZE` | 文本 / 视觉 / 图像模型与图像尺寸（默认 `qwen4-max` / 同文本 / `qwen-image-2.0` / `2048x2048`）；改值后重启即切换模型 |
| `SAIG_TIMEOUT_S` / `SAIG_IMAGE_TIMEOUT_S` / `SAIG_MAX_CONCURRENCY` / `SAIG_RATE_PER_MIN` / `SAIG_MAX_RETRIES` / `SAIG_VISION_CHECK` | 超时、并发、每分钟上限、文本重试上限、生成后视觉自检开关 |
| `STREETPRINT_ALLOW_JUDGE_AI` | 评委演示是否允许调用收费 AI，默认 0 |
| `DOUBAO_TTS_API_KEY` / `DOUBAO_TTS_MODEL` / `DOUBAO_TTS_VOICE` / `DOUBAO_TTS_SPEED` | 仅本机录制评委演示视频时的旁白（豆包语音合成 `doubao-seed-tts-3.0`，`scripts/video/tts.py` 读取；产品与后端不使用）；为空时视频用 macOS 本机语音 |

**真实服务联调**（SAIG 已授权并配置）：`scripts/sp start` → `scripts/sp test-real`。它包含两部分：
- 后端真实联调 6 项，约 7 次请求，在独立的 `var/test-real` 数据目录。
- 浏览器经本后端发「只回复 SAIG OK」，需开发环境在运行，1 次极小调用。

证据写到 `evidence/saig/`。完整业务链路（三套 AI 方案 → 校验包，约 3 次图像 + 3–6 次视觉）需显式运行：`cd frontend && SAIG_REAL_BUSINESS=1 npx playwright test -c playwright.real.config.ts business.spec.ts`。默认 `scripts/sp test` 不调用任何付费接口：测试环境忽略 `.env`，只有本机假网关或注入的假传输。2026-12-19 实测结果与调用次数见 [docs/saig.md](docs/saig.md#7-真实-api-测试结果2026-12-19)。

## 4. 角色与权限

- 设计师：首次打开产品自动创建匿名会话（Bearer 令牌存浏览器 localStorage），只看得到自己的项目；访问他人资源一律 404。
- 评委：`/judge` 公开材料无需登录；「一键加载演示」创建隔离演示会话（复制样本项目，带演示 ID），只能重置本次演示（需输入 RESET）。
- 管理：仅 `STREETPRINT_ADMIN_TOKEN`；界面不暴露管理入口。
- 文件下载：签名 URL（HMAC，`var/<env>/secret.key`，已 gitignore）或所有者令牌；上传按文件头判断类型（JPEG/PNG/WebP）、≤ 15 MB、可解析、≥ 64 px；临时文件到期清理。日志对令牌与签名脱敏。

## 5. 依赖、来源与许可

| 依赖 | 来源 | 大小（本机） | 许可 |
| --- | --- | --- | --- |
| Python 包（`backend/requirements.lock`：FastAPI、uvicorn、Pydantic、SQLAlchemy、Alembic、Pillow、NumPy、ReportLab、httpx、python-multipart；测试 pytest、pypdf、pypdfium2、jsonschema） | PyPI | `.venv` 约 84 MB | MIT / BSD / Apache-2.0 / HPND（Pillow）/ BSD（ReportLab） |
| npm 包（`frontend/package-lock.json`：React、react-router-dom、lucide-react、Vite、TypeScript、@playwright/test、pdf-lib、JSZip） | npm registry | `node_modules` 约 151 MB | MIT / ISC / Apache-2.0；JSZip 选用 MIT |
| three 0.187.0（3D 样机预览，懒加载）· @types/three 0.187.0（开发） | npm registry | 安装约 23 MB（另 @types/three 4.7 MB）；构建后独立分块 570 kB（gzip 146 kB），首屏包不变 | MIT |
| 字体 ZCOOL XiaoWei Regular | google/fonts（`scripts/sp init` 下载，SHA-256 `a42b6201…7ff1` 校验） | 6.3 MB | SIL OFL 1.1（`backend/assets/fonts/OFL.txt`） |
| 浏览器 | 本机已装 Google Chrome | — | 不随仓库分发 |
| imageio-ffmpeg 0.6.0（内置 ffmpeg 7.1 arm64，仅录制评委视频用） | PyPI，装在项目内 `.venv-video/`（不入库） | wheel 21 MB，安装后约 47 MB | BSD-2-Clause（内置 ffmpeg 为 GPL 构建，只在本机生成视频，不随产品分发） |

不使用任何付费服务；未安装系统级软件。

## 6. 素材与红线

- 图案只来自：本机程序绘制（自有）、评委/设计师上传的**自有拍摄**或可核实**公有领域**素材（需填写依据）、以及授权后的 AI 生成（自动标识）。`docs/design/*.png` 是交接视觉参考，**不作为任何生产素材**。
- 每件来源记录：哈希、作者/工具、许可或生成凭证、来源路径、取得时间、使用范围、AI 标识及位置、原貌审核与复核人。缺证据或原貌待复核 → 预检阻止 → 拒绝正式出稿（409 `EXPORT_BLOCKED`，逐件列原因）。
- 生成图不是史料：涉及建筑的方案必须人工对照可靠依据复核后才可生产。

## 7. 交接原件

`docs/index.html`（离线评审页，可直接打开或 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`）、`docs/design/01–05.png`、`figma-map.json`、`docs/fixtures/*`、`tests/verify.py` 均保留未改。[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3)只读参考。

## 8. 依赖安全审计与残余风险（2026-12-19）

审计方式如下，「级别」取自 npm advisory 与 OSV：
- 前端：`npm audit`。
- 后端：`pip-audit 2.9.0 --path .venv/lib/python3.9/site-packages`。pip-audit 装在临时目录，不进项目依赖。

**已升级。** 只升到不跨主版本、且仍支持本机 Python 3.9 的版本，随后全量回归，结果见 [evidence/test-report.md](evidence/test-report.md)：

| 包 | 旧 → 新 | 消除的公告 |
| --- | --- | --- |
| vite | 5.4.11 → 5.4.21 | 5.4.12～5.4.21 回补的开发服务器修复（`server.fs` 访问限制绕过等） |
| @playwright/test、playwright | 1.49.1 → 1.66.1 | 浏览器下载不校验证书（high；本项目用本机 Chrome，不下载浏览器） |
| react-router、react-router-dom（@remix-run/router） | 6.28.0 → 6.30.6（1.21.0 → 1.23.4） | @remix-run/router ≤ 1.23.2 的 high 公告 |
| fastapi | 0.115.14 → 0.128.8 | 本身无公告；放开 starlette 的版本上限 |
| starlette | 0.46.2 → 0.49.3 | 修复版本为 0.47.2、0.49.1 的两条 |
| pillow | 11.2.1 → 11.3.0 | 修复版本为 11.3.0 的一条（这是支持 Python 3.9 的最后版本） |
| annotated-doc（fastapi 新增依赖） | — → 0.0.5 | MIT |

**暂不升级的残余公告。** 原因有两类：
- 需要主版本升级（按约定不做）。
- 修复版本要求 Python ≥ 3.10。本机是 macOS 自带的 Python 3.9.6，已于 2025-10 停止维护；本轮不升级 Python，由主控决定。

以下「能否被利用」都基于已核实的事实：
- `scripts/sp` 用 `--host 127.0.0.1` 启动 uvicorn 与 vite，`vite.config.ts` 的 server / preview 也是 `127.0.0.1`。服务只能从本机访问。
- 上传先按文件头只放行 JPEG/PNG/WebP，然后才交给 Pillow 解码（`backend/app/api/routes.py`），单个文件 ≤ 15 MB，且需要会话。

| 包（当前版本） | 级别（条数） | 修复需要 | 本项目能否被利用 | 暂不升级原因 |
| --- | --- | --- | --- | --- |
| vite 5.4.21（含 esbuild 0.21.5） | critical 1（`.map` 路径穿越；另有两条 launch-editor 问题，仅影响 Windows）；esbuild moderate 1 | vite 8 | 只涉及开发服务器，且只绑定本机，外部主机无法访问。esbuild 那条针对 esbuild 自带的 serve 模式，vite 只把 esbuild 当编译器用 | 跨 3 个主版本，配置、插件与 Node 版本要求都变 |
| react-router 6.30.6 / react-router-dom 6.30.6 | high 1 / moderate 1（Link/useNavigate 的反斜杠开放重定向、SSR 水合 `deserializeErrors`、`redirect()` 制表符绕过） | v7 | 不可利用：只用声明式 `<BrowserRouter>`，没有数据路由、SSR 或 loader 里的 `redirect()`；所有 `navigate()` 与 `<Link to>` 的目标都是常量（`/`、`/judge`、`/?tab=create&new=1`），URL 参数 `project`、`tab` 只当状态读，不作为跳转目标 | v6 → v7 主版本迁移 |
| pillow 11.3.0 | 59 条：critical 6、high 35、moderate/medium 18 | 12.x / 13.0（Python ≥ 3.10） | 部分可达：已登录的本机用户上传特制 JPEG/WebP，可能触发解码器缺陷。McIdas、FlashPix、TIFF、EPS（Ghostscript）路径被文件头过滤挡在外面；本项目也不写 TIFF。另外会解码 SAIG 网关返回的图 | 需要升级 Python |
| python-multipart 0.0.20 | 6 条：high 3、moderate 1、low 2 | ≥ 0.0.22（Python ≥ 3.10） | 「任意文件写」需要非默认配置，本项目用 FastAPI 默认的 `UploadFile`，不适用。查询串与分段头的 CPU / 内存耗尽只有本机能触发 | 需要升级 Python |
| starlette 0.49.3 | 5 条：high 2、moderate 2、low 1 | 1.x（Python ≥ 3.10） | BadHost 路径校验绕过不适用：鉴权按路由依赖做，不按路径；`request.url.path` 只用于日志。表单 `max_fields` 耗尽只有本机能触发。StaticFiles 的 Windows 问题不适用：未使用 StaticFiles，也非 Windows | 需要升级 Python |
| anyio 4.12.1 | critical 1（TLSStream 的 IDNA 2003 主机名编码）、moderate 1（进程池） | 4.14.2（Python ≥ 3.10） | 不可利用：未使用 anyio 的 TLSStream 与进程池；SAIG 客户端用同步 `httpx.Client` | 需要升级 Python |
| pypdf 5.7.0 | 67 条：high 20、moderate 43、low 4 | 6.x | 不可利用：只在评委执行器（`services/judge.py`）和测试里解析本系统刚生成的 PDF，从不解析用户提供的 PDF | 主版本升级；独立核验的解析逻辑需要重新验证 |
| pytest 8.4.1 | moderate 1 | 9.0.3 | 仅测试工具 | 主版本升级 |
| pip 26.0.1 / setuptools 58.0.4 | pip moderate 4；setuptools high 3、moderate 1、low 1 | pip 26.2 / setuptools 84（Python ≥ 3.10） | 只是 venv 的安装工具，运行时不加载 | 需要升级 Python |

**结论。** 在「本机运行、不部署」的约束下：
- react-router、anyio、pypdf、python-multipart 的文件写入、starlette 的 BadHost 都不可利用。
- 仍可达的是 Pillow 解码缺陷，以及 multipart / 表单的资源耗尽，而且只有本机已登录用户能触发。

在部署或多人共用之前，必须先：
- 把运行时升级到 Python 3.11+，再升级 pillow 13、python-multipart、starlette 1.x、anyio；
- 迁移到 vite 8 与 react-router 7；
- 然后重新审计、全量回归。

## 9. 线上静态演示版（只读）

这是一个公开的只读演示站，用来给没有本地环境的人浏览。它不是产品本身，产品需要在本地运行。

- 线上地址：https://saig-22-streetprint.netlify.app 。2026-12-19 部署，Netlify 站点 ID `f0eded9f-1396-454c-93ee-4a49d45001ff`，部署内容对应提交 `60c6178`。
- 线上检查：在 1440 和 390 两个宽度下都通过。横幅可见，控制台无报错，没有请求本机后端、模型网关或 `/api`；未打包的文件返回 404。截图在 [evidence/deploy/](evidence/deploy/)。

**线上版本的行为：**
- 构建时打开开关 `VITE_STATIC_DEMO=1`。前端不连接任何后端，只读取 `/demo/` 下的预置快照。
- 每页顶部有固定横幅：「线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）」。
- 本地默认构建（`dist/`）和 `scripts/sp test` 的行为不变。

| 线上能看到的（预置快照） | 只有本地运行才有 |
| --- | --- |
| 「咸安坊」三套 SAIG AI 方案，带「AI 生成」标识，以及生成记录（模型、seed、上游请求 ID、自检结论） | 新建项目、生成或重试方案（程序生成与 SAIG） |
| 商品套用页，含 9 个品类与方案组合的预览，以及 3D 预览 | 改缩放、位移、锁定等写操作（线上会明确提示「演示版不支持」） |
| 印刷检查页、预检结果：建筑原貌待人工复核 | 生成校对稿、重新预检 |
| 素材来源表与凭证 | 上传素材、补证据、原貌复核 |
| 打样导出：正式导出被拒的 409，重放的是本地真实运行时的拒绝，并逐件列出原因 | 实际导出、下载约 98 MB 的打样 ZIP |
| 评委专页：题面、状态快照、8 题、测试材料下载 | 加载演示、单题实测、批量重测、报告导出 |

**快照怎么来的：** 由真实 Chrome 打开本地开发栈上的真实页面录制，不手写数据。总量约 40 MB。
- 印刷母版（每张 11–12 MB）只放缩小的显示预览；下载原图时提示「本地运行可得」。
- 体积超出预算的 PDF 和 ZIP 同样只提示本地可得，不会把首页内容冒充成文件。

**重新生成与检查：**

```bash
.venv/bin/python scripts/video/with_viewer_token.py prj_9464211543554ffc -- node scripts/capture-static-demo.mjs  # 需开发栈
.venv/bin/python scripts/static_demo_previews.py
cd frontend && scripts/build-static-demo.sh                                   # → frontend/dist-static/（不入库）
STATIC_BASE=<地址> npx playwright test -c playwright.static.config.ts          # 1440 / 390 两个宽度
```

**部署方式：** 只用 Netlify CLI 上传本地已经构建好的目录。
- 不在 Netlify 上构建，不建 Functions，不设环境变量。
- `frontend/netlify.toml` 和 `dist-static/_redirects` 只写 SPA 回退：未打包的 `/demo/*` 返回 404，不会退回首页。
