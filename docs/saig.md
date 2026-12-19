# SAIG 大模型接入说明（#22 街印）

浏览器只调用本项目后端 `/api/v1/*`。后端统一经 `backend/app/services/saig.py` 访问 SAIG（OpenAI 兼容）网关。密钥只在服务端从进程环境或 git 忽略的 `.env` 读取，不进前端、日志、截图、报告或提交。

## 1. 改了哪些文件

| 文件 | 作用 |
| --- | --- |
| `backend/app/services/saig.py`（新） | 统一模型调用服务：文本对话（自定义 system prompt、多轮）、结构化输出（JSON Schema 校验 + 修复上限）、视觉理解、文生图、`/models` 连通校验；并发与限流、超时、错误分类、退避重试上限、requestId 与上游请求 ID、`ai_calls` 审计、脱敏、状态（真实可用 / 上游故障） |
| `backend/app/services/compose.py`（新） | 把 SAIG 原图合成三套印刷母版：A 居中版画、B 蓝晒图纸、C 3×3 窗格平移重复。AI 像素只 1:1 或缩小，**从不放大** |
| `backend/app/services/providers.py` | `saig` 生成路径改走统一服务 + 合成 + 视觉辅助自检；三套构图提示词 |
| `backend/app/services/generation.py` | AI 版本保存「AI 原图」文件，生成两条来源（AI 原图 + 印刷母版），写入 `ai_meta` |
| `backend/app/services/preflight.py` | 新增非阻断的「AI 视觉自检（辅助）」检查项；原貌复核等红线不变 |
| `backend/app/services/exporter.py` | 打样包或校验包附带 AI 原图（`sources/*_ai_raw_*.png`），`manifest.json` 带 AI 摘要 |
| `backend/app/api/ai_routes.py`（新） | `GET /ai/status`、`POST /ai/ping`、`POST /ai/chat`、`POST /ai/projects/{id}/brief` |
| `backend/app/models.py`、`backend/migrations/versions/0002_ai_calls.py`（新） | `ai_calls` 审计表；`design_versions.ai_meta` |
| `backend/app/config.py`、`.env.example` | 集中配置（见下表） |
| `backend/app/api/judge_routes.py`、`serial.py`、`schemas.py`、`main.py` | 评委页完成范围按真实状态显示；版本输出 `aiMeta`；`sk-` 形态脱敏 |
| `frontend/src/ui/SaigPanel.tsx`（新） | SAIG 状态、免费连通校验、「只回复 SAIG OK」连通自检（评委页） |
| `frontend/src/product/CreateTab.tsx`、`ProductApp.tsx`、`ExportTab.tsx` | 选择 SAIG AI 生成并提示费用；「AI 拆解元素建议」；AI 与程序生成分开标注；版本记录显示 AI 原图、上游 ID、自检；被拦截时可导出「校验包（非正式出稿）」 |
| `scripts/sp` | `start` 在 `SAIG_API_KEY` 为空时静默尝试钥匙串项（失败即视为未配置，从不打印）；`test-real` 分为后端真实联调和浏览器链路两部分 |
| `scripts/verify_package.py`（新） | 可复用的独立包检查器（pypdf/pypdfium2） |
| `backend/tests/unit/test_saig_client.py`、`backend/tests/api/test_ai_routes.py`（新）、`backend/tests_real/*`、`frontend/e2e-real/*`（新） | 测试 |

