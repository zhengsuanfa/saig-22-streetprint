"""Sample library + isolated judge demo sessions.

Samples are produced once by `scripts/sp init` with the local procedural generator and are permanently flagged
is_sample (label "样本 · 预生成于 …"). A demo session gets its own copies (own owner id, own files) so resetting a
demo can never touch any other data.
"""
from __future__ import annotations

import json
import shutil
from typing import Dict, Optional, Tuple

from sqlalchemy.orm import Session

from ..config import FIXTURES_DIR
from ..models import (
    ArchitectureReview, Design, DesignVersion, Export, File, Job, JudgeRun, Owner, Placement, ProductSpec, Project, Revision,
    Source, SourceLink, new_id, now,
)
from . import procedural
from .generation import _ensure_placements, _store_result, ensure_specs, params_of
from .providers import run_procedural
from .storage import abs_path, save_bytes

SAMPLE_OWNER_LABEL = "样本库（系统预生成）"


def fixture_briefs():
    return json.loads((FIXTURES_DIR / "briefs.json").read_text(encoding="utf-8"))


def sample_owner(db: Session) -> Owner:
    o = db.query(Owner).filter(Owner.role == "system").first()
    if o is None:
        o = Owner(id=new_id("own"), role="system", token_hash=new_id("nologin"), label=SAMPLE_OWNER_LABEL)
        db.add(o)
        db.flush()
    return o


def ensure_samples(db: Session, master_px: int) -> Dict[str, str]:
    """Create sample projects (one per non-empty fixture brief) if missing. Returns theme -> project id."""
    owner = sample_owner(db)
    out = {}
    for b in fixture_briefs():
        theme = (b.get("theme") or "").strip()
        if not theme:
            continue
        proj = db.query(Project).filter(Project.owner_id == owner.id, Project.theme == theme).first()
        if proj and proj.active_revision_id:
            out[theme] = proj.id
            continue
        proj = proj or Project(id=new_id("prj"), owner_id=owner.id, theme=theme, location="武汉 · 江岸区", motifs=b.get("motifs", []),
                               requirements="", preserve_architecture=bool(b.get("preserveArchitecture", True)), is_sample=True)
        db.add(proj)
        db.flush()
        ensure_specs(db, proj)
        rev = Revision(id=new_id("rev"), project_id=proj.id, number=1, params=params_of(proj), provider="procedural", status="ready", is_sample=True)
        db.add(rev)
        db.flush()
        fake_job = Job(id=new_id("job"), owner_id=owner.id, project_id=proj.id, kind="generate", status="succeeded", payload={"sample": True}, log=[], attempts=1, finished_at=now())
        db.add(fake_job)
        db.flush()
        for slot, st in procedural.STYLES.items():
            d = Design(id=new_id("des"), revision_id=rev.id, project_id=proj.id, slot=slot, style_key=st["key"], name=st["name"])
            db.add(d)
            db.flush()
            v = DesignVersion(id=new_id("dv"), design_id=d.id, number=1, status="pending", provider="procedural", is_sample=True, job_id=fake_job.id)
            db.add(v)
            db.flush()
            seed = procedural.derive_seed("sample", theme, slot)
            inp = procedural.GenInput(theme=theme, motifs=list(proj.motifs or []), seed=seed)
            res = run_procedural(slot, inp, master_px)
            res.prompt_summary = "【样本 · 预生成，非本次生成】" + res.prompt_summary
            _store_result(db, proj, d, v, res, fake_job)
            for fid in (v.master_file_id, v.thumb_file_id):
                db.get(File, fid).public = True
        proj.active_revision_id = rev.id
        db.flush()
        out[theme] = proj.id
    db.commit()
    return out


def _copy_file(db: Session, f: Optional[File], owner_id: str, project_id: str) -> Optional[File]:
    if f is None:
        return None
    return save_bytes(db, abs_path(f).read_bytes(), name=f.name, mime=f.mime, kind=f.kind, owner_id=owner_id, project_id=project_id)


