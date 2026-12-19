# 验收矩阵 · 街印 #22

层次：**U** 单元（`backend/tests/unit`）· **A** API 契约与接口（`backend/tests/api`，真实 SQLite + 真实文件目录）· **I** 进程级集成（`backend/tests/integration`，真实 uvicorn + worker 进程，端口 7220–7229）· **V** 独立验收（`backend/tests/independent`，pypdf/pypdfium2 解析，非生成器）· **B** 盲测（`backend/tests/blind`，开发中未用过的主题）· **E** 浏览器端到端（`frontend/e2e`，Playwright + 本机 Chrome，真实点击/上传/下载，pdf-lib + JSZip 解析）· **M** 人工。

「自动」= 机器判定；「人工」= 必须人看或打样，系统不会把它标成自动通过。

## 1. 评委 8 题（docs/fixtures/cases.json）

| 题号 | 要求（摘要） | 自动部分 | 测试 | 人工部分 |
| --- | --- | --- | --- | --- |
| 22-01 | 巴公房子 → 三个独立图案、视觉语言不同、非换色；套用不改建筑构造 | 3 个 ID、三种风格名、结构签名两两距离 ≥ 0.25、纯换色距离 < 0.05、套用锁比例 | U `test_three_styles_pairwise_structurally_distinct` `test_pure_recolour_is_structurally_same` `test_recolour_far_below_style_threshold`；V `test_all_eight_cases_verdicts`；E E2E-01、E2E-02 | 视觉语言是否「好卖」、原貌是否尊重：评委页显示「待人工复核」，人工填结论后才计 |
| 22-02 | 换主题黎黄陂路 → 新任务与旧分开，能回旧版本 | 新 Revision、新 Job、三套 seed 与旧不同、旧版本可激活 | A `test_lock_regenerate_switch_and_reopen`；V `test_all_eight_cases_verdicts` | — |
| 22-03 | 明信片 154 × 106，安全区 5 mm | pypdf / pdf-lib 读 TrimBox 148 × 100、BleedBox 154 × 106（±0.1 mm）、像素 ≥ 1819 × 1252 | U `test_boxes_and_pixels_pypdf`；V `test_size_cases_use_independent_parser_and_fixture_sizes`；E E2E-01、E2E-02 | 实物裁切 |
| 22-04 | 帆布袋印花区 206 × 246（不是整只袋子） | 同上，2434 × 2906 | 同上 | 丝网/热转印打样 |
| 22-05 | 冰箱贴 66 × 66 | 同上，780 × 780 | 同上 | 实物 |
| 22-06 | 来源缺失提示并阻止；逐件追溯；AI 明示；原貌待审不得跳过 | 拔掉一条证据 → 预检 `sources` 失败 → 409 `EXPORT_BLOCKED`；AI 路径 PDF 内有「AI 生成」矢量标识且来源表 AI 行 | U `test_sources_fail_after_clearing_evidence` `test_ai_label_visible_inside_safe_rect`；V `test_pulled_source_blocks_production_export` `test_ai_path_labels_pdfs_and_source_table` | 依据真实性 |
| 22-07 | 非法规格：明确报错、不出错误尺寸文件、不覆盖上一版 | 422 `INVALID_SPEC` + 字段 + `details.kept`；规格版本号不变；导出仍用原规格 | A `test_invalid_spec_rejected_and_previous_kept` `test_spec_import_is_all_or_nothing`；E E2E-01、E2E-02 | — |
| 22-08 | 3 × 3 九份不重复不缺；可解析印刷文件、规格清单、来源表；校验稿不是作品 | ZIP 内 `print/` 9 份 + `proof/` 9 份分目录、清单、校验和逐个复算 | V `test_full_flow_nine_pdfs_independently_verified` `test_package_case_passes_after_reviews`；E E2E-01 | 打样签样 |

## 2. 红线

| 红线 | 机制 | 测试 |
| --- | --- | --- |
| 只用自有或公有领域素材 | 上传只接受 `own_photo` / `public_domain`，类型按文件头；生成图自动登记；`docs/design` 不进生产 | A `test_upload_checks_real_type_size_and_kind`；U `test_source_kind_outside_whitelist_blocks` |
| AI 生成加标识 | AI 结果在 PDF 成品安全区内印矢量标识，来源表 AI 列；程序图标「非 AI」 | U `test_ai_label_na_for_procedural_pass_for_ai`；V `test_ai_path_labels_pdfs_and_source_table` |
| 历史建筑尊重原貌 | `preserveArchitecture` → 锁比例、禁拉伸；三套均需人工原貌复核（通过/不通过/不适用 + 复核人 + 依据），否则阻止生产 | U `test_architecture_pending_then_approved` `test_architecture_rejected_blocks` `test_ratio_fails_when_stretched_with_preserve_architecture`；E E2E-01 |

