# 测试报告（脱敏）· 街印 #22

- 运行：`scripts/sp test`，2026-12-19 09:30（北京时间），本机 macOS，Python 3.9.6，Node 22，Google Chrome（Playwright `channel: chrome`）。
- 环境：隔离测试栈。前端 6122、API 9122，数据目录 `var/test`；pytest 用 `var/test-pytest`；进程级集成用 7220–7229。开发库（8122）未参与。
- 原始日志在本机 `evidence/test-runs/20261219-093039/`（`00-static.txt`、`01-pytest.txt`、`pytest.xml`、`04-e2e.txt`、`e2e-results.json`、下载并解析过的文件、响应式截图）。该目录被 gitignore，不入库，用同一命令可重新生成。
- 汇总命令：`python3 scripts/summarize_run.py evidence/test-runs/<stamp> <sp test 控制台日志>`。
- 脱敏：令牌、签名参数在服务端日志和评委请求日志中替换为 `***`（单元测试 `test_log_redaction`、独立验收 `test_runs_record_raw_facts_steps_and_timing` 断言）。本报告不含令牌、密钥或个人信息。
- **报告里的判定是自动比对或待人工确认的结果，不是老师打分。**

## 1. 各层结果（本次实跑）

| 层 | 用例 | 通过 | 失败 | 跳过 | 阻塞 | 命令 |
| --- | --- | --- | --- | --- | --- | --- |
| 静态交接检查 | 1 | 1 | 0 | 0 | 0 | `python3 tests/verify.py` |
| 单元 | 126 | 126 | 0 | 0 | 0 | `cd backend && ../.venv/bin/python -m pytest tests/unit` |
| API 契约与接口（真实 SQLite + 文件目录） | 59 | 59 | 0 | 0 | 0 | `… pytest tests/api` |
| 进程级集成（真实 uvicorn + worker，SIGKILL / 重启 / 并发） | 9 | 9 | 0 | 0 | 0 | `… pytest tests/integration` |
| 独立验收（pypdf / pypdfium2 解析，8 题、未见主题、改规格、拔来源、超时重试） | 15 | 15 | 0 | 0 | 0 | `… pytest tests/independent` |
| 盲测（5 个开发中未用过的主题 + 不重叠自检） | 6 | 6 | 0 | 0 | 0 | `… pytest tests/blind` |
| 浏览器端到端（Playwright，真实点击 / 上传 / 下载 + pdf-lib / JSZip 解析） | 12 | 12 | 0 | 0 | 0 | `cd frontend && E2E_BASE=http://127.0.0.1:6122 npx playwright test` |
| 真实外部服务（SAIG 图像网关） | 1 | 0 | 0 | 0 | **1** | `scripts/sp test-real`：未配置，报告 BLOCKED |
| 人工验收（原貌对照、实物打样、商业吸引力） | 3 | — | — | — | **3（待人工）** | 见第 4 节 |

合计可执行自动用例 228 个：通过 228，失败 0，跳过 0；Playwright `retries: 0`，没有靠重试才通过的用例。另有阻塞 1 个（真实 AI 服务），待人工 3 项。

## 2. 评委 8 题（独立验收 `test_judge_cases.py`，通过评委接口执行）

预期判定按题面独立写入测试，不读取应用自己的评分代码。

| 题号 | 自动判定 | 说明 |
| --- | --- | --- |
| 22-01 | 待人工复核 | 三个不同 ID、三种构图，结构差异达标；「视觉语言 / 原貌」必须由人判断，系统不标自动通过 |
| 22-02 | 通过 | 新主题生成新 Revision，旧版本可回退 |
| 22-03 | 通过 | pypdf：TrimBox 148 × 100、BleedBox 154 × 106（±0.1 mm），像素 ≥ 1819 × 1252 |
| 22-04 | 通过 | 帆布袋印花区：200 × 240 / 206 × 246，≥ 2434 × 2906 |
| 22-05 | 通过 | 冰箱贴：60 × 60 / 66 × 66，≥ 780 × 780 |
| 22-06 | 通过 | 缺来源证据或原貌待审时，阻止生产并逐件列出原因 |
| 22-07 | 通过 | 非法规格返回 422，不生成错误尺寸文件，原规格版本不变 |
| 22-08 | 阻塞 → 通过 | 原貌未复核前如实报告阻塞；三套复核后为 9 份独立 PDF、9 个不同哈希、校验和全部吻合 |

浏览器内（E2E-02）实跑 22-07、22-03 通过；22-01 显示「待人工复核」，人工复核保存后，报告导出含「不是老师打分」。

## 3. 鲁棒性专项（均为本次实跑）

| 场景 | 结果 | 测试 |
| --- | --- | --- |
| 未见主题「鄱阳街」全链路 | 通过 | `test_unseen_theme_end_to_end` |
| 改规格（明信片 150 × 105、出血 2 mm）后新导出 | 通过：PDF 量得新尺寸 | `test_changed_spec_reflected_in_new_export` |
| 拔掉一条来源证据 | 通过：409 `EXPORT_BLOCKED`，不出稿 | `test_pulled_source_blocks_production_export` |
| 上游超时一次 → 退避自动重试成功；持续超时 → 失败 → 手动重试 | 通过 | `test_upstream_timeout_then_successful_retry`、`test_upstream_timeout_always_fails_then_manual_retry`、E2E-03 |
| worker 在生成 / 导出中途被 SIGKILL | 通过：租约到期后恢复，九件不重复计 | `test_sigkill_mid_generation_recovers_exactly_once`、`test_sigkill_mid_export_recovers_exactly_once` |
| 6 路并发生成、同幂等键并发、并发改同一套用配置 | 通过：只受理 1 个，其余 409 / 同一任务，无 500 | `test_concurrent_*` |
| 重启 API 与 worker 后读回项目与文件 | 通过 | `test_data_and_files_survive_restart` |
| 1586 / 1440 / 1280 / 390 / 375 / 320 px | 通过：无横向溢出，手机导航触控 ≥ 40 px | E2E-04 |

## 4. 尚未机器核验 / 需要人工或授权

| 项目 | 状态 | 补测方式 |
| --- | --- | --- |
| SAIG 真实 AI 生成 | 阻塞（未授权、未配置） | 在 `.env` 填写 `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_IMAGE_MODEL` → `scripts/sp test-real`（约 1 次图像调用）→ 产品中选 SAIG 生成一轮，检查 AI 标识 |
| 实物打样（裁切、纸张、印花、冰箱贴） | 待测 | 用 ZIP 中 `print/*.pdf` 交印厂打样 |
| 建筑原貌对照 | 人工 | 复核人在「素材来源」逐套填写依据；系统只记录，不替人判断 |
| 图案商业吸引力 | 人工 | 评委判断 |
| CMYK / ICC / PDF/X | 未实现 | 界面已禁用并说明；交印厂按其 ICC 转换 |
| 浏览器覆盖 | 只测了 Chrome | Safari / Firefox 未测 |
