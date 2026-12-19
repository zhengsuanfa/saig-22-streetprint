# 街印 API（/api/v1）

实时 OpenAPI：`GET /api/v1/openapi.json`；交互文档：`/api/v1/docs`。除 `/health`、`/ready`、`/sessions`、`/judge/overview|fixtures|samples|cases` 与签名文件链接外，都需要 `Authorization: Bearer <token>`。所有响应带 `X-Request-ID`；可通过请求头传入自己的 `X-Request-ID` 追踪。

## 错误格式与错误码

```json
{"error": {"code": "EXPORT_BLOCKED", "message": "3 件未通过预检，拒绝正式出稿", "details": {"exportId": "exp_…", "blocked": [ … ]}, "requestId": "8f2c…"}}
```

| HTTP | code | 含义 |
| --- | --- | --- |
| 422 | `VALIDATION_ERROR` | 请求字段不合法（`details` 为逐字段列表，如空主题「主题不能为空」） |
| 422 | `INVALID_SPEC` | 规格非法（宽高/出血/安全区/dpi 越界）；`details.kept` 为保留未改的原规格 |
| 422 | `INVALID_TRANSFORM` | 缩放 0.2–4、位移 ±500 mm 以外 |
| 422 | `SOURCE_NOT_ALLOWED` | 上传类型不是自有拍摄 / 公有领域 |
| 401 | `UNAUTHENTICATED` | 缺少或失效的令牌 |
| 403 | `FORBIDDEN` | 角色无权（如评委调用收费 AI、非测试环境做故障演练） |
| 403 | `PUBLIC_JUDGE_ONLY` | 公开评委模式（`STREETPRINT_PUBLIC_JUDGE=1`）：设计师会话、自由对话和非评委令牌一律拒绝，管理令牌不认 |
| 404 | `NOT_FOUND` | 不存在或不属于当前会话（不泄露存在性） |
| 409 | `CONFLICT` | 乐观锁版本不一致 / 并发冲突（`details.currentVersion`） |
| 409 | `DUPLICATE_SUBMISSION` | 同一项目已有进行中的生成 / 导出（`details.jobId`） |
| 409 | `LOCKED` | 方案已锁定，不能单套重试或切换版本 |
| 409 | `EXPORT_BLOCKED` | 预检未通过，拒绝正式出稿（逐件列问题） |
| 409 | `INCOMPLETE_SET` | 不足 3 × 3 = 9 件套用配置 |
| 409 | `PROVIDER_NOT_CONFIGURED` | SAIG 未配置（`details.env` 为所需变量名） |
| 403 | `PROVIDER_DISABLED` | 测试环境未显式开启真实 SAIG 调用（`scripts/sp test-real` 才开启） |
| 502 | `UPSTREAM_AUTH` / `UPSTREAM_FORBIDDEN` | SAIG 拒绝凭据（401）/ 无权使用模型（403）；不重试 |
| 502 | `UPSTREAM_REJECTED` | SAIG 拒绝请求参数（4xx），附脱敏后的上游提示；不重试 |
| 502 | `UPSTREAM_FAILED` / `UPSTREAM_UNAVAILABLE` | 上游 5xx / 连接失败；已按退避重试到上限 |
| 502 | `UPSTREAM_BAD_RESPONSE` / `UPSTREAM_SCHEMA_INVALID` | 返回无法解析 / 结构化输出修复 1 次后仍不符合 Schema（不使用未校验内容） |
| 503 | `UPSTREAM_RATE_LIMITED` | SAIG 429 或本服务每分钟上限（带 `Retry-After`） |
| 504 | `UPSTREAM_TIMEOUT` | SAIG 超时；已按退避重试到上限 |
| 409 | `CONFIRM_REQUIRED` | 重置演示需 `{"confirm":"RESET"}` |
| 409 | `NOTHING_TO_UNDO` | 套用配置没有可撤销的历史 |
| 410 | `GONE` | 签名链接过期或临时文件已清理 |
| 413 | `PAYLOAD_TOO_LARGE` | 上传超过 15 MB |
| 415 | `UNSUPPORTED_MEDIA` | 文件头不是 JPEG/PNG/WebP 或无法解析 |
| 429 | `RATE_LIMITED` | 限流（带 `Retry-After`）：会话 30/分/IP，生成 12/分，导出 8/分，评委批量 4/分；公开评委模式另有每 IP 每分钟请求、每 IP / 全站每小时高成本操作、每 IP 每小时新建演示的上限 |
| 503 | `NOT_READY` | `/ready` 有检查项不通过 |
| 500 | `INTERNAL` | 未预期错误（日志按 requestId 记录，已脱敏） |

