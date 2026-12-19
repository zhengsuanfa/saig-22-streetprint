"""Generation orchestration: revisions, slot designs, versions, provider calls, sources, placements."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PIL import Image
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    ArchitectureReview, Design, DesignVersion, File, Job, Placement, ProductSpec, Project, Revision, Source,
    SourceLink, new_id, now,
)
from . import geometry as G
from . import jobs as J
from . import procedural, providers
from .render import thumbnail, to_jpeg_bytes, to_png_bytes
from .sources import next_code
from .storage import abs_path, save_bytes

AI_LABEL_TEXT = "AI 生成"
PROVIDER_LABEL = {"volc": "火山方舟"}  # others keep their id (saig / procedural / test-stub)


def _service_label(provider: str, gateway: bool = False) -> str:
    """Who drew the AI image, for source records: never say SAIG when the Ark fallback drew it."""
    if provider == "saig":
        return "SAIG 图像网关" if gateway else "SAIG"
    return PROVIDER_LABEL.get(provider, provider)


def ensure_specs(db: Session, project: Project) -> List[ProductSpec]:
    rows = db.query(ProductSpec).filter(ProductSpec.project_id == project.id).all()
    have = {r.product for r in rows}
    for d in G.DEFAULT_SPECS:
        if d["product"] not in have:
            r = ProductSpec(id=new_id("spec"), project_id=project.id, origin="example", version=1, **d)
            db.add(r)
            rows.append(r)
    db.flush()
    order = {p: i for i, p in enumerate(G.PRODUCTS)}
    return sorted(rows, key=lambda r: order.get(r.product, 99))


def params_of(project: Project) -> Dict:
    return {
        "theme": project.theme,
        "location": project.location,
        "motifs": list(project.motifs or []),
        "style_prefs": list(project.style_prefs or []),
        "requirements": project.requirements,
        "preserve_architecture": project.preserve_architecture,
        "architecture_constraints": project.architecture_constraints,
    }


def start_revision(db: Session, project: Project, provider: str, simulate: Optional[str], reference_source_ids: List[str],
                   prompts: Optional[Dict[str, str]] = None, provider_note: Optional[str] = None) -> Tuple[Revision, Job]:
    prev = db.get(Revision, project.active_revision_id) if project.active_revision_id else None
    number = (db.query(func.max(Revision.number)).filter(Revision.project_id == project.id).scalar() or 0) + 1
    params = params_of(project)
    if prompts:
        params["prompts"] = dict(prompts)  # user-edited AI prompt bodies, reused by single-slot regeneration
    if provider_note:
        params["providerNote"] = provider_note  # why this revision is not AI (provider left to the server and SAIG unusable)
    rev = Revision(id=new_id("rev"), project_id=project.id, number=number, params=params, provider=provider, status="queued")
    db.add(rev)
    db.flush()
    prev_designs = {d.slot: d for d in db.query(Design).filter(Design.revision_id == prev.id).all()} if prev else {}
    pending: List[str] = []
    carried: List[str] = []
    for slot, st in procedural.STYLES.items():
        d = Design(id=new_id("des"), revision_id=rev.id, project_id=project.id, slot=slot, style_key=st["key"], name=st["name"])
        db.add(d)
        db.flush()
        old = prev_designs.get(slot)
        if old and old.locked and old.active_version_id:
            ov = db.get(DesignVersion, old.active_version_id)
            nv = _carry_version(db, d, ov)
            d.locked = True
            d.active_version_id = nv.id
            carried.append(nv.id)
        else:
            v = DesignVersion(id=new_id("dv"), design_id=d.id, number=1, status="pending", provider=provider, input_sources=reference_source_ids)
            db.add(v)
            db.flush()
            pending.append(v.id)
    job = J.enqueue(
        db,
        owner_id=project.owner_id,
        project_id=project.id,
        kind="generate",
        payload={"revision_id": rev.id, "version_ids": pending, "provider": provider, "simulate": simulate, "carried": carried},
        dedupe_key=f"gen:{project.id}",
        max_attempts=3,
    )
    rev.job_id = job.id
    for vid in pending:
        db.get(DesignVersion, vid).job_id = job.id
    project.active_revision_id = rev.id
    db.flush()
    return rev, job


def _carry_version(db: Session, design: Design, ov: DesignVersion) -> DesignVersion:
    nv = DesignVersion(
        id=new_id("dv"), design_id=design.id, number=1, status=ov.status, provider=ov.provider, model_version=ov.model_version,
        seed=ov.seed, request_id=ov.request_id, prompt_summary=ov.prompt_summary + "｜沿用锁定方案 " + ov.id,
        input_sources=ov.input_sources, generated_at=ov.generated_at, master_file_id=ov.master_file_id, thumb_file_id=ov.thumb_file_id,
        master_w=ov.master_w, master_h=ov.master_h, key_regions=ov.key_regions, palette=ov.palette,
        depicts_architecture=ov.depicts_architecture, ai_generated=ov.ai_generated, is_sample=ov.is_sample, ai_meta=ov.ai_meta,
    )
    db.add(nv)
    db.flush()
    for link in db.query(SourceLink).filter(SourceLink.design_version_id == ov.id).all():
        db.add(SourceLink(source_id=link.source_id, design_version_id=nv.id, role=link.role))
    rv = db.query(ArchitectureReview).filter(ArchitectureReview.design_version_id == ov.id).order_by(ArchitectureReview.created_at.desc()).first()
    if rv:
        db.add(ArchitectureReview(id=new_id("rv"), design_version_id=nv.id, status=rv.status, reviewer=rv.reviewer, basis=rv.basis, notes=(rv.notes + "（沿用锁定方案的复核）").strip(), reviewed_at=rv.reviewed_at))
    _ensure_placements(db, design, nv, copy_from=ov)
    return nv


def regenerate_slot(db: Session, project: Project, design: Design, provider: str, simulate: Optional[str],
                    provider_note: Optional[str] = None) -> Tuple[DesignVersion, Job]:
    number = (db.query(func.max(DesignVersion.number)).filter(DesignVersion.design_id == design.id).scalar() or 0) + 1
    v = DesignVersion(id=new_id("dv"), design_id=design.id, number=number, status="pending", provider=provider)
    db.add(v)
    db.flush()
    job = J.enqueue(
        db,
        owner_id=project.owner_id,
        project_id=project.id,
        kind="generate",
        payload={"revision_id": design.revision_id, "version_ids": [v.id], "provider": provider, "simulate": simulate, "carried": [],
                 **({"providerNote": provider_note} if provider_note else {})},
        dedupe_key=f"gen-slot:{design.id}",
        max_attempts=3,
    )
    v.job_id = job.id
    db.flush()
    return v, job


def _ensure_placements(db: Session, design: Design, version: DesignVersion, copy_from: Optional[DesignVersion] = None) -> List[Placement]:
    out = []
    for product in G.PRODUCTS:
        p = db.query(Placement).filter(Placement.design_version_id == version.id, Placement.product == product).first()
        if p:
            out.append(p)
            continue
        src = None
        if copy_from:
            src = db.query(Placement).filter(Placement.design_version_id == copy_from.id, Placement.product == product).first()
        p = Placement(
            id=new_id("pl"), project_id=design.project_id, design_id=design.id, design_version_id=version.id, product=product,
            scale_x=src.scale_x if src else 1.0, scale_y=src.scale_y if src else 1.0,
            offset_x_mm=src.offset_x_mm if src else 0.0, offset_y_mm=src.offset_y_mm if src else 0.0,
            lock_ratio=src.lock_ratio if src else True, view_mode=src.view_mode if src else "scene", history=[],
        )
        db.add(p)
        out.append(p)
    db.flush()
    return out


def _seed_for(project: Project, rev: Revision, design: Design, version: DesignVersion) -> int:
    return procedural.derive_seed(project.theme, ",".join(project.motifs or []), project.requirements or "", rev.id, design.slot, str(version.number))


def execute_generate_job(db: Session, job: Job) -> Dict:
    """Worker handler. Idempotent per version: 'ready' versions are skipped on retry, so retries never duplicate."""
    payload = job.payload or {}
    rev = db.get(Revision, payload["revision_id"])
    project = db.get(Project, rev.project_id)
    provider = payload.get("provider", "procedural")
    simulate = payload.get("simulate")
    rev.status = "running"
    db.commit()
    done: List[str] = []
    vids = payload.get("version_ids", [])
    for i, vid in enumerate(vids):
        J.heartbeat(db, job, progress=i / max(1, len(vids)))
        v = db.get(DesignVersion, vid)
        if v.status == "ready":
            done.append(vid)
            continue
        design = db.get(Design, v.design_id)
        if simulate == "upstream_timeout_once" and job.attempts == 1:
            J.log(job, "simulated_fault", note="演练：模拟上游超时（第 1 次尝试），随后按退避重试", slot=design.slot)
            db.commit()
            raise J.RetryableError("UPSTREAM_TIMEOUT", "上游超时（演练模拟）", simulated=True)
        if simulate == "upstream_timeout_always":
            J.log(job, "simulated_fault", note="演练：模拟上游持续超时", slot=design.slot)
            db.commit()
            raise J.RetryableError("UPSTREAM_TIMEOUT", "上游超时（演练模拟，持续）", simulated=True)
        seed = _seed_for(project, rev, design, v)
        inp = procedural.GenInput(
            theme=project.theme, motifs=list(project.motifs or []), requirements=project.requirements or "",
            constraints=project.architecture_constraints or "", style_prefs=list(project.style_prefs or []), seed=seed,
        )
        custom = ((rev.params or {}).get("prompts") or {}).get(design.slot)
        prompt = providers.build_prompt(design.slot, project.theme, inp.motifs, inp.requirements, inp.constraints, project.preserve_architecture, body=custom,
                                        location=project.location or "", style_prefs=list(project.style_prefs or []))
        if custom and provider != "procedural":
            J.log(job, "prompt", slot=design.slot, source="custom")
        try:
            if provider == "procedural":
                res = providers.run_procedural(design.slot, inp, settings.master_px)
            elif provider in ("saig", "volc"):
                ctx = providers.saig.CallCtx(purpose=f"generate:{design.slot}", owner_id=project.owner_id, project_id=project.id,
                                             job_id=job.id, request_id=f"{v.id}-a{job.attempts}")
                res = providers.run_saig(design.slot, prompt, seed, ctx, primary=provider)
            elif provider == "test-stub":
                res = providers.run_test_stub(design.slot, inp, prompt, settings.master_px)
            else:
                raise J.FatalError("UNKNOWN_PROVIDER", f"未知生成服务：{provider}")
        except J.FatalError as e:
            v.status = "failed"
            v.error = {"code": e.code, "message": e.message}
            db.commit()
            raise
        _store_result(db, project, design, v, res, job)
        J.log(job, "version_ready", slot=design.slot, version=v.id, request_id=res.request_id)
        db.commit()
        done.append(vid)
    rev.status = "ready"
    job_result = {"revision_id": rev.id, "versions": done, "provider": provider}
    db.commit()
    return job_result


def _store_result(db: Session, project: Project, design: Design, v: DesignVersion, res: providers.ProviderResult, job: Job) -> None:
    img: Image.Image = res.image.convert("RGB")
    png = to_png_bytes(img)
    ext_name = f"{project.theme}_{design.slot}_{design.name}_v{v.number}"
    master = save_bytes(db, png, name=f"{ext_name}.png", mime="image/png", kind="master", owner_id=project.owner_id, project_id=project.id)
    thumb = save_bytes(db, to_jpeg_bytes(thumbnail(img, 720)), name=f"{ext_name}_thumb.jpg", mime="image/jpeg", kind="thumb", owner_id=project.owner_id, project_id=project.id)
    v.status = "ready"
    v.provider = res.provider
    v.model_version = res.model_version
    v.seed = res.seed
    v.request_id = res.request_id
    v.prompt_summary = res.prompt_summary
    v.generated_at = now()
    v.master_file_id = master.id
    v.thumb_file_id = thumb.id
    v.master_w, v.master_h = img.size
    v.key_regions = res.key_regions
    v.palette = res.palette
    v.ai_generated = res.ai_generated
    v.depicts_architecture = res.depicts_architecture
    v.error = None
    kind = "ai_generated" if res.ai_generated else "procedural"
    raw_src = None
    ai_meta = (res.meta or {}).get("ai_meta")
    raw_png = (res.meta or {}).get("raw_png")
    if ai_meta and raw_png:
        raw_file = save_bytes(db, raw_png, name=f"{ext_name}_AI原图.png", mime="image/png", kind="ai_raw", owner_id=project.owner_id, project_id=project.id)
        ai_meta = {**ai_meta, "raw": {**ai_meta["raw"], "fileId": raw_file.id, "sha256": raw_file.sha256}}
        raw_info = ai_meta["raw"]
        raw_src = Source(
            id=new_id("src"), owner_id=project.owner_id, project_id=project.id, code="", kind="ai_generated",
            title=f"{design.slot} {design.name} v{v.number} AI 原图（{raw_info['px'][0]}×{raw_info['px'][1]}，未放大）",
            author_or_tool=f"{res.model_version}（{_service_label(res.provider, gateway=True)}）",
            license="AI 生成内容，题面允许；印面与来源表均标注「AI 生成」；不作为史料",
            evidence=(f"任务 {job.id}｜{'SAIG' if res.provider == 'saig' else '本服务'}请求 {raw_info['saigRequestId']}｜上游请求 {raw_info['upstreamRequestId']}｜seed {res.seed if res.seed is not None else '未发送'}"
                      + (f"｜SAIG {ai_meta['fallback']['reason']}，自动改用火山方舟" if ai_meta.get("fallback") else "") + f"｜{res.prompt_summary[:120]}"),
            evidence_path=f"sources/{design.slot}_v{v.number}_ai_raw_{raw_file.sha256[:12]}.png", file_id=raw_file.id, sha256=raw_file.sha256,
            acquired_at=now(), usage_scope="本项目文创打样（明信片/帆布袋/冰箱贴）", purpose="artwork",
            ai_label=AI_LABEL_TEXT, ai_label_position="印面右下角安全区内，距裁切线 5 mm（按产品规格计算）",
            design_version_id=v.id, is_sample=v.is_sample,
        )
    v.ai_meta = ai_meta
    rel_path = f"sources/{design.slot}_v{v.number}_{master.sha256[:12]}.png"
    src = Source(
        id=new_id("src"), owner_id=project.owner_id, project_id=project.id, code=next_code(db, project.id, kind), kind=kind,
        title=f"{design.slot} {design.name} v{v.number} 母图",
        author_or_tool=(f"{res.model_version}（{PROVIDER_LABEL.get(res.provider, res.provider)}）"),
        license=("AI 生成内容，题面允许；已加 AI 标识" if res.ai_generated else "自有：本项目代码绘制，非 AI，非第三方素材"),
        evidence=f"任务 {job.id}｜请求 {res.request_id}｜seed {res.seed if res.seed is not None else '未发送'}｜{res.prompt_summary[:120]}",
        evidence_path=rel_path, file_id=master.id, sha256=master.sha256, acquired_at=v.generated_at,
        usage_scope="本项目文创打样（明信片/帆布袋/冰箱贴）", purpose="artwork",
        ai_label=AI_LABEL_TEXT if res.ai_generated else "", ai_label_position=("印面右下角安全区内，距裁切线 5 mm（按产品规格计算）" if res.ai_generated else ""),
        design_version_id=v.id, is_sample=v.is_sample,
    )
    db.add(src)
    db.flush()
    db.add(SourceLink(source_id=src.id, design_version_id=v.id, role="artwork"))
    if raw_src is not None:
        raw_src.code = next_code(db, project.id, "ai_generated")  # after the master's code, so codes never collide
        recipe = ai_meta.get("compose", {})
        src.author_or_tool = f"{res.model_version}（{_service_label(res.provider)}）+ {recipe.get('composer', '')}（本项目代码合成）"
        src.evidence = f"由 {raw_src.code} 合成：{recipe.get('layout', '')}，AI 像素 1:1 或缩小、未放大｜" + src.evidence
        src.title = f"{design.slot} {design.name} v{v.number} 印刷母图（AI 原图 + 代码合成）"
        db.add(raw_src)
        db.flush()
        db.add(SourceLink(source_id=raw_src.id, design_version_id=v.id, role="ai_raw"))
    for sid in v.input_sources or []:
        ref = db.get(Source, sid)
        if ref and ref.project_id == project.id:
            db.add(SourceLink(source_id=ref.id, design_version_id=v.id, role="reference"))
    if project.preserve_architecture and v.depicts_architecture:
        db.add(ArchitectureReview(id=new_id("rv"), design_version_id=v.id, status="pending"))
    prev_active = db.get(DesignVersion, design.active_version_id) if design.active_version_id else None
    _ensure_placements(db, design, v, copy_from=prev_active)
    design.active_version_id = v.id
    db.flush()


def current_items(db: Session, project: Project) -> List[Dict]:
    """The nine (3 designs × 3 products) placements of the active revision, using each slot's active version."""
    if not project.active_revision_id:
        return []
    designs = db.query(Design).filter(Design.revision_id == project.active_revision_id).order_by(Design.slot).all()
    specs = {s.product: s for s in ensure_specs(db, project)}
    items = []
    for d in designs:
        if not d.active_version_id:
            continue
        v = db.get(DesignVersion, d.active_version_id)
        for product in G.PRODUCTS:
            p = db.query(Placement).filter(Placement.design_version_id == v.id, Placement.product == product).first()
            if p is None:
                continue
            items.append({"design": d, "version": v, "placement": p, "spec": specs[product]})
    return items


def load_master(db: Session, v: DesignVersion) -> Image.Image:
    f = db.get(File, v.master_file_id)
    return Image.open(abs_path(f)).convert("RGB")