def clone_sample_project(db: Session, sample: Project, owner: Owner) -> Project:
    proj = Project(id=new_id("prj"), owner_id=owner.id, theme=sample.theme, location=sample.location, motifs=list(sample.motifs or []),
                   style_prefs=list(sample.style_prefs or []), requirements=sample.requirements, preserve_architecture=sample.preserve_architecture,
                   architecture_constraints=sample.architecture_constraints, is_sample=True)
    db.add(proj)
    db.flush()
    ensure_specs(db, proj)
    srev = db.get(Revision, sample.active_revision_id)
    rev = Revision(id=new_id("rev"), project_id=proj.id, number=1, params=srev.params, provider=srev.provider, status="ready", is_sample=True)
    db.add(rev)
    db.flush()
    src_map: Dict[str, str] = {}
    for sd in db.query(Design).filter(Design.revision_id == srev.id).order_by(Design.slot).all():
        d = Design(id=new_id("des"), revision_id=rev.id, project_id=proj.id, slot=sd.slot, style_key=sd.style_key, name=sd.name)
        db.add(d)
        db.flush()
        sv = db.get(DesignVersion, sd.active_version_id)
        mf = _copy_file(db, db.get(File, sv.master_file_id), owner.id, proj.id)
        tf = _copy_file(db, db.get(File, sv.thumb_file_id), owner.id, proj.id)
        v = DesignVersion(id=new_id("dv"), design_id=d.id, number=1, status="ready", provider=sv.provider, model_version=sv.model_version, seed=sv.seed,
                          request_id=sv.request_id, prompt_summary=sv.prompt_summary, input_sources=[], generated_at=sv.generated_at,
                          master_file_id=mf.id, thumb_file_id=tf.id, master_w=sv.master_w, master_h=sv.master_h, key_regions=sv.key_regions,
                          palette=sv.palette, depicts_architecture=sv.depicts_architecture, ai_generated=sv.ai_generated, is_sample=True)
        db.add(v)
        db.flush()
        for link in db.query(SourceLink).filter(SourceLink.design_version_id == sv.id).all():
            s = db.get(Source, link.source_id)
            if s.id not in src_map:
                ns = Source(id=new_id("src"), owner_id=owner.id, project_id=proj.id, code=s.code, kind=s.kind, title=s.title, author_or_tool=s.author_or_tool,
                            license=s.license, evidence=s.evidence, evidence_path=s.evidence_path, file_id=mf.id, sha256=mf.sha256, acquired_at=s.acquired_at,
                            usage_scope=s.usage_scope, purpose=s.purpose, ai_label=s.ai_label, ai_label_position=s.ai_label_position, design_version_id=v.id, is_sample=True)
                db.add(ns)
                db.flush()
                src_map[s.id] = ns.id
            db.add(SourceLink(source_id=src_map[s.id], design_version_id=v.id, role=link.role))
        if proj.preserve_architecture and v.depicts_architecture:
            db.add(ArchitectureReview(id=new_id("rv"), design_version_id=v.id, status="pending"))
        d.active_version_id = v.id
        _ensure_placements(db, d, v)
    proj.active_revision_id = rev.id
    db.flush()
    return proj


def wipe_owner_data(db: Session, owner: Owner) -> int:
    """Delete everything that belongs to one (demo) owner, including files on disk. Never touches other owners."""
    files = db.query(File).filter(File.owner_id == owner.id).all()
    n = 0
    for f in files:
        p = abs_path(f)
        if p.exists():
            p.unlink()
        n += 1
    projects = db.query(Project).filter(Project.owner_id == owner.id).all()
    for proj in projects:
        db.delete(proj)
    db.query(Job).filter(Job.owner_id == owner.id).delete()
    db.query(JudgeRun).filter(JudgeRun.owner_id == owner.id).delete()
    db.query(File).filter(File.owner_id == owner.id).delete()
    db.flush()
    return n


def load_demo_project(db: Session, owner: Owner, theme: Optional[str] = None) -> Project:
    so = sample_owner(db)
    q = db.query(Project).filter(Project.owner_id == so.id)
    sample = (q.filter(Project.theme == theme).first() if theme else None) or q.order_by(Project.created_at).first()
    if sample is None or not sample.active_revision_id:
        raise RuntimeError("样本库为空：请先运行 scripts/sp init")
    return clone_sample_project(db, sample, owner)
