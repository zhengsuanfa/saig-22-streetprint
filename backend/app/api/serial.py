"""ORM -> API dict conversion (camelCase)."""
from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from ..models import (
    ArchitectureReview, Design, DesignVersion, Export, File, Job, Placement, ProductSpec, Project, Revision, Source,
    SourceLink,
)
from ..services import geometry as G
from ..services.sources import KINDS, REVIEW_LABEL, latest_review, missing_fields
from .deps import sign_file


def file_out(f: Optional[File]) -> Optional[Dict]:
    if f is None:
        return None
    url = sign_file(f.id)
    return {"id": f.id, "name": f.name, "mime": f.mime, "size": f.size, "sha256": f.sha256, "url": url, "downloadUrl": url + "&download=1"}


def file_by_id(db: Session, fid: Optional[str]) -> Optional[Dict]:
    return file_out(db.get(File, fid)) if fid else None


def spec_out(s: ProductSpec) -> Dict:
    spec = G.Spec(s.product, s.label, s.width_mm, s.height_mm, s.bleed_mm, s.safe_inset_mm, s.dpi)
    return {
        "id": s.id, "product": s.product, "label": s.label, "widthMm": s.width_mm, "heightMm": s.height_mm, "bleedMm": s.bleed_mm,
        "safeInsetMm": s.safe_inset_mm, "dpi": s.dpi, "origin": s.origin, "version": s.version,
        "bleedSizeMm": [round(spec.bleed_w_mm, 3), round(spec.bleed_h_mm, 3)], "rasterPx": list(spec.raster_px),
        "safeSizeMm": [round(s.width_mm - 2 * s.safe_inset_mm, 3), round(s.height_mm - 2 * s.safe_inset_mm, 3)], "updatedAt": s.updated_at,
    }


def project_out(db: Session, p: Project, specs: Optional[List[ProductSpec]] = None) -> Dict:
    return {
        "id": p.id, "theme": p.theme, "location": p.location, "motifs": list(p.motifs or []), "stylePrefs": list(p.style_prefs or []),
        "requirements": p.requirements, "preserveArchitecture": p.preserve_architecture, "architectureConstraints": p.architecture_constraints,
        "isSample": p.is_sample, "activeRevisionId": p.active_revision_id, "version": p.version, "createdAt": p.created_at, "updatedAt": p.updated_at,
        "specs": [spec_out(s) for s in (specs or [])],
    }


def review_out(r: Optional[ArchitectureReview]) -> Optional[Dict]:
    if r is None:
        return None
    return {"id": r.id, "status": r.status, "statusLabel": REVIEW_LABEL.get(r.status, r.status), "reviewer": r.reviewer, "basis": r.basis, "notes": r.notes, "reviewedAt": r.reviewed_at}


def version_out(db: Session, v: DesignVersion) -> Dict:
    codes = [s.code for s in db.query(Source).join(SourceLink, SourceLink.source_id == Source.id).filter(SourceLink.design_version_id == v.id).all()]
    return {
        "id": v.id, "designId": v.design_id, "number": v.number, "status": v.status, "provider": v.provider, "modelVersion": v.model_version,
        "seed": v.seed, "requestId": v.request_id, "promptSummary": v.prompt_summary, "generatedAt": v.generated_at,
        "master": file_by_id(db, v.master_file_id), "thumb": file_by_id(db, v.thumb_file_id), "masterW": v.master_w, "masterH": v.master_h,
        "keyRegions": list(v.key_regions or []), "palette": list(v.palette or []), "aiGenerated": v.ai_generated, "isSample": v.is_sample,
        "depictsArchitecture": v.depicts_architecture, "error": v.error, "jobId": v.job_id, "review": review_out(latest_review(db, v.id)),
        "sourceCodes": codes, "createdAt": v.created_at, "aiMeta": ai_meta_out(v.ai_meta),
    }


def ai_meta_out(meta: Optional[Dict]) -> Optional[Dict]:
    if not meta:
        return None
    raw, comp, vc = meta.get("raw") or {}, meta.get("compose") or {}, meta.get("visionCheck") or {}
    return {
        "rawPx": raw.get("px"), "rawSha256": raw.get("sha256"), "rawFileId": raw.get("fileId"), "model": raw.get("model"),
        "saigRequestId": raw.get("saigRequestId"), "upstreamRequestId": raw.get("upstreamRequestId"), "latencyMs": raw.get("latencyMs"),
        "layout": comp.get("layout"), "composer": comp.get("composer"), "upscaled": comp.get("upscaled"), "masterPx": comp.get("masterPx"),
        "visionCheck": {k: vc.get(k) for k in ("status", "flags", "note", "model", "code", "message")} if vc else None,
        "service": raw.get("service") or "saig",
        "fallback": {k: (meta.get("fallback") or {}).get(k) for k in ("from", "reason", "httpStatus", "saigMessage")} if meta.get("fallback") else None,
    }


