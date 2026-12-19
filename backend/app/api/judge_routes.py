"""Judge-facing API: public overview & materials, isolated demo sessions, case runs, reports."""
from __future__ import annotations

import csv
import html
import io
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from ..config import APP_VERSION, FIXTURES_DIR, REPO_ROOT, settings
from ..db import get_db
from ..models import DesignVersion, Design, File, JudgeRun, Owner, Project, Revision, new_id, now
from .. import schemas as S
from ..services import jobs as J
from ..services import providers
from ..services.demo import load_demo_project, sample_owner, wipe_owner_data
from ..services.judge import CASE_META, load_cases
from .deps import ApiError, Principal, client_ip, limiter, new_token, optional_principal, lenient_principal, require_judge, token_hash
from .serial import file_out, job_out

router = APIRouter(prefix="/api/v1")

BRIEF = {
    "no": "#22", "title": "老街文创图案设计助手", "client": "江岸区墨以文化", "seat": "T04 文化创意与内容", "level": "A · 80 分", "deadline": "12.19 18:00",
    "pain": "江岸老街故事多，想快速做出一批好卖的文创；素材必须自有、公有领域或 AI 生成并标识。",
    "questions": ["输入一个江岸主题，能否得到 3 套真正不同的图案？", "能否自动套到明信片、帆布袋、冰箱贴并出带出血的印刷尺寸稿？", "每件成品能否追溯素材来源、AI 标识与建筑原貌复核？"],
    "rubric": [["图案能直接打样", 35], ["3 种产品尺寸正确、带出血", 25], ["素材来源表完整", 20], ["说明完整", 20]],
    "redlines": ["只用自有或公有领域素材", "AI 生成内容加标识", "历史建筑表现要尊重原貌"],
}
SCOPE = [
    {"item": "主题 → 3 套不同构图/视觉语言的图案（朱砂木刻 / 蓝晒立面 / 窗格四方连续）", "state": "done", "note": "两条真实路径：本地程序化生成（非 AI）与 SAIG AI 生成；记录 seed、请求 ID、模型版本"},
    {"item": "SAIG 模型网关（AI）", "state": "saig", "note": ""},
    {"item": "单套重试 / 锁定 / 切换版本 / 重开 / 历史版本", "state": "done", "note": ""},
    {"item": "3 × 3 = 9 个持久化套用配置（缩放、位移、锁定比例、居中、撤销、重置）", "state": "done", "note": "预览与出稿共用同一几何模型"},
    {"item": "mm 建模生产 PDF：TrimBox / BleedBox / 外扩 MediaBox / 裁切标记 / 出血实际延展", "state": "done", "note": ""},
    {"item": "预检：分辨率、空白出血、安全线、来源、AI 标识、原貌复核", "state": "done", "note": ""},
    {"item": "CMYK / ICC / PDF/X", "state": "disabled", "note": "无厂家 ICC，不做假转换；界面禁用并说明"},
    {"item": "来源表 CSV、九件 ZIP（PDF、校验稿、样机、清单、校验和、说明）", "state": "done", "note": ""},
    {"item": "真实打样 / 印厂签样", "state": "pending", "note": "需人工打印与签样"},
]
def _scope():
    from ..services import saig

    st = saig.status_public()
    row = {"item": "SAIG 模型网关（AI 文本 / 视觉 / 图像）", "state": "blocked",
           "note": "未配置：界面与 /ready 显示「未配置」，不冒充；可用本地程序生成"}
    if st["state"] in ("configured", "available", "upstream_error"):
        row = {"item": "SAIG 模型网关（AI 文本 / 视觉 / 图像）", "state": "done" if st["state"] != "upstream_error" else "pending",
               "note": f"{st['label']}：图像 {st['imageModel']}，文本/视觉 {st['textModel']}；三套可走真实 AI 生成，印面与来源表标「AI 生成」；"
                       + ("评委演示会话默认实时调用（STREETPRINT_ALLOW_JUDGE_AI=1），失败时降级为程序生成并标注"
                          if settings.allow_judge_ai else "本机已设 STREETPRINT_ALLOW_JUDGE_AI=0：评委会话只用程序生成并标注原因")}
    return [row if r["state"] == "saig" else r for r in SCOPE]


FIXTURE_FILES = ["briefs.json", "print-spec.json", "expected-manifest.csv", "sources-template.csv", "cases.json", "size-check.pdf"]
VERDICT_LABEL = {"pass": "通过", "fail": "未通过", "blocked": "阻塞", "manual": "待人工复核", "untested": "未测"}