## 3. 印刷规范

| 要求 | 测试 |
| --- | --- |
| 默认尺寸 = 题面示例；含出血尺寸逐字核对 | U `test_default_specs_equal_fixture` `test_bleed_sizes_literal` |
| 像素下限 ceil(mm × 300 / 25.4)，不多加 | U `test_min_px_exact_integers_not_bumped` `test_min_px_matches_fixture_bleed_raster` |
| 出血有真实延展内容，出血外为白 | U `test_bleed_has_real_content_and_outside_is_white` |
| 裁切标记在出血外；MediaBox 外扩不改 Trim/Bleed | U `test_crop_marks_outside_bleed` `test_pdf_layout_media_outside_bleed` |
| 校对层独立（生产稿无参考线） | U `test_proof_layer_only_in_proof_pdf` |
| 分辨率不足 / 空白出血 / 越安全线 阻止 | U `test_resolution_fails_when_upscaled` `test_bleed_fill_fails_at_scale_08` `test_safe_zone_fails_with_large_offset` `test_zero_bleed_spec_blocks` |
| 预览与出稿同一几何 | V `test_preview_geometry_equals_export_geometry` |
| 修改规格后新导出反映新尺寸 | V `test_changed_spec_reflected_in_new_export` |
| CMYK / ICC / PDF/X | **未实现真实转换 → 界面禁用并说明**；不计通过 |

## 4. 接口、任务与安全

| 要求 | 测试 |
| --- | --- |
| /health /ready / OpenAPI 必备路径 / 错误信封 + requestId | A `test_health_and_ready` `test_openapi_has_required_paths` `test_every_error_has_envelope` `test_request_id_is_echoed` `test_real_responses_match_schemas` |
| AI 提示词可见可改，固定约束不可删，改后的提示词进入生成与版本记录 | U `test_custom_prompt_body_keeps_fixed_safety_tail`；A `test_prompt_preview_and_custom_prompts_reach_generation`；E E2E-10 |
| 线上静态版不重放任何写操作结果（自定义主题、导出均拒绝） | 静态检查 `frontend/e2e-static/static-demo.spec.ts`（1440 / 390） |
| 换主题不沿用旧主题元素；风格模板不含固定题材 | U `test_style_prompts_carry_no_fixed_subject_motifs`；A `test_brief_uses_draft_theme_and_judge_switch`；E E2E-09 |
| 非法输入 | A `test_create_project_rejects_bad_input` `test_provider_validation` `test_review_input_validation` `test_spec_non_numeric_is_validation_error`；E E2E-03 |
| 未授权 / 无权限 / 归属 404 | A `test_requires_token` `test_designer_cannot_use_judge_endpoints` `test_other_owner_gets_404_everywhere`；E E2E-03 |
| 限流 429 + Retry-After | A `test_rate_limit_429_with_retry_after` `test_generation_rate_limit`；U `test_retry_honours_a_minimum_delay`（429 后任务至少等 10 秒） |
| SAIG 出图失败改用火山方舟：只改用一次、版本与来源表写明火山方舟与原因、不发 seed、不做 SAIG 视觉自检；SAIG 400 不改用；两边都失败写明两处原因；测试环境不真实调用；两把 key 与账号号码不外泄 | A `test_volc_fallback.py`（9 项，含欠费提示与模板不定主体）；本机真实调用 1 次（2026-12-19，`doubao-seedream-4-0-20260415`，2048×2048）——人工 |
| 评委演示默认实时调用 AI：评委 8 题实测用 `/ai/brief` 拆解元素、生成不指定 provider；AI 生成失败时降级为程序生成重跑一次，运行记录、核验项与判定依据都写明「已降级」，不当作 AI 结果 | A `test_judge_cases.py::test_ai_judge_run_uses_brief_and_degrades_with_a_label` |
| 公开评委模式：设计师会话与自由对话 403、管理令牌不认、旧设计师令牌 403、高成本操作按 IP 与全站计数（批量按 8 次）、每 IP 每分钟请求与新建演示上限、访客 IP 头区分来访者、关闭时行为不变 | A `test_public_mode.py`（5 项）；`scripts/sp start-public` 本机实起一次：只监听 127.0.0.1、`/ready` 显示 publicJudge、直接打开产品首页进入隔离演示——人工 |
| 幂等 / 重复提交 / 并发 | A `test_duplicate_generation_idempotency_cancel_retry` `test_export_duplicate_and_idempotency`；I `test_concurrent_duplicate_generation_only_one_accepted` `test_concurrent_same_idempotency_key_single_job` `test_concurrent_placement_patch_optimistic_lock` |
| 上游超时 → 退避重试 / 持续失败 → 手动重试 / 取消 | U `test_retry_then_fail_after_max_attempts` `test_cancel_running_job_is_cooperative`；I `test_upstream_timeout_once_then_success` `test_upstream_timeout_always_fails_then_manual_retry`；V `test_upstream_timeout_then_successful_retry`；E E2E-03 |
| worker 被杀 → 租约恢复且只计一次 | I `test_sigkill_mid_generation_recovers_exactly_once` `test_sigkill_mid_export_recovers_exactly_once` |
| 重启后数据与文件可读回 | I `test_data_and_files_survive_restart` |
| 文件真实字节、名称、类型、哈希；签名篡改/过期；签名链接在 10 分钟窗口内稳定（重载不换 src、不中断图片加载） | A `test_file_download_real_bytes_and_headers` `test_tampered_or_expired_signature`；U `test_signed_url_is_stable_within_window_and_valid_for_ttl` |
| 秘钥不外泄、日志脱敏 | A `test_secrets_not_exposed`；U `test_log_redaction` |
| 测试桩只在测试环境、样本不进用户列表 | U `test_test_stub_only_in_test_env` `test_simulation_forbidden_for_designer_outside_test_env`；A `test_samples_never_appear_in_a_user_project_list` |
| SAIG 未配置明确提示、失败分类 | U `test_saig_unconfigured_is_explicit` `test_saig_failures_are_classified` `test_saig_unreachable_is_retryable`（本机假网关 7220–7229） |