任务（`Job`）状态：`queued → running → succeeded | failed | cancelled`；上游超时等可重试错误按 `min(30, 2·1.5^(n-1))` 秒退避，最多 3 次；`POST /jobs/{id}/retry` 手动重试失败任务；`POST /jobs/{id}/cancel` 协作取消。生成与导出接受 `Idempotency-Key` 头：同键重复提交返回同一任务。

## SAIG 模型接口（详见 [saig.md](saig.md)）

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/v1/ai/status?probe=true` | 公开（probe 限流 6/分） | 未配置 / 已配置未实测 / 真实可用 / 上游故障；模型名、限额、本环境调用次数；probe 调网关免费的 `GET /models` |
| POST | `/api/v1/ai/ping` | 任一会话（3/分/会话，30/时全局） | 发送「只回复 SAIG OK」，返回真实回复、本服务 requestId、上游请求 ID、耗时 |
| POST | `/api/v1/ai/chat` | 设计师/管理员（10/分） | 自定义 system prompt + 多轮对话（≤20 条） |
| POST | `/api/v1/prompt-preview` | 任一会话 | 按正在编辑的创作条件返回三套 AI 提示词正文与服务端固定附加部分；不调用模型、不写数据 |
| POST | `/api/v1/ai/projects/{id}/brief` | 项目所有者（6/分）；评委演示会话仅当 `STREETPRINT_ALLOW_JUDGE_AI=1` | 结构化输出：元素与三套构图建议（JSON Schema 校验，修复 ≤1 次）。可选请求体 `{theme, location, motifs, requirements}` 用正在编辑的条件，缺省用已保存项目 |

## 接口清单（由 OpenAPI 生成）

| 分组 | 方法 | 路径 | 说明 | 响应码 |
| --- | --- | --- | --- | --- |
| auth | GET | `/api/v1/me` | Me | 200,401,403,404,409,422,429 |
| auth | POST | `/api/v1/sessions` | Create Session | 201,401,403,404,409,422,429 |
| designs | GET | `/api/v1/designs/{design_id}` | Get Design | 200,401,403,404,409,422,429 |
| designs | PATCH | `/api/v1/designs/{design_id}` | Patch Design | 200,401,403,404,409,422,429 |
| designs | GET | `/api/v1/designs/{design_id}/versions` | List Versions | 200,401,403,404,409,422,429 |
| designs | POST | `/api/v1/designs/{design_id}/versions` | Regenerate | 202,401,403,404,409,422,429 |
| exports | GET | `/api/v1/exports/{export_id}` | Get Export | 200,401,403,404,409,422,429 |
| exports | POST | `/api/v1/projects/{project_id}/exports` | Create Export | 202,401,403,404,409,422,429 |
| exports | GET | `/api/v1/projects/{project_id}/exports` | List Exports | 200,401,403,404,409,422,429 |
| files | GET | `/api/v1/files/{file_id}` | Get File | 200,401,403,404,409,422,429 |
| generation | POST | `/api/v1/projects/{project_id}/generations` | Create Generation | 202,401,403,404,409,422,429 |
| generation | GET | `/api/v1/projects/{project_id}/revisions` | List Revisions | 200,401,403,404,409,422,429 |
| generation | GET | `/api/v1/revisions/{revision_id}` | Get Revision | 200,401,403,404,409,422,429 |
| generation | POST | `/api/v1/revisions/{revision_id}/activate` | Activate Revision | 200,401,403,404,409,422,429 |
| jobs | GET | `/api/v1/jobs/{job_id}` | Get Job | 200,401,403,404,409,422,429 |
| jobs | POST | `/api/v1/jobs/{job_id}/cancel` | Cancel Job | 200,401,403,404,409,422,429 |
| jobs | POST | `/api/v1/jobs/{job_id}/retry` | Retry Job | 200,401,403,404,409,422,429 |
| judge | POST | `/api/v1/demo-sessions` | Create Demo | 201 |
| judge | GET | `/api/v1/demo-sessions/current` | Current Demo | 200,422 |
| judge | POST | `/api/v1/demo-sessions/current/reset` | Reset Demo | 200,422 |
| judge | GET | `/api/v1/judge/cases` | Cases | 200,422 |
| judge | GET | `/api/v1/judge/fixtures` | Fixtures | 200 |
| judge | GET | `/api/v1/judge/fixtures/{name}` | Fixture File | 200,422 |
| judge | POST | `/api/v1/judge/import` | Import Material | 200,422 |
| judge | GET | `/api/v1/judge/overview` | Overview | 200 |
| judge | GET | `/api/v1/judge/report` | Report | 200,422 |
| judge | POST | `/api/v1/judge/runs` | Start Run | 202,422 |
| judge | GET | `/api/v1/judge/runs` | List Runs | 200,422 |
| judge | POST | `/api/v1/judge/runs/batch` | Batch Runs | 202,422 |
| judge | GET | `/api/v1/judge/runs/{run_id}` | Get Run | 200,422 |
| judge | POST | `/api/v1/judge/runs/{run_id}/manual` | Manual Verdict | 200,422 |
| judge | GET | `/api/v1/judge/samples` | Samples | 200 |
| placements | GET | `/api/v1/placements/{placement_id}` | Get Placement | 200,401,403,404,409,422,429 |
| placements | PATCH | `/api/v1/placements/{placement_id}` | Patch Placement | 200,401,403,404,409,422,429 |
| placements | GET | `/api/v1/placements/{placement_id}/proof` | Proof Pdf | 200,401,403,404,409,422,429 |
| placements | POST | `/api/v1/placements/{placement_id}/reset` | Reset Placement | 200,401,403,404,409,422,429 |
| placements | POST | `/api/v1/placements/{placement_id}/undo` | Undo Placement | 200,401,403,404,409,422,429 |
| placements | GET | `/api/v1/projects/{project_id}/placements` | List Placements | 200,401,403,404,409,422,429 |
| preflight | POST | `/api/v1/projects/{project_id}/preflight` | Run Preflight | 200,401,403,404,409,422,429 |
| preflight | GET | `/api/v1/projects/{project_id}/preflight` | Get Preflight | 200,401,403,404,409,422,429 |
| projects | GET | `/api/v1/projects` | List Projects | 200,401,403,404,409,422,429 |
| projects | POST | `/api/v1/projects` | Create Project | 201,401,403,404,409,422,429 |
| projects | GET | `/api/v1/projects/{project_id}` | Get Project | 200,401,403,404,409,422,429 |
| projects | PATCH | `/api/v1/projects/{project_id}` | Patch Project | 200,401,403,404,409,422,429 |
| sources | GET | `/api/v1/projects/{project_id}/sources` | List Sources | 200,401,403,404,409,422,429 |
| sources | POST | `/api/v1/projects/{project_id}/sources` | Upload Source | 201,401,403,404,409,413,415,422,429 |
| sources | GET | `/api/v1/projects/{project_id}/sources.csv` | Sources Csv | 200,401,403,404,409,422,429 |
| sources | PATCH | `/api/v1/sources/{source_id}` | Patch Source | 200,401,403,404,409,422,429 |
| sources | DELETE | `/api/v1/sources/{source_id}` | Delete Source | 204,401,403,404,409,422,429 |
| sources | POST | `/api/v1/versions/{version_id}/reviews` | Review Version | 201,401,403,404,409,422,429 |
| specs | GET | `/api/v1/projects/{project_id}/specs` | List Specs | 200,401,403,404,409,422,429 |
| specs | POST | `/api/v1/projects/{project_id}/specs/import` | Import Specs | 200,401,403,404,409,422,429 |
| specs | PUT | `/api/v1/projects/{project_id}/specs/{product}` | Put Spec | 200,401,403,404,409,422,429 |
| specs | GET | `/api/v1/projects/{project_id}/specs/{product}/versions` | Spec History | 200,401,403,404,409,422,429 |
| system | GET | `/api/v1/health` | Health | 200 |
| system | GET | `/api/v1/ready` | Ready | 200 |

## 可运行示例（开发环境 8122）

```bash
B=http://127.0.0.1:8122/api/v1
TOKEN=$(curl -s -X POST $B/sessions -H 'Content-Type: application/json' -d '{"label":"小林"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
H="Authorization: Bearer $TOKEN"
PID=$(curl -s -X POST $B/projects -H "$H" -H 'Content-Type: application/json' \
  -d '{"theme":"巴公房子","motifs":["红砖","阳台","梧桐"],"preserveArchitecture":true}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
JOB=$(curl -s -X POST $B/projects/$PID/generations -H "$H" -H 'Idempotency-Key: demo-1' -H 'Content-Type: application/json' \
  -d '{"provider":"procedural"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["job"]["id"])')
sleep 3; curl -s $B/jobs/$JOB -H "$H" | python3 -m json.tool | head -20
curl -s $B/projects/$PID/placements -H "$H" | python3 -c 'import sys,json;[print(p["slot"],p["product"],p["geometry"]["effective_ppi"]) for p in json.load(sys.stdin)]'
curl -s -X PUT $B/projects/$PID/specs/postcard -H "$H" -H 'Content-Type: application/json' -d '{"widthMm":0,"heightMm":100,"bleedMm":3}'   # → 422 INVALID_SPEC
curl -s -X POST $B/projects/$PID/exports -H "$H" -H 'Content-Type: application/json' -d '{"mode":"production"}'                          # → 409 EXPORT_BLOCKED（原貌待复核）
curl -s $B/projects/$PID/sources.csv -H "$H" -o 素材来源表.csv
curl -s -X POST $B/projects/$PID/generations -H "$H" -H 'Content-Type: application/json' -d '{"provider":"saig"}'                        # → 409 PROVIDER_NOT_CONFIGURED
```

复核三套原貌后再导出：

```bash
for V in $(curl -s $B/projects/$PID -H "$H" | python3 -c 'import sys,json;print(json.load(sys.stdin)["activeRevisionId"])' | xargs -I{} curl -s $B/revisions/{} -H "$H" | python3 -c 'import sys,json;[print(d["activeVersion"]["id"]) for d in json.load(sys.stdin)["designs"]]'); do
  curl -s -X POST $B/versions/$V/reviews -H "$H" -H 'Content-Type: application/json' -d '{"status":"approved","reviewer":"复核人","basis":"自摄立面照片 OWN-001 对照"}' >/dev/null; done
EXP=$(curl -s -X POST $B/projects/$PID/exports -H "$H" -H 'Content-Type: application/json' -d '{"mode":"production"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["export"]["id"])')
sleep 8; URL=$(curl -s $B/exports/$EXP -H "$H" | python3 -c 'import sys,json;print(json.load(sys.stdin)["file"]["downloadUrl"])')
curl -s "http://127.0.0.1:8122$URL" -o 打样包.zip && unzip -l 打样包.zip | head -30
```
