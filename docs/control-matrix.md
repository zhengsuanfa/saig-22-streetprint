# 控件 → 接口 → 数据 → 异常 → 测试

所有请求经 `frontend/src/api/client.ts`（`VITE_API_BASE` 可配，默认同源经 Vite 代理到 8122）。表中 URL 省略前缀 `/api/v1`。DB 表名见 `backend/migrations/versions/0001_initial.py`；文件目录为 `var/<env>/files/`。测试编号：E = Playwright，A/U/I/V 见 [验收矩阵](acceptance-matrix.md)。

## 顶栏 / 会话

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 首次打开（自动） | POST `/sessions` → GET `/me` | `{label}` → `{token,role,label}` | owners, access_tokens | 401 失效令牌 → 自动新会话；网络失败 → 「无法连接后端」+ 重试 | E2E-03 失效令牌 / 网络中断；A `test_requires_token` |
| 状态灯 | GET `/ready` | → `{status, checks, providers}` | 读库、写探针文件 | 503 显示未就绪项 | A `test_health_and_ready` |
| 用户菜单 · 项目列表 / 新建 | GET `/projects` | → Project[] | projects | 空状态「还没有项目」 | A `test_samples_never_appear_in_a_user_project_list` |
| 主题名 ✎ | PATCH `/projects/:id` | `{theme, version}` → Project | projects | 409 版本冲突 → 重新载入 | A `test_patch_project_optimistic_lock` |
| 历史版本 → 设为当前 | GET `/projects/:id/revisions`，POST `/revisions/:id/activate` | → Revision[] / Revision | revisions | 404 | A `test_lock_regenerate_switch_and_reopen` |