## 5. 主画面与评委页（浏览器）

| 画面 | E2E |
| --- | --- |
| 图案创作 / 商品套用 / 印刷检查 / 素材来源 / 打样导出 全链路 | E2E-01（含上传真实 PNG、拒绝伪造 PNG、下载校对稿与 ZIP 并解析） |
| /judge 公开材料、加载演示、单题实测、人工复核、报告、确认重置 | E2E-02 |
| 空主题、服务端校验、网络中断重试、失效令牌、上游超时自动重试与刷新恢复、持续失败、取消、会话隔离 | E2E-03（8 个用例） |
| 1586 / 1440 / 1280 / 390 / 375 / 320 无横向溢出、手机导航触控 ≥ 40 px | E2E-04 |
| 键盘 Tab 可达、焦点可见 | E2E-05 |
| 3D 样机：懒加载（首屏不请求 three.js）、与平面同一几何（≤ 0.05 mm）、真实像素非空、点选切换编辑对象、隐藏暂停、离开释放 WebGL（往返 18 次无上下文告警）、入场过渡 | E2E-M1 |
| prefers-reduced-motion：3D 静止按需绘制、旋转一步到位、页面过渡关闭 | E2E-M2 |
| 无 WebGL：静态样机 + 说明，不加载 3D 分块，无报错 | E2E-M3 |
| 3D 在 1440 / 1280 / 390 / 375 / 320：无溢出、说明不裁切、控件 ≥ 36 px、画布有内容 | E2E-M4 |
| SAIG 真实链路（浏览器 → 本后端 → SAIG）：「只回复 SAIG OK」 | REAL-01（`scripts/sp test-real`） |
| SAIG 真实业务：新主题 → 三套 AI → 预检 → 正式出稿被原貌复核拦截 → 校验包 9 份独立核验 | REAL-02（`SAIG_REAL_BUSINESS=1`，按需） |

## 6. 独立与盲测输入

- `backend/tests/blind/blind_themes.json`：洞庭街、胜利街、珞珈山街、大智门火车站、一元路，与开发样本和 cases.json 不重叠（`test_blind_set_is_disjoint_from_development_material` 自检）。
- 未见主题「鄱阳街」、改规格 150 × 105 / 出血 2 mm、拔掉来源、上游超时后重试：`independent/test_acceptance.py`。

## 7. 需要人工或外部条件（不计入自动通过）

| 项目 | 状态 |
| --- | --- |
| SAIG 真实 AI 生成（`scripts/sp test-real`） | **已接通并实测**（2026-12-19，见 [saig.md](saig.md#7-真实-api-测试结果2026-12-19)）；AI 方案的建筑原貌仍需人工复核 |
| 实物打样（纸张、裁切、帆布袋印花、冰箱贴） | **待测**：需印厂 |
| 建筑原貌对照（自摄照片 / 档案） | **人工**：每次正式出稿前由复核人在「素材来源」填写 |
| 图案商业吸引力 | **人工**：评委判断 |
| CMYK / ICC / PDF/X | **未实现**（界面已禁用并说明） |
