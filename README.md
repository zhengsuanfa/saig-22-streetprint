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

不使用任何付费服务；未安装系统级软件。

## 6. 素材与红线

- 图案只来自：本机程序绘制（自有）、评委/设计师上传的**自有拍摄**或可核实**公有领域**素材（需填写依据）、以及授权后的 AI 生成（自动标识）。`docs/design/*.png` 是交接视觉参考，**不作为任何生产素材**。
- 每件来源记录：哈希、作者/工具、许可或生成凭证、来源路径、取得时间、使用范围、AI 标识及位置、原貌审核与复核人。缺证据或原貌待复核 → 预检阻止 → 拒绝正式出稿（409 `EXPORT_BLOCKED`，逐件列原因）。
- 生成图不是史料：涉及建筑的方案必须人工对照可靠依据复核后才可生产。

## 7. 交接原件

`docs/index.html`（离线评审页，可直接打开或 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`）、`docs/design/01–05.png`、`figma-map.json`、`docs/fixtures/*`、`tests/verify.py` 均保留未改。[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3)只读参考。