@router.get("/judge/overview", tags=["judge"])
def overview(db: Session = Depends(get_db)):
    from .routes import readiness

    rd = readiness(db)
    return {
        "brief": BRIEF, "scope": _scope(), "status": rd, "app": {"name": "街印 StreetPrint", "version": APP_VERSION, "env": settings.env},
        "model": {"generator": providers.provider_status()},
        "demoScript": [
            {"minute": "0–1", "title": "业务问题与素材", "tab": "create", "action": "看题面与红线，加载演示：巴公房子"},
            {"minute": "1–2", "title": "主功能：三套图案 → 套用商品", "tab": "apply", "action": "比较三套方案，选 A 套到三类商品"},
            {"minute": "2–3", "title": "新输入或分支", "tab": "create", "action": "换主题（如黎黄陂路）重新生成，或单套重试/锁定/切换版本"},
            {"minute": "3–4", "title": "异常与红线", "tab": "sources", "action": "清空一条来源证明 → 导出被拒；原貌待复核阻止出稿；宽度改 0 报错"},
            {"minute": "4–5", "title": "下载成果与对照验收", "tab": "export", "action": "完成复核后导出九件包，用 pypdf/尺子核对"},
        ],
        "fallback": "现场失败时：使用「样本」项目（已明确标注为预生成样本，不是本次生成）讲解流程，并展示 evidence/ 中的真实截图与脱敏报告；不会伪装成实时执行。",
    }


@router.get("/judge/fixtures", tags=["judge"])
def fixtures():
    out = []
    for n in FIXTURE_FILES:
        p = FIXTURES_DIR / n
        if p.exists():
            out.append({"name": n, "bytes": p.stat().st_size, "url": f"/api/v1/judge/fixtures/{n}", "note": "仅为标尺，不是成品" if n == "size-check.pdf" else ""})
    kit = REPO_ROOT / "docs" / "kit.zip"
    if kit.exists():
        out.append({"name": "kit.zip", "bytes": kit.stat().st_size, "url": "/api/v1/judge/fixtures/kit.zip", "note": "全部测试材料"})
    return out


@router.get("/judge/fixtures/{name}", tags=["judge"])
def fixture_file(name: str):
    if name == "kit.zip":
        p = REPO_ROOT / "docs" / "kit.zip"
    elif name in FIXTURE_FILES:
        p = FIXTURES_DIR / name
    else:
        raise ApiError(404, "NOT_FOUND", "没有这个测试材料")
    mime = {"json": "application/json", "csv": "text/csv; charset=utf-8", "pdf": "application/pdf", "zip": "application/zip"}[name.rsplit(".", 1)[1]]
    return FileResponse(p, media_type=mime, filename=name)


@router.get("/judge/samples", tags=["judge"])
def samples(db: Session = Depends(get_db)):
    so = sample_owner(db)
    db.commit()
    out = []
    for proj in db.query(Project).filter(Project.owner_id == so.id).order_by(Project.created_at).all():
        if not proj.active_revision_id:
            continue
        designs = []
        for d in db.query(Design).filter(Design.revision_id == proj.active_revision_id).order_by(Design.slot).all():
            v = db.get(DesignVersion, d.active_version_id) if d.active_version_id else None
            if not v:
                continue
            designs.append({"slot": d.slot, "name": d.name, "thumb": file_out(db.get(File, v.thumb_file_id)), "generatedAt": v.generated_at, "provider": v.provider, "seed": v.seed,
                            "label": f"样本 · 预生成于 {v.generated_at.strftime('%Y-%m-%d %H:%M') if v.generated_at else '?'}，不是本次生成"})
        out.append({"theme": proj.theme, "motifs": proj.motifs, "designs": designs})
    return out


@router.get("/judge/cases", tags=["judge"])
def cases(p: Optional[Principal] = Depends(lenient_principal), db: Session = Depends(get_db)):
    base = [{**c, **CASE_META.get(c["id"], {"automation": "manual", "note": ""}), "custom": False} for c in load_cases()]
    if p and p.owner:
        for jr in db.query(JudgeRun).filter(JudgeRun.owner_id == p.id, JudgeRun.case_id.like("X-%"), JudgeRun.status == "definition").all():
            c = json.loads(jr.case_input)
            base.append({**c, "automation": "auto", "note": "评委导入的新主题（盲测输入）", "custom": True})
    return base