## 2. 配置（只写变量名；值放在服务端 `.env`）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `SAIG_BASE_URL` | — | 网关地址（含 `/v1`） |
| `SAIG_API_KEY` | — | 密钥。为空时 `scripts/sp start` 会按 `SAIG_KEYCHAIN_ACCOUNT` / `SAIG_KEYCHAIN_SERVICE`（进程环境或 `.env`）静默尝试 macOS 钥匙串；两者未设则不读，失败即视为「未配置」，从不打印 |
| `SAIG_MODEL` | `qwen4-max` | 文本模型：连通自检、多轮对话、结构化元素建议 |
| `SAIG_VISION_MODEL` | 同 `SAIG_MODEL` | 视觉模型（生成图辅助自检） |
| `SAIG_IMAGE_MODEL` | `qwen-image-2.0` | 图像模型 |
| `SAIG_IMAGE_SIZE` | `2048x2048` | 网关只接受 `auto` 或 `WIDTHxHEIGHT`。2048 能保证三类商品在默认缩放下 ≥300 ppi；小于 2048 时预检会如实报分辨率不足 |
| `SAIG_TIMEOUT_S` / `SAIG_IMAGE_TIMEOUT_S` | 60 / 120 | 文本 / 图像超时 |
| `SAIG_MAX_CONCURRENCY` | 2 | 同一进程同时进行的 SAIG 请求上限 |
| `SAIG_RATE_PER_MIN` | 20 | 本服务每分钟调用上限，超过返回 503 `UPSTREAM_RATE_LIMITED` 并带 `Retry-After` |
| `SAIG_MAX_RETRIES` | 2 | 文本调用的重试上限（上限 4）。图像不在单次尝试内重试，由任务队列按退避重试，最多 3 次 |
| `SAIG_VISION_CHECK` | 1 | 生成后是否做视觉自检（辅助提示，不替代人工） |

线上或其他环境只需在服务端进程环境设置以上变量。前端无需任何 SAIG 变量。

**切换模型**：改 `SAIG_MODEL`、`SAIG_IMAGE_MODEL` 或 `SAIG_VISION_MODEL`，再运行 `scripts/sp stop && scripts/sp start`。可用模型以评委页「校验连通（免费）」或 `GET /api/v1/ai/status?probe=true` 为准；它调用网关免费的 `GET /models`，并显示所配模型是否在列表中。

## 3. 如何调用（都经本后端）

```bash
B=http://127.0.0.1:8122/api/v1
TOKEN=$(curl -s -X POST $B/sessions -H 'Content-Type: application/json' -d '{"label":"me"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
```

```bash
curl -s "$B/ai/status?probe=true"
```

```bash
curl -s -X POST $B/ai/ping -H "Authorization: Bearer $TOKEN"
```

```bash
curl -s -X POST $B/ai/chat -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"system":"你是简洁的助手","messages":[{"role":"user","content":"记住 7"},{"role":"assistant","content":"好"},{"role":"user","content":"刚才的数字？"}]}'
```

```bash
curl -s -X POST $B/projects/$PID/generations -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"provider":"saig"}'
```

各命令的作用：
- `ai/status?probe=true`：查看状态，并调用一次免费的 `/models`。
- `ai/ping`：连通自检，期望真实回复 `SAIG OK`，返回本服务 requestId 和上游请求 ID。
- `ai/chat`：自定义 system prompt 的多轮对话，仅设计师或管理员可用。
- `generations`（`provider: saig`）：用 SAIG 真实生成三套 AI 方案（异步任务），每套约 1 次图像调用和 1 次视觉自检调用。

结构化输出示例：`POST /ai/projects/{id}/brief`。网关以 `response_format: json_object` 返回，后端用 JSON Schema 校验，最多修复 1 次。仍不合格时返回 502 `UPSTREAM_SCHEMA_INVALID`，不使用未校验内容。

## 4. 网关兼容性实测（2026-12-19，先测后用）

| 能力 | 结果 | 本项目是否使用 |
| --- | --- | --- |
| `GET /models` | 200，17 个模型，含 `qwen4-max`、`qwen-image-2.0`、`qwen-image-2.0-pro`、`qwen-image-3.0-pro`、`wan2.7-image(-pro)` | 是（免费连通校验） |
| `POST /chat/completions` + system + 多轮 | 200 | 是 |
| `response_format: {"type":"json_object"}` | 200，返回 JSON；输出偏长，会被 `max_tokens` 截断 | 是，必经 Schema 校验和修复上限 |
| 视觉（`image_url` data URI）`qwen4-max` | 200，能正确描述图像 | 是（辅助自检） |
| `stream: true` | 200，SSE 正常 | 否（本应用不需要） |
| 工具调用 | 未测 | 否 |
| `POST /images/generations` | `size` 需 `WIDTHxHEIGHT`（`2048*2048` 被拒，400）；`2048x2048` 约 10 s 返回 2048×2048 图像，以短时 URL 返回 | 是 |
| `x-request-id` | `"<网关 id>, <上游 id>"` | 记录在 ai_calls、版本记录、来源表凭证 |