## 图案创作

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 生成三套图案 | POST `/projects`（新）或 PATCH `/projects/:id`；POST `/projects/:id/generations`（`Idempotency-Key`） | `{theme,motifs,requirements,styles,preserveArchitecture,constraints}`；`{provider,referenceSourceIds}` → `{job, revision}` 202 | projects, revisions, designs, design_versions, sources, source_links, jobs；`files/` 母版 PNG + 缩略图 | 前端空主题「主题不能为空」；422 逐字段；409 `DUPLICATE_SUBMISSION` → 跟进已有任务；409 `PROVIDER_NOT_CONFIGURED`；429 | E2E-01、E2E-03 空主题；A `test_create_project_rejects_bad_input` `test_duplicate_generation_idempotency_cancel_retry` |
| 进度条 · 取消 | GET `/jobs/:id`（轮询退避）；POST `/jobs/:id/cancel` | → Job | jobs | 超时显示「任务仍在后台」，刷新可续 | E2E-03 取消 / 刷新恢复；U `test_cancel_running_job_is_cooperative` |
| 失败 · 重试 | POST `/jobs/:id/retry` | → Job | jobs | 重试次数用尽才显示 | E2E-03 持续超时；I `test_upstream_timeout_always_fails_then_manual_retry` |
| 参考图 · 上传 | POST `/projects/:id/sources`（multipart） | `file, kind, author, license, evidence…` → Source | sources；`files/` 原图 | 415 类型不符、413 超限、422 种类非法 | E2E-01（真/伪 PNG）；A `test_upload_checks_real_type_size_and_kind` |
| 方案卡 · 锁定 | PATCH `/designs/:id` | `{locked}` → Design | designs | — | E2E-01；A `test_lock_regenerate_switch_and_reopen` |
| 方案卡 · 单套重试 | POST `/designs/:id/versions`（`Idempotency-Key`） | `{provider}` → `{job}` | design_versions, jobs | 409 `LOCKED` | 同上 |
| 生成方式 · SAIG AI 生成 | 同「生成三套图案」，`{provider:"saig"}` | → `{job}`；每套 1 次图像 + 1 次视觉自检 | ai_calls（审计）；design_versions.ai_meta；`files/` AI 原图 + 母版；sources 两条（AI 原图、母版） | 未配置 409 `PROVIDER_NOT_CONFIGURED`；上游 401/403/4xx 不重试、429/5xx/超时按队列退避（429 至少等 10 秒，见 [saig.md](saig.md)）；配了 `VOLC_ARK_API_KEY` 时 SAIG 出图失败（429/无额度/401/403/5xx/超时/连不上）改用火山方舟 Seedream 一次，版本记 provider `volc`、实际模型、方舟请求 ID、改用原因，不发 seed；两边都失败时错误信息写明两处原因 | U `test_saig_client.py` `test_retry_honours_a_minimum_delay`；A `test_ai_routes.py` `test_volc_fallback.py`（6 项）；REAL `test_05_one_real_ai_design_is_print_ready_resolution`、REAL-02 |
| AI 拆解元素建议（含换主题提示里的「AI 拆解「新主题」元素」） | POST `/ai/projects/:id/brief` | 可选 `{theme,location,motifs,requirements}`（正在编辑、未保存的条件；缺省用已保存项目）→ `{motifs, styleNotes, cautions, requestId, upstreamRequestId}` | ai_calls | 502 `UPSTREAM_SCHEMA_INVALID`（修复 1 次仍不合格，不用未校验内容）；404 非本人项目；422 字段超长；403 评委会话且 `STREETPRINT_ALLOW_JUDGE_AI=0`；429 | A `test_brief_*` `test_brief_uses_draft_theme_and_judge_switch`；REAL `test_04_structured_brief` |
| 提示词编辑（选 AI 生成时显示 A/B/C 三段，可改、可恢复默认） | POST `/prompt-preview`（不调用模型、不写数据）；生成时 POST `/projects/:id/generations` 带 `prompts` | `{theme,motifs,requirements,preserveArchitecture,architectureConstraints}` → `{slots:{A,B,C:{name,body,tail}},maxBody}`；生成体 `prompts:{A?,B?,C?}`（4–600 字） | revisions.params.prompts；design_versions.prompt_summary（实际发送的完整提示词） | 401 无会话；422 提示词过短/过长/套号非法，或程序化生成带提示词 | U `test_custom_prompt_body_keeps_fixed_safety_tail`；A `test_prompt_preview_and_custom_prompts_reach_generation`；E E2E-10 |
| 换主题后旧元素提示：清空元素 / 仍用这些元素 | 无请求（前端状态）；生成前校验 | 主题与元素所属主题不同 → 提示并阻止生成，直到清空、改写或确认保留 | — | 阻止时不发 POST `/generations` | E E2E-09 |
| 方案卡 · 版本记录 / 切换 | GET `/designs/:id/versions`；PATCH `/designs/:id` `{activeVersionId}` | → Version[]（模型、seed/请求 ID、提示词摘要、时间、来源、母版 SHA） | design_versions；placements 跟随 | 409 `LOCKED` | E2E-01；A `test_generation_records_provenance` |

## 商品套用

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 方案 / 品类切换 | GET `/projects/:id/placements` | → Placement[9] | placements | 不足 9 件显示数量 | A `test_placements_nine_unique_and_transform_ops` |
| 缩放 / 位移 / 拖动 / 锁比例 / 居中 | PATCH `/placements/:id`（350 ms 防抖） | `{scale,offsetXMm,offsetYMm,lockRatio,version}` → Placement（含 geometry） | placements（+ history） | 422 `INVALID_TRANSFORM`；409 版本冲突 → 重新载入 | E2E-01；I `test_concurrent_placement_patch_optimistic_lock` |
| 撤销 / 重置 | POST `/placements/:id/undo` / `/reset` | → Placement | placements | 409 `NOTHING_TO_UNDO` | E2E-01；A `test_nothing_to_undo` |
| 平面 / 实景 | PATCH `/placements/:id` `{viewMode}`（记住该件的预览方式） | → Placement | placements.view_mode | 409 版本冲突 → 重新载入 | E2E-01 |
| 3D（预览方式） | 无请求；`?view=3d`，首次打开才懒加载 3D 分块（three.js） | — | — | 无 WebGL / 分块载入失败 → 静态样机 + 说明；减少动态 → 静止按需绘制 | E2E-M1、E2E-M2、E2E-M3、E2E-M4 |
| 3D · 左转 / 右转 / 复位 / 拖动 / 点选商品 | 无请求（点选 = 切换编辑对象，同左侧「编辑对象」） | — | — | 页面隐藏或滚出视口即暂停渲染；离开 3D 释放 WebGL 上下文 | E2E-M1、E2E-M4 |

