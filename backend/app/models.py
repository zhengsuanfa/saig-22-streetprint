"""Relational model. Entities: Owner, Project, Revision, Design, DesignVersion, Source, SourceLink,
ArchitectureReview, ProductSpec, SpecVersion, Placement, Preflight, Export, Job, File, JudgeRun, AiCall."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Base(DeclarativeBase):
    pass


class Owner(Base):
    """A workspace identity. role: designer | judge | admin. Demo owners are isolated judge sandboxes."""

    __tablename__ = "owners"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[Any] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AccessToken(Base):
    """Extra short-lived tokens for an owner (e.g. the judge runner acting inside the judge's own demo workspace)."""

    __tablename__ = "access_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(40), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[Optional[str]] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True, nullable=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(40), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    rel_path: Mapped[str] = mapped_column(String(400))
    public: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    theme: Mapped[str] = mapped_column(String(60))
    location: Mapped[str] = mapped_column(String(80), default="")
    motifs: Mapped[Any] = mapped_column(JSON, default=list)
    style_prefs: Mapped[Any] = mapped_column(JSON, default=list)
    requirements: Mapped[str] = mapped_column(Text, default="")
    preserve_architecture: Mapped[bool] = mapped_column(Boolean, default=True)
    architecture_constraints: Mapped[str] = mapped_column(Text, default="")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    active_revision_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Revision(Base):
    """One generation round (the 3 slots) for a project. Reopening creates a new revision; old ones stay readable."""

    __tablename__ = "revisions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    params: Mapped[Any] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "number"),)


class Design(Base):
    __tablename__ = "designs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    slot: Mapped[str] = mapped_column(String(2))
    style_key: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(40))
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    active_version_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("revision_id", "slot"),)


class DesignVersion(Base):
    __tablename__ = "design_versions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    design_id: Mapped[str] = mapped_column(ForeignKey("designs.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    provider: Mapped[str] = mapped_column(String(24))
    model_version: Mapped[str] = mapped_column(String(80), default="")
    seed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    request_id: Mapped[str] = mapped_column(String(120), default="")
    prompt_summary: Mapped[str] = mapped_column(Text, default="")
    input_sources: Mapped[Any] = mapped_column(JSON, default=list)
    generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    master_file_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    thumb_file_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    master_w: Mapped[int] = mapped_column(Integer, default=0)
    master_h: Mapped[int] = mapped_column(Integer, default=0)
    key_regions: Mapped[Any] = mapped_column(JSON, default=list)
    palette: Mapped[Any] = mapped_column(JSON, default=list)
    depicts_architecture: Mapped[bool] = mapped_column(Boolean, default=True)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # AI-only facts: raw upstream image file/size, composition recipe, advisory vision self-check (never replaces human review)
    ai_meta: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("design_id", "number"),)


class AiCall(Base):
    """One outbound SAIG request (chat / image / vision / models). Counts real paid calls; never stores keys or full prompts."""

    __tablename__ = "ai_calls"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    env: Mapped[str] = mapped_column(String(8), default="dev")
    kind: Mapped[str] = mapped_column(String(12))
    purpose: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    request_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    upstream_request_id: Mapped[str] = mapped_column(String(160), default="")
    owner_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_kind: Mapped[str] = mapped_column(String(24), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    prompt_chars: Mapped[int] = mapped_column(Integer, default=0)
    usage: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Source(Base):
    """One piece of material with its evidence. kind: procedural | ai_generated | own_photo | public_domain."""

    __tablename__ = "sources"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(120))
    author_or_tool: Mapped[str] = mapped_column(String(120), default="")
    license: Mapped[str] = mapped_column(String(200), default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    evidence_path: Mapped[str] = mapped_column(String(300), default="")
    file_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    acquired_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    usage_scope: Mapped[str] = mapped_column(String(120), default="")
    purpose: Mapped[str] = mapped_column(String(20), default="artwork")
    ai_label: Mapped[str] = mapped_column(String(60), default="")
    ai_label_position: Mapped[str] = mapped_column(String(120), default="")
    design_version_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class SourceLink(Base):
    __tablename__ = "source_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    design_version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="artwork")
    __table_args__ = (UniqueConstraint("source_id", "design_version_id"),)


class ArchitectureReview(Base):
    __tablename__ = "architecture_reviews"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    design_version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    reviewer: Mapped[str] = mapped_column(String(60), default="")
    basis: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProductSpec(Base):
    __tablename__ = "product_specs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    product: Mapped[str] = mapped_column(String(24))
    label: Mapped[str] = mapped_column(String(40))
    width_mm: Mapped[float] = mapped_column(Float)
    height_mm: Mapped[float] = mapped_column(Float)
    bleed_mm: Mapped[float] = mapped_column(Float)
    safe_inset_mm: Mapped[float] = mapped_column(Float)
    dpi: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(20), default="example")
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "product"),)