## 5. 错误分类与重试

| 上游情况 | 本服务错误码（HTTP） | 是否重试 |
| --- | --- | --- |
| 401 | `UPSTREAM_AUTH`（502） | 否 |
| 403 | `UPSTREAM_FORBIDDEN`（502） | 否 |
| 400 等 4xx | `UPSTREAM_REJECTED`（502），附脱敏后的上游提示 | 否 |
| 429 | `UPSTREAM_RATE_LIMITED`（503，带 `Retry-After`） | 是，指数退避，尊重 `Retry-After`（≤15 s） |
| 5xx | `UPSTREAM_FAILED`（502） | 是 |
| 超时 | `UPSTREAM_TIMEOUT`（504） | 是 |
| 连接失败 | `UPSTREAM_UNAVAILABLE`（502） | 是 |
| 返回无法解析 | `UPSTREAM_BAD_RESPONSE`（502） | 否 |
| 结构化输出不合格 | `UPSTREAM_SCHEMA_INVALID`（502） | 修复 1 次后停止 |
| 未配置 | `PROVIDER_NOT_CONFIGURED`（409） | — |
| 测试环境未显式开启真实调用 | `PROVIDER_DISABLED`（403） | — |

文本调用最多 1 + `SAIG_MAX_RETRIES` 次，退避 0.8 s、1.6 s…（≤8 s，加抖动）。图像调用在单次任务尝试内不重试，由任务队列重试：最多 3 次，`min(30, 2·1.5^(n-1))` s。版本按状态幂等，重试不会重复计件。

`/ready`、评委页和创作页显示的状态：
- **未配置**：缺 BASE_URL 或 KEY。
- **已配置（尚未实测）**。
- **真实可用**：最近一次真实调用成功。
- **上游故障**：最近一次失败晚于最近一次成功。我方参数错误和本地限流不算上游故障。

## 6. AI 内容与红线

- **AI 标注**：三套 AI 方案的版本、卡片、来源表和印面右下角安全区内都标「AI 生成」。程序生成的方案单独标「程序生成 · 非 AI」。混合时标「混合：n 套 AI 生成 · m 套程序生成」。
- **来源记录**：每套两条来源。
  - AI 原图：模型、SAIG 与上游请求 ID、seed、提示词摘要、SHA-256，文件随包附带在 `sources/`。
  - 印刷母版：由该原图经代码合成，注明「AI 像素 1:1 或缩小、未放大」。
- **分辨率**：母版像素是 AI 内容真实分辨率的上限，预检的有效 ppi 因此如实。2048 px 原图在默认缩放下的有效分辨率：明信片约 497 ppi、帆布袋约 311 ppi、冰箱贴约 1159 ppi。
- **原貌复核**：AI 图不是史料。涉及建筑的 AI 方案默认 `depictsArchitecture = true`，必须人工原貌复核后才能进入生产就绪。视觉自检只做辅助提示（文字、乱码、主体截断），不替代人工。
- **评委演示**：默认实时调用（`STREETPRINT_ALLOW_JUDGE_AI=1`），与设计师会话走同一条 AI 链路和限流；AI 失败时评委实测降级为程序生成并标注。设 0 可关闭。

## 7. 真实 API 测试结果（2026-12-19）