## 印刷检查

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 规格卡 / 参数 | GET `/projects/:id/specs` | → Spec[3]（origin `example` / 已改） | product_specs | — | A `test_create_project_cleans_input_and_seeds_example_specs` |
| 修改规格 | PUT `/projects/:id/specs/:product` | `{widthMm,heightMm,bleedMm,safeMm,dpi,vendor,version}` → Spec | product_specs, spec_versions | 422 `INVALID_SPEC` + 「原规格保留未改」；409 冲突 | E2E-01；A `test_invalid_spec_rejected_and_previous_kept` |
| 导入规格 JSON | POST `/projects/:id/specs/import` | `[{product,…}]` → Spec[] | 同上（全部或全不） | 422 逐条原因 | A `test_spec_import_is_all_or_nothing` |
| 规格历史 | GET `/projects/:id/specs/:product/versions` | → `{current, history}` | spec_versions | — | A `test_valid_spec_change_versioned_with_history_and_conflict` |
| 重新检查 | POST `/projects/:id/preflight` | → Preflight（9 件 × 检查项） | preflights | — | A `test_preflight_lists_nine_items_with_all_checks` |
| 去审核 | POST `/versions/:id/reviews` | `{status,reviewer,basis,notes}` → Version | architecture_reviews | 422 缺复核人/依据 | E2E-01；A `test_review_input_validation` |
| 下载校对稿 PDF | GET `/placements/:id/proof` → GET `/files/:id?sig=…` | → FileRef → PDF 字节 | `files/` 校对 PDF | 410 链接过期 | E2E-01（pdf-lib 量框）；A `test_single_item_proof_pdf` |

## 素材来源

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 列表 / 筛选 / 当前或全部 | GET `/projects/:id/sources?scope=` | → Source[]（完整性、缺项） | sources, source_links | 空状态 | E2E-01 |
| 上传自有拍摄 / 公有领域 | POST `/projects/:id/sources` | multipart → Source | sources；`files/` | 415 / 413 / 422 | E2E-01；A `test_upload_checks_real_type_size_and_kind` |
| 编辑证据 | PATCH `/sources/:id` | `{author,license,evidence,…,version}` → Source | sources | 409 冲突 | A `test_own_photo_without_evidence_is_never_complete` |
| 删除上传 | DELETE `/sources/:id` | 204 | sources；文件删除 | 409 生成图不可删 | A `test_generated_source_cannot_be_deleted` |
| 导出 CSV | GET `/projects/:id/sources.csv` | → CSV（UTF-8 BOM，模板表头） | — | — | E2E-01 |
| 建筑原貌复核 | POST `/versions/:id/reviews` | 同上 | architecture_reviews | 422 | E2E-01 |