class SpecVersion(Base):
    __tablename__ = "spec_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    spec_id: Mapped[str] = mapped_column(ForeignKey("product_specs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[Any] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Placement(Base):
    """Geometric transform of one design version onto one product. scale=1 means 'cover the bleed box'."""

    __tablename__ = "placements"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    design_id: Mapped[str] = mapped_column(ForeignKey("designs.id", ondelete="CASCADE"), index=True)
    design_version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id", ondelete="CASCADE"), index=True)
    product: Mapped[str] = mapped_column(String(24))
    scale_x: Mapped[float] = mapped_column(Float, default=1.0)
    scale_y: Mapped[float] = mapped_column(Float, default=1.0)
    offset_x_mm: Mapped[float] = mapped_column(Float, default=0.0)
    offset_y_mm: Mapped[float] = mapped_column(Float, default=0.0)
    lock_ratio: Mapped[bool] = mapped_column(Boolean, default=True)
    view_mode: Mapped[str] = mapped_column(String(10), default="scene")
    history: Mapped[Any] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("design_version_id", "product"),)


class Preflight(Base):
    __tablename__ = "preflights"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    placement_id: Mapped[str] = mapped_column(ForeignKey("placements.id", ondelete="CASCADE"), index=True)
    design_version_id: Mapped[str] = mapped_column(String(40))
    product: Mapped[str] = mapped_column(String(24))
    spec_snapshot: Mapped[Any] = mapped_column(JSON)
    transform_snapshot: Mapped[Any] = mapped_column(JSON)
    checks: Mapped[Any] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Export(Base):
    __tablename__ = "exports"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    file_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    items: Mapped[Any] = mapped_column(JSON, default=list)
    options: Mapped[Any] = mapped_column(JSON, default=dict)
    manifest: Mapped[Any] = mapped_column(JSON, default=dict)
    blocked: Mapped[Any] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(40), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    payload: Mapped[Any] = mapped_column(JSON, default=dict)
    result: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    lease_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    worker_id: Mapped[str] = mapped_column(String(60), default="")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(200), nullable=True, index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    log: Mapped[Any] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key"),)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    env: Mapped[str] = mapped_column(String(10))
    pid: Mapped[int] = mapped_column(Integer)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class JudgeRun(Base):
    __tablename__ = "judge_runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(20))
    case_input: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="queued")
    job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    steps: Mapped[Any] = mapped_column(JSON, default=list)
    actual: Mapped[Any] = mapped_column(JSON, default=dict)
    expected: Mapped[str] = mapped_column(Text, default="")
    verdict: Mapped[str] = mapped_column(String(16), default="untested")
    basis: Mapped[str] = mapped_column(Text, default="")
    automation: Mapped[str] = mapped_column(String(16), default="auto")
    manual: Mapped[Any] = mapped_column(JSON, default=dict)
    artifacts: Mapped[Any] = mapped_column(JSON, default=list)
    environment: Mapped[Any] = mapped_column(JSON, default=dict)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