| 测试 | 结果 | 证据 |
| --- | --- | --- |
| `scripts/sp test-real`：后端 6 项（模型列表、SAIG OK、多轮、结构化、1 套真实 AI 图像、错误密钥 401 不重试） | 6/6 通过，本轮 7 次请求（chat 5、image 1、models 1） | `evidence/saig/test-real-backend.json` |
| REAL-01：浏览器 `/judge`「连通自检」→ 本后端 → SAIG | 通过，真实回复 `SAIG OK`，页面未直连任何第三方主机，控制台 0 报错 | `evidence/saig/saig-ok-browser.json`、`saig-ok-panel.png`、`saig-ok-judge.png` |
| REAL-02（需显式 `SAIG_REAL_BUSINESS=1`）：新主题「咸安坊」→ 三套真实 AI 方案 → 预检 → 正式出稿被原貌复核拦截 → 校验包 | 三套 78 s 生成（原图均 2048×2048，母版 3012/3200/3599 px）；预检唯一阻断项是「建筑原貌复核」；正式导出返回 409 `EXPORT_BLOCKED`；校验包 9 份 PDF 经 `scripts/verify_package.py` 独立核验通过 | `evidence/saig/business-run.json`、`business-package-verify.json`、`business-0*.png`；ZIP 在本机 `evidence/test-runs/saig-business/`（约 98 MB，不入库） |
| REAL-02R（复测控制台过滤，**0 次 SAIG 调用**）：`scripts/replay_real02.py prj_9464211543554ffc` 复用 REAL-02 已生成的「咸安坊」项目，只重放浏览器段：打开三套 AI 方案 → 正式出稿 → 校验包 | 通过（30 s）：三套均为「AI 生成」徽标；预检唯一阻断项仍是 `architecture`；正式导出 HTTP 409；控制台里预期的 409 出现 1 次并被过滤，其他报错 0；SAIG 调用计数前后均为 13；新校验包 9 份 PDF，`verify_package.py` 独立核验 PASS | `evidence/saig/business-replay.json`、`business-replay-verify.json` |

REAL-02 的运行记录：
- 只运行过一次（产生费用的那一次），功能断言全部通过。
- 当时末尾的控制台检查把浏览器对预期 409（正式出稿被拒）的日志当成了报错。之后把过滤抽成 `frontend/e2e-real/console.ts`，REAL-02 与 REAL-02R 共用：只排除预期的 409，其他控制台报错仍判失败。
- 过滤修复用 REAL-02R 复测：不再生成，复用同一项目，断言「预期 409 确实出现过且被过滤」「其他报错为 0」「SAIG 调用数不变」，三项都成立。
- REAL-02R 需要以 REAL-02 当时那个一次性浏览器会话的身份打开项目，所以脚本在开发库里为该项目的所有者签发一个 30 分钟的临时令牌（与评委执行器同一套 `AccessToken` 机制）。令牌经环境变量交给 Playwright，不打印，结束后删除；脚本只接受开发库、设计师身份的项目。

**今天实际发往 SAIG 的请求共 40 次**：
- 开发探测 6 次（models 1、image 2，其中 1 次因尺寸格式被网关拒绝、chat 3）。
- `test-real` 后端三轮 16 次（含 2 次故意的错误密钥 401）。
- 浏览器 REAL-01 两次各 1 次。
- REAL-02 共 8 次（image 3、视觉 chat 5：B、C 两套的自检各修复 1 次）。
- 录制评委视频 00（技术架构）时共 8 次「校验连通（免费）」，即 8 次 models 列表请求：上午彩排 3 次，下午 5 次。下午那 5 次里有 4 次是重录：一次修正写死的测试时间，一次修卡片截屏停帧，一次补本地 Git 段，一次因本机高负载时探测超时。超时那次记为 1 次失败调用（`timeout`，1 次尝试），评委页「最近故障」如实显示。
- 22-01 视频没有重新生成：打开的是 REAL-02 已生成的「咸安坊」项目，0 次调用。
- REAL-02R 0 次。

合计 image 7、chat 22、models 11（其中 1 次超时；开发库 `ai_calls` 表逐条可查）。

## 8. 仍需人工或授权

- 「咸安坊」三套 AI 方案的建筑原貌复核需由有资质的人员对照可靠依据完成。复核录入后，在「打样导出」一键即可生成正式打样包，系统不会代为通过。
- 费用按网关计价，本仓库无法查询单价。