## 打样导出

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 生成打样包 | POST `/projects/:id/exports`（`Idempotency-Key`） | `{mode:"production",includeProof}` → `{export, job}` 202 | exports, jobs；`files/` 9 PDF + 9 校对 + 样机 + CSV + 清单 + 校验和 + 说明 → ZIP | 409 `EXPORT_BLOCKED` 列出问题 + 去处理；409 `INCOMPLETE_SET`；409 `DUPLICATE_SUBMISSION` | E2E-01；A `test_production_export_blocked_until_reviews` `test_export_duplicate_and_idempotency` |
| 导出校验包（非正式出稿） | POST `/projects/:id/exports` `{mode:"proof"}` | → `{export, job}`；ZIP 根目录 `…_校验包`，`manifest.mode = proof` | 同上（同一 9 份印刷 PDF 生成器） | 只在正式出稿被拦截时提供；不改变预检结论、不代替人工复核 | REAL-02；`scripts/verify_package.py` |
| 进度 · 取消 | GET `/jobs/:id`、POST `/jobs/:id/cancel` | → Job | jobs | 被杀 worker 恢复只出一份 | I `test_sigkill_mid_export_recovers_exactly_once` |
| 下载 ZIP / 单件 PDF | GET `/exports/:id` → GET `/files/:id?sig=` | → ZIP / PDF 字节（名称、类型、SHA-256 头） | `files/` | 410 / 404 | E2E-01（JSZip + pdf-lib 全检）；A `test_file_download_real_bytes_and_headers` |
| 预览清单 / 导出历史 | GET `/projects/:id/exports` | → Export[] | exports | — | E2E-01 |
| PDF/X-4、CMYK | 禁用（未接入真实转换） | — | — | 界面说明原因 | — |

## 评委专页 /judge

| 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 异常处理 | 测试 |
| --- | --- | --- | --- | --- | --- |
| 首屏状态 | GET `/judge/overview`、GET `/ready` | → 题面、评分、红线、范围、状态 | — | 后端离线提示 | E2E-02；A `test_judge_public_material_without_login` |
| 下载测试材料 | GET `/judge/fixtures/:name` | → 原件字节 | 仓库 `docs/fixtures` | 404 | E2E-02 |
| 一键加载演示 / 开始 5 分钟演示 | POST `/demo-sessions` | → `{token, demoId, projectId, label}` | owners(demo), projects(复制样本), files | 429 | E2E-02 |
| 一键重置本次演示 | POST `/demo-sessions/current/reset` | `{confirm:"RESET"}` → `{removedFiles}` | 只删本演示 | 409 `CONFIRM_REQUIRED` | E2E-02；A `test_demo_reset_needs_confirm_and_only_clears_that_demo` |
| 用例列表 / 筛选 / 复制 | GET `/judge/cases` | → Case[]（输入、预期分开） | — | — | E2E-02 |
| 单题实测 / 批量重测 | POST `/judge/runs`、POST `/judge/runs/batch`、GET `/judge/runs` | `{caseId}` → JudgeRun（原始事实、步骤、耗时、产物、判定依据） | judge_runs, jobs, files | 失败可重试；无法执行写明原因 | E2E-02；V `test_all_eight_cases_verdicts` `test_batch_queues_once` |
| 人工复核 | POST `/judge/runs/:id/manual` | `{verdict,reviewer,notes}` → JudgeRun | judge_runs | 422 | E2E-02；V `test_manual_verdict_report_and_exports` |
| SAIG · 校验连通（免费） | GET `/ai/status?probe=true` | → 状态（未配置 / 已配置未实测 / 真实可用 / 上游故障）、模型名、本环境调用次数、`/models` 结果 | — | 6 次/分 | A `test_status_*`；REAL `test_01_models_listed` |
| SAIG · 连通自检「只回复 SAIG OK」 | POST `/ai/ping` | → `{ok, reply, model, requestId, saigRequestId, upstreamRequestId, latencyMs}` | ai_calls | 3 次/分/会话、30 次/时；401/403/超时可读错误 | A `test_ping_*`；REAL-01（浏览器）、REAL `test_02_ping_saig_ok` |
| 导入评委新材料 | POST `/judge/import` | briefs / specs JSON → 新用例 X-xx | judge_runs | 422 逐条 | V `test_import_blind_brief_and_run_it` |
| 导出报告 JSON / CSV / 可打印 | GET `/judge/report?format=` | → 报告（含「示例判定不是老师打分」） | — | — | E2E-02 |