def design_out(db: Session, d: Design) -> Dict:
    av = db.get(DesignVersion, d.active_version_id) if d.active_version_id else None
    if av is None:
        av = db.query(DesignVersion).filter(DesignVersion.design_id == d.id).order_by(DesignVersion.number.desc()).first()
    return {
        "id": d.id, "revisionId": d.revision_id, "slot": d.slot, "styleKey": d.style_key, "name": d.name, "locked": d.locked,
        "activeVersionId": d.active_version_id, "activeVersion": version_out(db, av) if av else None,
        "versionCount": db.query(DesignVersion).filter(DesignVersion.design_id == d.id).count(),
    }


def job_out(j: Optional[Job]) -> Optional[Dict]:
    if j is None:
        return None
    return {
        "id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "attempts": j.attempts, "maxAttempts": j.max_attempts,
        "error": j.error, "result": j.result, "log": list(j.log or []), "projectId": j.project_id, "createdAt": j.created_at,
        "startedAt": j.started_at, "finishedAt": j.finished_at, "nextRunAt": j.next_run_at if j.status == "queued" else None,
        "cancelRequested": j.cancel_requested,
    }


def revision_out(db: Session, r: Revision, project: Project) -> Dict:
    designs = db.query(Design).filter(Design.revision_id == r.id).order_by(Design.slot).all()
    return {
        "id": r.id, "projectId": r.project_id, "number": r.number, "params": r.params, "provider": r.provider, "status": r.status,
        "isSample": r.is_sample, "jobId": r.job_id, "createdAt": r.created_at, "isActive": project.active_revision_id == r.id,
        "designs": [design_out(db, d) for d in designs],
    }


def placement_out(db: Session, p: Placement, spec_row: ProductSpec) -> Dict:
    v = db.get(DesignVersion, p.design_version_id)
    d = db.get(Design, p.design_id)
    geo = None
    try:
        spec = G.validate_spec({"product": spec_row.product, "label": spec_row.label, "width_mm": spec_row.width_mm, "height_mm": spec_row.height_mm,
                                "bleed_mm": spec_row.bleed_mm, "safe_inset_mm": spec_row.safe_inset_mm, "dpi": spec_row.dpi})
        if v and v.master_w:
            geo = G.place(spec, v.master_w, v.master_h, G.transform_from_row(p)).as_dict()
    except G.SpecError:
        geo = None
    return {
        "id": p.id, "projectId": p.project_id, "designId": p.design_id, "designVersionId": p.design_version_id, "slot": d.slot, "designName": d.name,
        "product": p.product, "scaleX": p.scale_x, "scaleY": p.scale_y, "offsetXMm": p.offset_x_mm, "offsetYMm": p.offset_y_mm,
        "lockRatio": p.lock_ratio, "viewMode": p.view_mode, "version": p.version, "canUndo": bool(p.history), "geometry": geo,
        "spec": spec_out(spec_row), "masterW": v.master_w if v else 0, "masterH": v.master_h if v else 0,
        "master": file_by_id(db, v.master_file_id) if v else None, "thumb": file_by_id(db, v.thumb_file_id) if v else None,
        "keyRegions": list(v.key_regions or []) if v else [], "updatedAt": p.updated_at,
    }


def source_out(db: Session, s: Source) -> Dict:
    f = db.get(File, s.file_id) if s.file_id else None
    miss = missing_fields(s, f)
    links = [l.design_version_id for l in db.query(SourceLink).filter(SourceLink.source_id == s.id).all()]
    return {
        "id": s.id, "code": s.code, "kind": s.kind, "kindLabel": KINDS.get(s.kind, s.kind), "title": s.title, "authorOrTool": s.author_or_tool,
        "license": s.license, "evidence": s.evidence, "evidencePath": s.evidence_path, "sha256": s.sha256, "acquiredAt": s.acquired_at,
        "usageScope": s.usage_scope, "purpose": s.purpose, "aiLabel": s.ai_label, "aiLabelPosition": s.ai_label_position,
        "designVersionId": s.design_version_id, "linkedVersionIds": links, "file": file_out(f), "missing": miss, "complete": not miss,
        "isSample": s.is_sample, "version": s.version, "createdAt": s.created_at,
    }


def export_out(db: Session, e: Export) -> Dict:
    return {
        "id": e.id, "projectId": e.project_id, "mode": e.mode, "status": e.status, "jobId": e.job_id, "file": file_by_id(db, e.file_id),
        "items": [dict(i, fileUrl=(sign_file(i["fileId"]) if i.get("fileId") else None)) for i in (e.items or [])],
        "manifest": e.manifest or {}, "blocked": list(e.blocked or []), "createdAt": e.created_at, "finishedAt": e.finished_at,
    }
