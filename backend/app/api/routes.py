"""Product API (/api/v1). Every resource access is checked against the caller's ownership."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, File as FormFile, Form, Header, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import APP_VERSION, FONT_PATH, FONT_SHA256, settings
from ..db import get_db
from ..models import (
    ArchitectureReview, Design, DesignVersion, Export, File, Job, Owner, Placement, ProductSpec, Project, Revision, Source,
    SourceLink, SpecVersion, WorkerHeartbeat, new_id, now,
)
from .. import schemas as S
from ..services import geometry as G
from ..services import jobs as J
from ..services import providers
from ..services.exporter import blocking_summary, preflight_all
from ..services.generation import current_items, ensure_specs, load_master, regenerate_slot, start_revision
from ..services.pdfgen import build_pdf, slug_for
from ..services.preflight import run_for_placement
from ..services.render import render_bleed_raster
from ..services.sources import KINDS, next_code
from ..services.storage import abs_path, save_bytes, sha256_path
from .deps import (
    ApiError, Principal, ROLE_LABEL, client_ip, lenient_principal, serialized, limiter, new_token, optional_principal, own_project, require_principal,
    require_writer, token_hash, verify_sig,
)
from .serial import (
    design_out, export_out, file_out, job_out, placement_out, project_out, revision_out, source_out, spec_out, version_out,
)

router = APIRouter(prefix="/api/v1")
ERR = {401: {"model": S.ErrorBody}, 403: {"model": S.ErrorBody}, 404: {"model": S.ErrorBody}, 409: {"model": S.ErrorBody}, 422: {"model": S.ErrorBody}, 429: {"model": S.ErrorBody}}


# ------------------------------------------------------------------ system

@router.get("/health", tags=["system"])
def health():
    return {"status": "ok", "app": "streetprint", "version": APP_VERSION, "env": settings.env, "time": now().isoformat()}


def readiness(db: Session) -> dict:
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        checks["database"] = {"ok": True, "detail": f"SQLite {settings.db_path.name}，迁移版本 {rev}"}
    except Exception as e:  # pragma: no cover
        checks["database"] = {"ok": False, "detail": f"数据库不可用：{type(e).__name__}"}
    try:
        probe = settings.files_dir / ".probe"
        probe.write_text("ok")
        probe.unlink()
        checks["files"] = {"ok": True, "detail": "文件目录可写"}
    except OSError as e:
        checks["files"] = {"ok": False, "detail": f"文件目录不可写：{e.strerror}"}
    font_ok = FONT_PATH.exists() and sha256_path(FONT_PATH) == FONT_SHA256
    checks["font"] = {"ok": font_ok, "detail": "ZCOOL XiaoWei（OFL 1.1）已就绪" if font_ok else "字体缺失或校验失败，请运行 scripts/sp init"}
    hb = db.query(WorkerHeartbeat).filter(WorkerHeartbeat.env == settings.env).order_by(WorkerHeartbeat.seen_at.desc()).first()
    age = None
    if hb:
        seen = hb.seen_at if hb.seen_at.tzinfo else hb.seen_at.replace(tzinfo=timezone.utc)
        age = (now() - seen).total_seconds()
    checks["worker"] = {"ok": age is not None and age < 20, "detail": (f"worker 心跳 {age:.0f}s 前" if age is not None else "未检测到 worker")}
    prov = providers.provider_status()
    ok = all(c["ok"] for c in checks.values())
    queued = db.query(Job).filter(Job.status == "queued").count()
    running = db.query(Job).filter(Job.status == "running").count()
    from . import public_mode

    return {"status": "ready" if ok else "degraded", "env": settings.env, "version": APP_VERSION, "checks": checks, "providers": prov,
            "queue": {"queued": queued, "running": running}, "mode": public_mode.describe()}


@router.get("/ready", tags=["system"])
def ready(db: Session = Depends(get_db)):
    body = readiness(db)
    return Response(content=__import__("json").dumps(body, ensure_ascii=False, default=str), media_type="application/json", status_code=200 if body["status"] == "ready" else 503)


# ------------------------------------------------------------------ sessions

@router.post("/sessions", response_model=S.SessionOut, tags=["auth"], responses=ERR, status_code=201)
def create_session(body: S.SessionIn, request: Request, db: Session = Depends(get_db)):
    limiter.check(f"session:{client_ip(request)}", 30, 60)
    tok = new_token()
    o = Owner(id=new_id("own"), role="designer", token_hash=token_hash(tok), label=body.label.strip() or "设计师")
    db.add(o)
    db.commit()
    return {"token": tok, "ownerId": o.id, "role": o.role, "label": o.label}


@router.get("/me", response_model=S.MeOut, tags=["auth"], responses=ERR)
def me(p: Principal = Depends(require_principal)):
    return {"ownerId": p.id, "role": p.role, "roleLabel": ROLE_LABEL.get(p.role, p.role), "label": p.owner.label if p.owner else "管理员", "isDemo": bool(p.owner and p.owner.is_demo)}


# ------------------------------------------------------------------ projects

@router.get("/projects", response_model=List[S.ProjectOut], tags=["projects"], responses=ERR)
def list_projects(p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    q = db.query(Project)
    if not p.is_admin:
        q = q.filter(Project.owner_id == p.id)
    return [project_out(db, x) for x in q.order_by(Project.updated_at.desc()).limit(100).all()]


@router.post("/projects", response_model=S.ProjectOut, status_code=201, tags=["projects"], responses=ERR)
def create_project(body: S.ProjectIn, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    if p.is_admin:
        raise ApiError(403, "FORBIDDEN", "管理员不创建业务项目")
    limiter.check(f"project:{p.id}", 30, 60)
    proj = Project(
        id=new_id("prj"), owner_id=p.id, theme=body.theme, location=body.location.strip(), motifs=body.motifs, style_prefs=body.stylePrefs,
        requirements=body.requirements.strip(), preserve_architecture=body.preserveArchitecture, architecture_constraints=body.architectureConstraints.strip(),
    )
    db.add(proj)
    db.flush()
    specs = ensure_specs(db, proj)
    db.commit()
    return project_out(db, proj, specs)


@router.get("/projects/{project_id}", response_model=S.ProjectOut, tags=["projects"], responses=ERR)
def get_project(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    return project_out(db, proj, ensure_specs(db, proj))


@router.patch("/projects/{project_id}", response_model=S.ProjectOut, tags=["projects"], responses=ERR)
@serialized("project_id", "project")
def patch_project(project_id: str, body: S.ProjectPatch, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    if body.version != proj.version:
        raise ApiError(409, "CONFLICT", "项目已被其他操作修改，请刷新后重试", {"currentVersion": proj.version})
    if body.theme is not None:
        proj.theme = body.theme
    if body.location is not None:
        proj.location = body.location.strip()
    if body.motifs is not None:
        proj.motifs = S.ProjectIn.motifs_clean(body.motifs)
    if body.stylePrefs is not None:
        proj.style_prefs = body.stylePrefs
    if body.requirements is not None:
        proj.requirements = body.requirements.strip()
    if body.preserveArchitecture is not None:
        proj.preserve_architecture = body.preserveArchitecture
    if body.architectureConstraints is not None:
        proj.architecture_constraints = body.architectureConstraints.strip()
    proj.version += 1
    proj.updated_at = now()
    db.commit()
    return project_out(db, proj, ensure_specs(db, proj))


# ------------------------------------------------------------------ generation, revisions, designs

def _resolve_provider(p: Principal, requested: Optional[str]) -> Tuple[str, Optional[str]]:
    """No provider given: real AI (SAIG) whenever it is configured and this session may spend on it; otherwise the local
    procedural generator, with the reason written on the revision so it is never mistaken for AI output."""
    if requested:
        return requested, None
    st = providers.provider_status()
    ai = [k for k in providers.AI_ORDER if st[k]["state"] == "configured"]  # SAIG first (the original); 火山方舟 is an added option
    if not ai:
        return "procedural", "AI 图像服务未配置（火山方舟 / SAIG）：已改用本地程序生成（非 AI）"
    if p.role == "judge" and not settings.allow_judge_ai:
        return "procedural", "评委演示会话未开放收费 AI（STREETPRINT_ALLOW_JUDGE_AI=0）：已改用本地程序生成（非 AI）"
    return ai[0], None


def _check_provider(p: Principal, provider: str, simulate: Optional[str]) -> None:
    st = providers.provider_status()
    if provider not in st:
        raise ApiError(422, "PROVIDER_NOT_AVAILABLE", f"生成服务 {provider} 在当前环境不可用")
    if provider == "saig" and st["saig"]["state"] != "configured":
        raise ApiError(409, "PROVIDER_NOT_CONFIGURED", "SAIG 图像网关未配置；可改用本地程序化生成，或查看已有样本", {"env": st["saig"]["env"]})
    if provider == "volc" and st["volc"]["state"] != "configured":
        raise ApiError(409, "PROVIDER_NOT_CONFIGURED", "火山方舟未配置（服务端缺 VOLC_ARK_API_KEY）；可改用 SAIG 或本地程序化生成", {"env": st["volc"]["env"]})
    if provider in ("saig", "volc") and p.role == "judge" and not settings.allow_judge_ai:
        raise ApiError(403, "FORBIDDEN", "评委演示会话不调用收费 AI 生成（STREETPRINT_ALLOW_JUDGE_AI=0）")
    if simulate and not (p.role == "judge" or settings.is_test or p.is_admin):
        raise ApiError(403, "FORBIDDEN", "故障演练仅评委演示会话或测试环境可用")


@router.post("/prompt-preview", tags=["generation"], responses=ERR, summary="按正在编辑的创作条件给出三套 AI 提示词（不调用模型、不写数据）")
def prompt_preview(body: S.PromptPreviewIn, p: Principal = Depends(require_principal)):
    motifs = [m.strip()[:20] for m in body.motifs if m.strip()]
    tail = providers.prompt_tail(body.preserveArchitecture, body.architectureConstraints)
    return {
        "slots": {s: {"name": providers.procedural.STYLES[s]["name"], "body": providers.prompt_body(s, body.theme.strip(), motifs, body.requirements, body.location, body.stylePrefs),
                      "tail": tail}
                  for s in ("A", "B", "C")},
        "maxBody": S.PROMPT_MAX,
        "note": "图像模型只按这些文字作画；改过的方案按你的文字生成，原貌与无文字约束由服务端固定附加",
    }


@router.post("/projects/{project_id}/generations", response_model=S.GenerationOut, status_code=202, tags=["generation"], responses=ERR)
@serialized("project_id", "gen")
def create_generation(
    project_id: str,
    body: S.GenerationIn,
    p: Principal = Depends(require_writer),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    proj = own_project(db, p, project_id)
    provider, note = _resolve_provider(p, body.provider)
    _check_provider(p, provider, body.simulate)
    if body.prompts and provider == "procedural":
        raise ApiError(422, "VALIDATION_ERROR", "程序化生成不使用提示词；自定义提示词只用于 AI 生成",
                       [{"field": "body.prompts", "message": "程序化生成不使用提示词"}])
    prior = J.find_idempotent(db, proj.owner_id, idempotency_key)
    if prior:
        rev = db.get(Revision, prior.payload["revision_id"])
        return {"revision": revision_out(db, rev, proj), "job": job_out(prior)}
    dup = J.find_active_duplicate(db, proj.owner_id, f"gen:{proj.id}")
    if dup:
        raise ApiError(409, "DUPLICATE_SUBMISSION", "该项目已有进行中的生成任务", {"jobId": dup.id})
    limiter.check(f"gen:{p.id}", 12, 60)
    for sid in body.referenceSourceIds:
        s = db.get(Source, sid)
        if not s or s.project_id != proj.id:
            raise ApiError(422, "VALIDATION_ERROR", f"参考素材 {sid} 不属于本项目")
    rev, job = start_revision(db, proj, provider, body.simulate, body.referenceSourceIds, prompts=body.prompts, provider_note=note)
    if idempotency_key:
        job.idempotency_key = idempotency_key[:120]
    db.commit()
    return {"revision": revision_out(db, rev, proj), "job": job_out(job)}


@router.get("/projects/{project_id}/revisions", response_model=List[S.RevisionOut], tags=["generation"], responses=ERR)
def list_revisions(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    revs = db.query(Revision).filter(Revision.project_id == proj.id).order_by(Revision.number.desc()).all()
    return [revision_out(db, r, proj) for r in revs]


def _rev(db: Session, p: Principal, rev_id: str) -> tuple:
    r = db.get(Revision, rev_id)
    if not r:
        raise ApiError(404, "NOT_FOUND", "版本不存在或无权访问")
    proj = own_project(db, p, r.project_id)
    return r, proj


@router.get("/revisions/{revision_id}", response_model=S.RevisionOut, tags=["generation"], responses=ERR)
def get_revision(revision_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    r, proj = _rev(db, p, revision_id)
    return revision_out(db, r, proj)


@router.post("/revisions/{revision_id}/activate", response_model=S.RevisionOut, tags=["generation"], responses=ERR)
def activate_revision(revision_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    r, proj = _rev(db, p, revision_id)
    proj.active_revision_id = r.id
    proj.updated_at = now()
    db.commit()
    return revision_out(db, r, proj)


def _design(db: Session, p: Principal, design_id: str) -> tuple:
    d = db.get(Design, design_id)
    if not d:
        raise ApiError(404, "NOT_FOUND", "方案不存在或无权访问")
    proj = own_project(db, p, d.project_id)
    return d, proj


@router.get("/designs/{design_id}", response_model=S.DesignOut, tags=["designs"], responses=ERR)
def get_design(design_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    d, _ = _design(db, p, design_id)
    return design_out(db, d)


@router.get("/designs/{design_id}/versions", response_model=List[S.VersionOut], tags=["designs"], responses=ERR)
def list_versions(design_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    d, _ = _design(db, p, design_id)
    return [version_out(db, v) for v in db.query(DesignVersion).filter(DesignVersion.design_id == d.id).order_by(DesignVersion.number.desc()).all()]


@router.post("/designs/{design_id}/versions", response_model=S.RegenerateOut, status_code=202, tags=["designs"], responses=ERR)
@serialized("design_id", "gen-slot")
def regenerate(
    design_id: str,
    body: S.RegenerateIn,
    p: Principal = Depends(require_writer),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    d, proj = _design(db, p, design_id)
    if d.locked:
        raise ApiError(409, "LOCKED", f"方案 {d.slot} 已锁定，解锁后才能重试")
    provider, note = _resolve_provider(p, body.provider)
    _check_provider(p, provider, body.simulate)
    prior = J.find_idempotent(db, proj.owner_id, idempotency_key)
    if prior:
        v = db.get(DesignVersion, prior.payload["version_ids"][0])
        return {"version": version_out(db, v), "job": job_out(prior)}
    dup = J.find_active_duplicate(db, proj.owner_id, f"gen-slot:{d.id}") or J.find_active_duplicate(db, proj.owner_id, f"gen:{proj.id}")
    if dup:
        raise ApiError(409, "DUPLICATE_SUBMISSION", "该方案已有进行中的生成任务", {"jobId": dup.id})
    limiter.check(f"gen:{p.id}", 12, 60)
    v, job = regenerate_slot(db, proj, d, provider, body.simulate, provider_note=note)
    if idempotency_key:
        job.idempotency_key = idempotency_key[:120]
    db.commit()
    return {"version": version_out(db, v), "job": job_out(job)}


@router.patch("/designs/{design_id}", response_model=S.DesignOut, tags=["designs"], responses=ERR)
@serialized("design_id", "design")
def patch_design(design_id: str, body: S.DesignPatch, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    d, _ = _design(db, p, design_id)
    if body.locked is not None:
        d.locked = body.locked
    if body.activeVersionId is not None:
        v = db.get(DesignVersion, body.activeVersionId)
        if not v or v.design_id != d.id:
            raise ApiError(422, "VALIDATION_ERROR", "版本不属于该方案")
        if v.status != "ready":
            raise ApiError(409, "CONFLICT", "该版本未就绪，不能切换")
        d.active_version_id = v.id
    db.commit()
    return design_out(db, d)


def _version(db: Session, p: Principal, version_id: str) -> tuple:
    v = db.get(DesignVersion, version_id)
    if not v:
        raise ApiError(404, "NOT_FOUND", "版本不存在或无权访问")
    d = db.get(Design, v.design_id)
    proj = own_project(db, p, d.project_id)
    return v, d, proj


@router.post("/versions/{version_id}/reviews", response_model=S.VersionOut, status_code=201, tags=["sources"], responses=ERR)
def review_version(version_id: str, body: S.ReviewIn, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    v, d, proj = _version(db, p, version_id)
    if v.status != "ready":
        raise ApiError(409, "CONFLICT", "方案未就绪，不能复核")
    db.add(ArchitectureReview(id=new_id("rv"), design_version_id=v.id, status=body.status, reviewer=body.reviewer.strip(), basis=body.basis.strip(), notes=body.notes.strip(), reviewed_at=now()))
    db.commit()
    return version_out(db, v)


# ------------------------------------------------------------------ jobs

def _job(db: Session, p: Principal, job_id: str) -> Job:
    j = db.get(Job, job_id)
    if not j or (not p.is_admin and j.owner_id != p.id):
        raise ApiError(404, "NOT_FOUND", "任务不存在或无权访问")
    return j


@router.get("/jobs/{job_id}", response_model=S.JobOut, tags=["jobs"], responses=ERR)
def get_job(job_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    return job_out(_job(db, p, job_id))


@router.post("/jobs/{job_id}/cancel", response_model=S.JobOut, tags=["jobs"], responses=ERR)
def cancel_job(job_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    j = _job(db, p, job_id)
    J.request_cancel(db, j)
    if j.status == "cancelled" and j.kind == "generate":
        _mark_versions_cancelled(db, j)
    return job_out(j)


def _mark_versions_cancelled(db: Session, j: Job) -> None:
    for vid in (j.payload or {}).get("version_ids", []):
        v = db.get(DesignVersion, vid)
        if v and v.status == "pending":
            v.status = "cancelled"
    db.commit()


@router.post("/jobs/{job_id}/retry", response_model=S.JobOut, tags=["jobs"], responses=ERR)
def retry_job(job_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    j = _job(db, p, job_id)
    if j.status not in ("failed", "cancelled"):
        raise ApiError(409, "CONFLICT", f"任务状态为 {j.status}，只有失败或已取消的任务可以重试")
    if j.kind == "generate":
        for vid in (j.payload or {}).get("version_ids", []):
            v = db.get(DesignVersion, vid)
            if v and v.status in ("failed", "cancelled"):
                v.status = "pending"
                v.error = None
    J.manual_retry(db, j)
    return job_out(j)


# ------------------------------------------------------------------ specs

@router.get("/projects/{project_id}/specs", response_model=List[S.SpecOut], tags=["specs"], responses=ERR)
def list_specs(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    specs = ensure_specs(db, proj)
    db.commit()
    return [spec_out(s) for s in specs]


def _apply_spec(db: Session, row: ProductSpec, spec: G.Spec, origin: str) -> None:
    db.add(SpecVersion(spec_id=row.id, version=row.version, data={"width_mm": row.width_mm, "height_mm": row.height_mm, "bleed_mm": row.bleed_mm, "safe_inset_mm": row.safe_inset_mm, "dpi": row.dpi, "label": row.label, "origin": row.origin}))
    row.label, row.width_mm, row.height_mm, row.bleed_mm, row.safe_inset_mm, row.dpi = spec.label, spec.width_mm, spec.height_mm, spec.bleed_mm, spec.safe_inset_mm, spec.dpi
    row.origin = origin
    row.version += 1
    row.updated_at = now()


@router.put("/projects/{project_id}/specs/{product}", response_model=S.SpecOut, tags=["specs"], responses=ERR)
@serialized("project_id", "spec")
def put_spec(project_id: str, product: str, body: S.SpecIn, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    specs = {s.product: s for s in ensure_specs(db, proj)}
    row = specs.get(product)
    if not row:
        raise ApiError(404, "NOT_FOUND", f"产品 {product} 不存在")
    if body.version is not None and body.version != row.version:
        raise ApiError(409, "CONFLICT", "规格已被修改，请刷新", {"currentVersion": row.version})
    try:
        spec = G.validate_spec({"product": product, "label": body.label or row.label, "width_mm": body.widthMm, "height_mm": body.heightMm, "bleed_mm": body.bleedMm, "safe_inset_mm": body.safeInsetMm, "dpi": body.dpi})
    except G.SpecError as e:
        raise ApiError(422, "INVALID_SPEC", e.message, {"field": e.field, "kept": spec_out(row)})
    _apply_spec(db, row, spec, "manual")
    db.commit()
    return spec_out(row)


@router.post("/projects/{project_id}/specs/import", response_model=List[S.SpecOut], tags=["specs"], responses=ERR)
@serialized("project_id", "spec")
def import_specs(project_id: str, body: List[dict], p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    """Import a print-spec.json style array (id/label/widthMm/heightMm/bleedMm/safeInsetMm/dpi). All-or-nothing."""
    proj = own_project(db, p, project_id)
    specs = {s.product: s for s in ensure_specs(db, proj)}
    if not body or len(body) > 10:
        raise ApiError(422, "INVALID_SPEC", "规格文件需为 1–10 项的数组")
    parsed = []
    for i, it in enumerate(body):
        if not isinstance(it, dict):
            raise ApiError(422, "INVALID_SPEC", f"第 {i + 1} 项不是对象")
        pid = it.get("id") or it.get("product")
        if pid not in specs:
            raise ApiError(422, "INVALID_SPEC", f"第 {i + 1} 项产品 ID {pid!r} 不在 postcard / tote-print / magnet 中", {"index": i})
        try:
            spec = G.validate_spec({"product": pid, "label": it.get("label") or specs[pid].label, "width_mm": it.get("widthMm"), "height_mm": it.get("heightMm"), "bleed_mm": it.get("bleedMm"), "safe_inset_mm": it.get("safeInsetMm", 5), "dpi": it.get("dpi", 300)})
        except G.SpecError as e:
            raise ApiError(422, "INVALID_SPEC", f"第 {i + 1} 项（{pid}）：{e.message}", {"index": i, "field": e.field})
        parsed.append(spec)
    for spec in parsed:
        _apply_spec(db, specs[spec.product], spec, "imported")
    db.commit()
    return [spec_out(s) for s in ensure_specs(db, proj)]


@router.get("/projects/{project_id}/specs/{product}/versions", tags=["specs"], responses=ERR)
def spec_history(project_id: str, product: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    row = db.query(ProductSpec).filter(ProductSpec.project_id == proj.id, ProductSpec.product == product).first()
    if not row:
        raise ApiError(404, "NOT_FOUND", "产品不存在")
    hist = db.query(SpecVersion).filter(SpecVersion.spec_id == row.id).order_by(SpecVersion.version.desc()).all()
    return {"current": spec_out(row), "history": [{"version": h.version, "data": h.data, "replacedAt": h.created_at} for h in hist]}


# ------------------------------------------------------------------ placements

def _placement(db: Session, p: Principal, placement_id: str) -> tuple:
    pl = db.get(Placement, placement_id)
    if not pl:
        raise ApiError(404, "NOT_FOUND", "套用配置不存在或无权访问")
    proj = own_project(db, p, pl.project_id)
    spec = db.query(ProductSpec).filter(ProductSpec.project_id == proj.id, ProductSpec.product == pl.product).first()
    return pl, proj, spec


@router.get("/projects/{project_id}/placements", response_model=List[S.PlacementOut], tags=["placements"], responses=ERR)
def list_placements(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    items = current_items(db, proj)
    db.commit()
    return [placement_out(db, it["placement"], it["spec"]) for it in items]


@router.get("/placements/{placement_id}", response_model=S.PlacementOut, tags=["placements"], responses=ERR)
def get_placement(placement_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    pl, _, spec = _placement(db, p, placement_id)
    return placement_out(db, pl, spec)


def _snapshot(pl: Placement) -> dict:
    return {"scaleX": pl.scale_x, "scaleY": pl.scale_y, "offsetXMm": pl.offset_x_mm, "offsetYMm": pl.offset_y_mm, "lockRatio": pl.lock_ratio}


@router.patch("/placements/{placement_id}", response_model=S.PlacementOut, tags=["placements"], responses=ERR)
@serialized("placement_id", "placement")
def patch_placement(placement_id: str, body: S.PlacementPatch, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    pl, _, spec = _placement(db, p, placement_id)
    if body.version != pl.version:
        raise ApiError(409, "CONFLICT", "套用配置已被修改，请刷新", {"currentVersion": pl.version})
    before = _snapshot(pl)
    lock = pl.lock_ratio if body.lockRatio is None else body.lockRatio
    sx = pl.scale_x if body.scaleX is None else body.scaleX
    sy = pl.scale_y if body.scaleY is None else body.scaleY
    if lock:
        if body.scaleX is not None:
            sy = sx
        elif body.scaleY is not None:
            sx = sy
        elif body.lockRatio:
            sy = sx
    ox = 0.0 if body.center else (pl.offset_x_mm if body.offsetXMm is None else body.offsetXMm)
    oy = 0.0 if body.center else (pl.offset_y_mm if body.offsetYMm is None else body.offsetYMm)
    t = G.Transform(sx, sy, ox, oy)
    try:
        G.validate_transform(t)
    except G.SpecError as e:
        raise ApiError(422, "INVALID_TRANSFORM", e.message, {"field": e.field})
    if body.viewMode is not None:
        pl.view_mode = body.viewMode
    changed = (sx, sy, ox, oy, lock) != (pl.scale_x, pl.scale_y, pl.offset_x_mm, pl.offset_y_mm, pl.lock_ratio)
    if changed:
        hist = list(pl.history or [])
        hist.append(before)
        pl.history = hist[-30:]
        pl.scale_x, pl.scale_y, pl.offset_x_mm, pl.offset_y_mm, pl.lock_ratio = sx, sy, ox, oy, lock
    pl.version += 1
    pl.updated_at = now()
    db.commit()
    return placement_out(db, pl, spec)


@router.post("/placements/{placement_id}/undo", response_model=S.PlacementOut, tags=["placements"], responses=ERR)
@serialized("placement_id", "placement")
def undo_placement(placement_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    pl, _, spec = _placement(db, p, placement_id)
    hist = list(pl.history or [])
    if not hist:
        raise ApiError(409, "NOTHING_TO_UNDO", "没有可撤销的操作")
    prev = hist.pop()
    pl.history = hist
    pl.scale_x, pl.scale_y, pl.offset_x_mm, pl.offset_y_mm, pl.lock_ratio = prev["scaleX"], prev["scaleY"], prev["offsetXMm"], prev["offsetYMm"], prev["lockRatio"]
    pl.version += 1
    pl.updated_at = now()
    db.commit()
    return placement_out(db, pl, spec)


@router.post("/placements/{placement_id}/reset", response_model=S.PlacementOut, tags=["placements"], responses=ERR)
@serialized("placement_id", "placement")
def reset_placement(placement_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    pl, _, spec = _placement(db, p, placement_id)
    hist = list(pl.history or [])
    hist.append(_snapshot(pl))
    pl.history = hist[-30:]
    pl.scale_x, pl.scale_y, pl.offset_x_mm, pl.offset_y_mm, pl.lock_ratio = 1.0, 1.0, 0.0, 0.0, True
    pl.version += 1
    pl.updated_at = now()
    db.commit()
    return placement_out(db, pl, spec)


@router.get("/placements/{placement_id}/proof", response_model=S.FileOut, tags=["placements"], responses=ERR)
def proof_pdf(placement_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    """Render the single-item proof PDF (guides layer on) synchronously; the file expires after 6 hours."""
    pl, proj, srow = _placement(db, p, placement_id)
    v = db.get(DesignVersion, pl.design_version_id)
    d = db.get(Design, pl.design_id)
    if v.status != "ready":
        raise ApiError(409, "CONFLICT", "方案未就绪")
    try:
        spec = G.validate_spec({"product": srow.product, "label": srow.label, "width_mm": srow.width_mm, "height_mm": srow.height_mm, "bleed_mm": srow.bleed_mm, "safe_inset_mm": srow.safe_inset_mm, "dpi": srow.dpi})
    except G.SpecError as e:
        raise ApiError(422, "INVALID_SPEC", e.message)
    limiter.check(f"proof:{p.id}", 40, 60)
    placed = G.place(spec, v.master_w, v.master_h, G.transform_from_row(pl))
    raster = render_bleed_raster(load_master(db, v), spec, placed)
    ai = bool(v.ai_generated)
    label = f"{d.slot} {d.name}"
    pdf = build_pdf(raster=raster, spec=spec, placed=placed, title=f"校验稿 {label} {spec.label}", meta={"subject": "校验稿（非生产文件）"},
                    ai_label=("AI 生成" if ai else None), proof=True, key_regions=v.key_regions, slug_text=slug_for(spec, label, "| 校验稿"))
    f = save_bytes(db, pdf, name=f"{d.slot}_{d.name}_{G.PRODUCT_SHORT.get(spec.product, spec.product)}_校验稿.pdf", mime="application/pdf", kind="proof", owner_id=proj.owner_id, project_id=proj.id, ttl_hours=6)
    db.commit()
    return file_out(f)


# ------------------------------------------------------------------ sources

def _source(db: Session, p: Principal, source_id: str) -> tuple:
    s = db.get(Source, source_id)
    if not s:
        raise ApiError(404, "NOT_FOUND", "来源不存在或无权访问")
    proj = own_project(db, p, s.project_id)
    return s, proj


@router.get("/projects/{project_id}/sources", response_model=List[S.SourceOut], tags=["sources"], responses=ERR)
def list_sources(project_id: str, scope: str = Query("current", pattern="^(current|all)$"), p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    q = db.query(Source).filter(Source.project_id == proj.id)
    if scope == "current":
        vids = [it["version"].id for it in current_items(db, proj)]
        vids = list(dict.fromkeys(vids))
        linked = {l.source_id for l in db.query(SourceLink).filter(SourceLink.design_version_id.in_(vids)).all()} if vids else set()
        uploads = {s.id for s in q.filter(Source.kind.in_(["own_photo", "public_domain"])).all()}
        ids = linked | uploads
        q = q.filter(Source.id.in_(ids)) if ids else q.filter(text("0"))
    return [source_out(db, s) for s in q.order_by(Source.created_at).all()]


ALLOWED_UPLOAD = {b"\xff\xd8\xff": ("image/jpeg", ".jpg"), b"\x89PNG\r\n\x1a\n": ("image/png", ".png"), b"RIFF": ("image/webp", ".webp")}
MAX_UPLOAD = 15 * 1024 * 1024


@router.post("/projects/{project_id}/sources", response_model=S.SourceOut, status_code=201, tags=["sources"], responses={**ERR, 413: {"model": S.ErrorBody}, 415: {"model": S.ErrorBody}})
async def upload_source(
    project_id: str,
    file: UploadFile = FormFile(...),
    kind: str = Form(...),
    title: str = Form(..., max_length=120),
    authorOrTool: str = Form(..., max_length=120),
    license: str = Form(..., max_length=200),
    evidence: str = Form("", max_length=2000),
    usageScope: str = Form("本项目文创打样", max_length=120),
    purpose: str = Form("reference"),
    acquiredAt: Optional[str] = Form(None),
    p: Principal = Depends(require_writer),
    db: Session = Depends(get_db),
):
    proj = own_project(db, p, project_id)
    if kind not in ("own_photo", "public_domain"):
        raise ApiError(422, "SOURCE_NOT_ALLOWED", "只允许上传自有拍摄或可核实的公有领域素材（AI 内容由系统生成并自动登记）")
    if purpose not in ("reference", "artwork"):
        raise ApiError(422, "VALIDATION_ERROR", "用途只能是 reference（参考）或 artwork（用于图案）")
    if not title.strip() or not authorOrTool.strip() or not license.strip():
        raise ApiError(422, "VALIDATION_ERROR", "标题、作者、许可依据不能为空")
    if kind == "public_domain" and len(evidence.strip()) < 6:
        raise ApiError(422, "VALIDATION_ERROR", "公有领域素材必须写明依据（出处链接、作者卒年或 CC0 声明等）")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", "文件超过 15 MB")
    mime = ext = None
    for magic, (m, e) in ALLOWED_UPLOAD.items():
        if data.startswith(magic) and (magic != b"RIFF" or data[8:12] == b"WEBP"):
            mime, ext = m, e
    if not mime:
        raise ApiError(415, "UNSUPPORTED_MEDIA", "只接受 JPEG / PNG / WebP 图片（按文件内容判断，不看扩展名）")
    try:
        im = Image.open(io.BytesIO(data))
        im.verify()
        im = Image.open(io.BytesIO(data))
        w, h = im.size
    except Exception:
        raise ApiError(415, "UNSUPPORTED_MEDIA", "图片无法解析或已损坏")
    if min(w, h) < 64:
        raise ApiError(422, "VALIDATION_ERROR", "图片太小（短边 < 64 px）")
    acq = None
    if acquiredAt:
        try:
            acq = datetime.fromisoformat(acquiredAt.replace("Z", "+00:00"))
        except ValueError:
            raise ApiError(422, "VALIDATION_ERROR", "取得时间格式应为 ISO 8601")
    limiter.check(f"upload:{p.id}", 20, 60)
    f = save_bytes(db, data, name=f"{kind}_{title.strip()[:30]}{ext}", mime=mime, kind="upload", owner_id=proj.owner_id, project_id=proj.id)
    s = Source(
        id=new_id("src"), owner_id=proj.owner_id, project_id=proj.id, code=next_code(db, proj.id, kind), kind=kind, title=title.strip(),
        author_or_tool=authorOrTool.strip(), license=license.strip(), evidence=evidence.strip(), evidence_path=f"sources/{f.id}{ext}",
        file_id=f.id, sha256=f.sha256, acquired_at=acq or now(), usage_scope=usageScope.strip(), purpose=purpose,
    )
    db.add(s)
    db.commit()
    return source_out(db, s)


@router.patch("/sources/{source_id}", response_model=S.SourceOut, tags=["sources"], responses=ERR)
@serialized("source_id", "source")
def patch_source(source_id: str, body: S.SourcePatch, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    s, _ = _source(db, p, source_id)
    if body.version != s.version:
        raise ApiError(409, "CONFLICT", "来源记录已被修改，请刷新", {"currentVersion": s.version})
    mapping = {"title": "title", "authorOrTool": "author_or_tool", "license": "license", "evidence": "evidence", "evidencePath": "evidence_path",
               "usageScope": "usage_scope", "aiLabel": "ai_label", "aiLabelPosition": "ai_label_position", "acquiredAt": "acquired_at"}
    for k, col in mapping.items():
        v = getattr(body, k)
        if v is not None:
            setattr(s, col, v.strip() if isinstance(v, str) else v)
    s.version += 1
    db.commit()
    return source_out(db, s)


@router.delete("/sources/{source_id}", status_code=204, tags=["sources"], responses=ERR)
def delete_source(source_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    s, _ = _source(db, p, source_id)
    if s.kind in ("procedural", "ai_generated"):
        raise ApiError(409, "CONFLICT", "生成记录不能删除（可清空证据字段模拟缺失，系统会阻止出稿）")
    db.query(SourceLink).filter(SourceLink.source_id == s.id).delete()
    db.delete(s)
    db.commit()
    return Response(status_code=204)


@router.get("/projects/{project_id}/sources.csv", tags=["sources"], responses=ERR)
def sources_csv(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    from ..services.exporter import item_id
    from ..services.sources import TEMPLATE_HEADER, source_rows, to_csv

    proj = own_project(db, p, project_id)
    items = [{"item_id": item_id(proj, it["design"].slot, it["spec"].product), "design_label": f"{it['design'].slot} {it['design'].name}", "version_id": it["version"].id} for it in current_items(db, proj)]
    data = to_csv(TEMPLATE_HEADER, source_rows(db, proj, items))
    from urllib.parse import quote

    return Response(content=data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(proj.theme + '_素材来源表.csv')}"})


# ------------------------------------------------------------------ preflight

@router.post("/projects/{project_id}/preflight", response_model=S.PreflightOut, tags=["preflight"], responses=ERR)
def run_preflight(project_id: str, p: Principal = Depends(require_writer), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    out = []
    for it in current_items(db, proj):
        pf = run_for_placement(db, proj, it["placement"], it["spec"])
        out.append(_pf_item(it, pf.status, pf.checks, pf.spec_snapshot, pf.transform_snapshot, pf.id))
    db.commit()
    return _pf_out(proj, out)


@router.get("/projects/{project_id}/preflight", response_model=S.PreflightOut, tags=["preflight"], responses=ERR)
def get_preflight(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    out = [_pf_item(r["item"], r["status"], r["checks"], r["spec"], r["transform"], None) for r in preflight_all(db, proj)]
    return _pf_out(proj, out)


def _pf_item(it, status, checks, spec, transform, pid) -> dict:
    return {"placementId": it["placement"].id, "preflightId": pid, "designId": it["design"].id, "designVersionId": it["version"].id, "slot": it["design"].slot,
            "designName": it["design"].name, "product": it["spec"].product, "productLabel": it["spec"].label, "status": status, "checks": checks, "spec": spec, "transform": transform}


def _pf_out(proj: Project, items: list) -> dict:
    ready_n = sum(1 for i in items if i["status"] == "ready")
    status = "ready" if items and len(items) == 9 and ready_n == 9 else "blocked"
    return {"projectId": proj.id, "status": status, "readyCount": ready_n, "total": len(items), "items": items, "checkedAt": now()}


# ------------------------------------------------------------------ exports

@router.post("/projects/{project_id}/exports", response_model=S.ExportStartOut, status_code=202, tags=["exports"], responses=ERR)
@serialized("project_id", "export")
def create_export(
    project_id: str,
    body: S.ExportIn,
    p: Principal = Depends(require_writer),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    proj = own_project(db, p, project_id)
    prior = J.find_idempotent(db, proj.owner_id, idempotency_key)
    if prior:
        ex = db.get(Export, prior.payload["export_id"])
        return {"export": export_out(db, ex), "job": job_out(prior)}
    dup = J.find_active_duplicate(db, proj.owner_id, f"export:{proj.id}")
    if dup:
        raise ApiError(409, "DUPLICATE_SUBMISSION", "已有进行中的导出任务", {"jobId": dup.id})
    results = preflight_all(db, proj)
    if len(results) != 9:
        raise ApiError(409, "INCOMPLETE_SET", f"当前只有 {len(results)} 件套用配置，需要 3 套 × 3 品类 = 9 件（请先完成生成）", {"count": len(results)})
    blocked = blocking_summary(results)
    if body.mode == "production" and blocked:
        ex = Export(id=new_id("exp"), project_id=proj.id, owner_id=proj.owner_id, mode=body.mode, status="blocked", blocked=blocked, options={"include_proof": body.includeProof}, finished_at=now())
        db.add(ex)
        db.commit()
        raise ApiError(409, "EXPORT_BLOCKED", f"{len(blocked)} 件未通过预检，拒绝正式出稿", {"exportId": ex.id, "blocked": blocked})
    limiter.check(f"export:{p.id}", 8, 60)
    ex = Export(id=new_id("exp"), project_id=proj.id, owner_id=proj.owner_id, mode=body.mode, status="queued", options={"include_proof": body.includeProof})
    db.add(ex)
    db.flush()
    job = J.enqueue(db, owner_id=proj.owner_id, project_id=proj.id, kind="export", payload={"export_id": ex.id}, idempotency_key=(idempotency_key or None), dedupe_key=f"export:{proj.id}", max_attempts=2)
    ex.job_id = job.id
    db.commit()
    return {"export": export_out(db, ex), "job": job_out(job)}


@router.get("/projects/{project_id}/exports", response_model=List[S.ExportOut], tags=["exports"], responses=ERR)
def list_exports(project_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    proj = own_project(db, p, project_id)
    return [export_out(db, e) for e in db.query(Export).filter(Export.project_id == proj.id).order_by(Export.created_at.desc()).limit(30).all()]


@router.get("/exports/{export_id}", response_model=S.ExportOut, tags=["exports"], responses=ERR)
def get_export(export_id: str, p: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    e = db.get(Export, export_id)
    if not e:
        raise ApiError(404, "NOT_FOUND", "导出不存在或无权访问")
    own_project(db, p, e.project_id)
    return export_out(db, e)


# ------------------------------------------------------------------ files

@router.get("/files/{file_id}", tags=["files"], responses={**ERR, 200: {"content": {"application/octet-stream": {}}}})
def get_file(
    file_id: str,
    download: int = 0,
    exp: Optional[int] = None,
    sig: Optional[str] = None,
    p: Optional[Principal] = Depends(lenient_principal),
    db: Session = Depends(get_db),
):
    f = db.get(File, file_id)
    allowed = False
    if f is not None:
        if f.public or verify_sig(file_id, exp, sig):
            allowed = True
        elif p is not None and (p.is_admin or f.owner_id == p.id):
            allowed = True
    if f is None or not allowed:
        if f is not None and p is None and not sig:
            raise ApiError(401, "UNAUTHENTICATED", "需要会话令牌或有效的签名链接")
        raise ApiError(404, "NOT_FOUND", "文件不存在、链接已过期或无权访问")
    path = abs_path(f)
    if not path.exists():
        raise ApiError(410, "GONE", "文件已过期删除")
    from urllib.parse import quote

    disp = "attachment" if download else "inline"
    headers = {"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(f.name)}", "X-Content-SHA256": f.sha256, "ETag": f'"{f.sha256}"', "Cache-Control": "private, max-age=3600"}
    return FileResponse(path, media_type=f.mime, headers=headers)