# ------------------------------------------------------------------ demo sessions

def _demo_owner(p: Principal, db: Session) -> Owner:
    if not p.owner or not p.owner.is_demo:
        raise ApiError(403, "FORBIDDEN", "仅评委演示会话可用")
    return p.owner


@router.post("/demo-sessions", response_model=S.DemoOut, status_code=201, tags=["judge"])
def create_demo(request: Request, db: Session = Depends(get_db)):
    limiter.check(f"demo:{client_ip(request)}", 20, 60)
    tok = new_token()
    n = db.query(Owner).filter(Owner.is_demo.is_(True)).count() + 1
    o = Owner(id=new_id("demo"), role="judge", token_hash=token_hash(tok), label=f"评委演示 #{n}", is_demo=True, meta={})
    db.add(o)
    db.flush()
    try:
        proj = load_demo_project(db, o)
    except RuntimeError as e:
        db.rollback()
        raise ApiError(503, "NOT_READY", str(e))
    o.meta = {"primaryProjectId": proj.id}
    db.commit()
    return {"token": tok, "demoId": o.id, "projectId": proj.id, "label": o.label}


@router.get("/demo-sessions/current", tags=["judge"])
def current_demo(p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    projects = db.query(Project).filter(Project.owner_id == o.id).order_by(Project.created_at).all()
    return {"demoId": o.id, "label": o.label, "primaryProjectId": (o.meta or {}).get("primaryProjectId"), "createdAt": o.created_at,
            "projects": [{"id": x.id, "theme": x.theme, "isSample": x.is_sample} for x in projects]}


@router.post("/demo-sessions/current/reset", tags=["judge"])
def reset_demo(body: S.ResetIn, p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    """Clears only this demo session's projects, files, jobs and runs, then reloads the sample project."""
    o = _demo_owner(p, db)
    if body.confirm != "RESET":
        raise ApiError(422, "CONFIRM_REQUIRED", "请输入 RESET 确认清空本次演示")
    removed = wipe_owner_data(db, o)
    proj = load_demo_project(db, o)
    o.meta = {"primaryProjectId": proj.id}
    db.commit()
    return {"demoId": o.id, "projectId": proj.id, "removedFiles": removed}


# ------------------------------------------------------------------ runs

def _run_out(db: Session, r: JudgeRun) -> dict:
    job = db.get(J.Job, r.job_id) if r.job_id else None
    case = next((c for c in load_cases() if c["id"] == r.case_id), None)
    return {
        "id": r.id, "caseId": r.case_id, "input": (case or {}).get("input") or r.case_input, "expected": (case or {}).get("expected") or r.expected,
        "status": r.status, "verdict": r.verdict, "verdictLabel": VERDICT_LABEL.get(r.verdict, r.verdict), "basis": r.basis, "automation": r.automation,
        "actual": r.actual, "steps": r.steps, "artifacts": [dict(a, url=(file_out(db.get(File, a["fileId"])) or {}).get("url") if a.get("fileId") else None) for a in (r.artifacts or [])],
        "manual": r.manual, "environment": r.environment, "startedAt": r.started_at, "finishedAt": r.finished_at, "durationMs": r.duration_ms,
        "createdAt": r.created_at, "job": job_out(job),
    }


def _enqueue_run(db: Session, o: Owner, case_id: str) -> JudgeRun:
    meta = CASE_META.get(case_id, {"automation": "auto"})
    run = JudgeRun(id=new_id("jr"), owner_id=o.id, case_id=case_id, status="queued", automation=meta["automation"], manual={})
    if case_id.startswith("X-"):
        d = db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.case_id == case_id, JudgeRun.status == "definition").first()
        if not d:
            raise ApiError(404, "NOT_FOUND", "没有这个导入用例")
        run.case_input, run.expected = d.case_input, d.expected
    db.add(run)
    db.flush()
    job = J.enqueue(db, owner_id=o.id, kind="judge_run", payload={"run_id": run.id}, max_attempts=1)
    run.job_id = job.id
    return run


@router.post("/judge/runs", status_code=202, tags=["judge"])
def start_run(body: S.JudgeRunIn, p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    known = {c["id"] for c in load_cases()}
    if body.caseId not in known and not body.caseId.startswith("X-"):
        raise ApiError(404, "NOT_FOUND", "没有这个用例")
    limiter.check(f"judge-run:{o.id}", 30, 60)
    active = db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.case_id == body.caseId, JudgeRun.status.in_(["queued", "running"])).first()
    if active:
        raise ApiError(409, "DUPLICATE_SUBMISSION", "该用例正在执行", {"runId": active.id})
    run = _enqueue_run(db, o, body.caseId)
    db.commit()
    return _run_out(db, run)


@router.post("/judge/runs/batch", status_code=202, tags=["judge"])
def batch_runs(p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    """Queue every automatable case (each runs independently, in order)."""
    o = _demo_owner(p, db)
    limiter.check(f"judge-batch:{o.id}", 4, 60)
    runs = []
    for c in load_cases():
        if CASE_META.get(c["id"], {}).get("automation") in ("auto", "partial"):
            active = db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.case_id == c["id"], JudgeRun.status.in_(["queued", "running"])).first()
            if not active:
                runs.append(_enqueue_run(db, o, c["id"]))
    db.commit()
    return [_run_out(db, r) for r in runs]


@router.get("/judge/runs", tags=["judge"])
def list_runs(p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    rs = db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.status != "definition").order_by(JudgeRun.created_at.desc()).limit(200).all()
    return [_run_out(db, r) for r in rs]


@router.get("/judge/runs/{run_id}", tags=["judge"])
def get_run(run_id: str, p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    r = db.get(JudgeRun, run_id)
    if not r or r.owner_id != o.id:
        raise ApiError(404, "NOT_FOUND", "没有这次实测")
    return _run_out(db, r)


@router.post("/judge/runs/{run_id}/manual", tags=["judge"])
def manual_verdict(run_id: str, body: S.ManualVerdictIn, p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    r = db.get(JudgeRun, run_id)
    if not r or r.owner_id != o.id:
        raise ApiError(404, "NOT_FOUND", "没有这次实测")
    if r.status not in ("done",):
        raise ApiError(409, "CONFLICT", "执行完成后才能人工判定")
    r.manual = {"verdict": body.verdict, "reviewer": body.reviewer, "note": body.note, "at": now().isoformat()}
    db.commit()
    return _run_out(db, r)


@router.post("/judge/import", tags=["judge"])
def import_material(body: dict, p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    """Import judge materials: {kind:'briefs', data:[{theme, motifs, preserveArchitecture}]} creates blind theme cases;
    {kind:'print-spec', data:[...]} replaces this demo's specs (validated all-or-nothing)."""
    o = _demo_owner(p, db)
    kind, data = body.get("kind"), body.get("data")
    if not isinstance(data, list) or not data or len(data) > 20:
        raise ApiError(422, "VALIDATION_ERROR", "data 需为 1–20 项数组")
    if kind == "briefs":
        made = []
        n = db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.status == "definition").count()
        for it in data:
            theme = str((it or {}).get("theme") or "").strip()
            if not theme:
                made.append({"skipped": True, "reason": "空主题被拒绝", "input": it})
                continue
            motifs = [str(m).strip() for m in (it.get("motifs") or []) if str(m).strip()][:8]
            n += 1
            cid = f"X-{n:02d}"
            text = f"{theme}｜保留{'、'.join(motifs)}" if motifs else theme
            case = {"id": cid, "input": text, "expected": "三套独立图案响应新主题（评委导入的未见输入，自动部分 + 人工观感）", "tag": "导入", "kind": "theme"}
            db.add(JudgeRun(id=new_id("jr"), owner_id=o.id, case_id=cid, status="definition", case_input=json.dumps(case, ensure_ascii=False), expected=case["expected"], automation="auto"))
            made.append(case)
        db.commit()
        return {"kind": kind, "cases": made}
    if kind == "print-spec":
        from .routes import import_specs

        pid = (o.meta or {}).get("primaryProjectId")
        if not pid:
            raise ApiError(409, "CONFLICT", "没有演示项目")
        return {"kind": kind, "specs": import_specs(pid, data, p, db)}
    raise ApiError(422, "VALIDATION_ERROR", "kind 只能是 briefs 或 print-spec")


def _report_rows(db: Session, o: Owner) -> List[dict]:
    latest = {}
    for r in db.query(JudgeRun).filter(JudgeRun.owner_id == o.id, JudgeRun.status != "definition").order_by(JudgeRun.created_at.asc()).all():
        latest[r.case_id] = r
    rows = []
    for c in load_cases():
        r = latest.get(c["id"])
        rows.append(_row(db, c, r))
    for cid, r in latest.items():
        if cid.startswith("X-"):
            c = json.loads(r.case_input)
            rows.append(_row(db, c, r))
    return rows


def _row(db, c, r) -> dict:
    manual = (r.manual or {}) if r else {}
    auto_v = r.verdict if r else "untested"
    final = manual.get("verdict") or auto_v
    return {
        "caseId": c["id"], "tag": c.get("tag", ""), "input": c["input"], "expected": c["expected"], "runId": r.id if r else None,
        "autoVerdict": VERDICT_LABEL.get(auto_v, auto_v), "manualVerdict": VERDICT_LABEL.get(manual.get("verdict"), "") if manual else "",
        "finalVerdict": VERDICT_LABEL.get(final, final), "basis": (r.basis if r else "未执行"), "reviewer": manual.get("reviewer", ""), "note": manual.get("note", ""),
        "env": (r.environment or {}).get("env", settings.env) if r else settings.env, "realOrSandbox": "本地真实执行（程序化生成，非 AI；无外部服务）" if r else "",
        "startedAt": r.started_at.isoformat() if r and r.started_at else "", "durationMs": r.duration_ms if r else 0,
        "evidence": [a.get("label") + " " + (a.get("sha256") or "")[:16] for a in ((r.artifacts or []) if r else [])],
        "requestIds": [s.get("requestId") for s in ((r.steps or []) if r else [])][:12],
    }


@router.get("/judge/report", tags=["judge"])
def report(format: str = Query("json", pattern="^(json|csv|html)$"), p: Principal = Depends(require_judge), db: Session = Depends(get_db)):
    o = _demo_owner(p, db)
    rows = _report_rows(db, o)
    head = {"title": "#22 老街文创图案设计助手 · 评委实测报告", "notice": "示例判定由系统按用例预期自动比对或待人工确认，不是老师打分。", "env": settings.env, "version": APP_VERSION,
            "demoId": o.id, "generatedAt": now().isoformat(), "counts": {}}
    for r in rows:
        head["counts"][r["finalVerdict"]] = head["counts"].get(r["finalVerdict"], 0) + 1
    if format == "json":
        return Response(json.dumps({"report": head, "rows": rows}, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename=judge-report-22.json"})
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["# 示例判定不是老师打分", head["generatedAt"], head["env"], head["version"]])
        keys = ["caseId", "tag", "input", "expected", "autoVerdict", "manualVerdict", "finalVerdict", "basis", "reviewer", "note", "env", "realOrSandbox", "startedAt", "durationMs", "evidence", "requestIds", "runId"]
        w.writerow(keys)
        for r in rows:
            w.writerow([("；".join(r[k]) if isinstance(r[k], list) else r[k]) for k in keys])
        return Response(("\ufeff" + buf.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=judge-report-22.csv"})
    e = html.escape
    trs = "".join(
        f"<tr><td>{e(r['caseId'])}</td><td>{e(r['tag'])}</td><td>{e(r['input'])}</td><td>{e(r['expected'])}</td><td><b>{e(r['finalVerdict'])}</b><br><small>自动：{e(r['autoVerdict'])} 人工：{e(r['manualVerdict'] or '—')}</small></td><td>{e(r['basis'])}<br><small>{e(r['note'])}</small></td><td><small>{e('；'.join(r['evidence']))}</small></td><td><small>{e(r['startedAt'][:19])}<br>{r['durationMs']} ms</small></td></tr>"
        for r in rows)
    doc = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{e(head['title'])}</title>
<style>body{{font:13px/1.5 -apple-system,"PingFang SC",sans-serif;margin:24px;color:#37251e}}h1{{font-family:"Songti SC",serif}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #d9c9b6;padding:6px;vertical-align:top;text-align:left}}th{{background:#f6ebdf}}.note{{background:#fff4e5;padding:8px;border-left:3px solid #e8632b}}@media print{{body{{margin:8mm}}}}</style>
<h1>{e(head['title'])}</h1><p class="note">{e(head['notice'])}</p>
<p>环境：{e(head['env'])}　版本：{e(head['version'])}　演示：{e(o.id)}　生成：{e(head['generatedAt'][:19])}　统计：{e(json.dumps(head['counts'], ensure_ascii=False))}</p>
<table><tr><th>题号</th><th>类型</th><th>输入</th><th>预期</th><th>判定</th><th>依据</th><th>证据</th><th>时间</th></tr>{trs}</table></html>"""
    return Response(doc, media_type="text/html; charset=utf-8")
