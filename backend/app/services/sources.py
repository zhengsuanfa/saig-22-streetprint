"""Source evidence rules. Only own (photo / procedural code), verifiable public-domain, or labelled AI material is allowed."""
from __future__ import annotations

import csv
import io
from typing import Dict, List

from sqlalchemy.orm import Session

from ..models import ArchitectureReview, Design, DesignVersion, File, Project, Source, SourceLink

KINDS = {
    "procedural": "自有（程序生成，非 AI）",
    "ai_generated": "AI 生成",
    "own_photo": "自有拍摄",
    "public_domain": "公有领域",
}
ALLOWED_LICENSE_HINT = {
    "procedural": "自有",
    "ai_generated": "AI",
    "own_photo": "自有",
    "public_domain": "公有领域",
}

TEMPLATE_HEADER = ["作品ID", "主题", "方案", "来源类型", "作者或模型版本", "生成任务或公有领域依据", "证据链接或相对路径", "SHA256", "取得时间", "使用范围", "AI标识", "原貌审核人", "审核状态"]


def missing_fields(src: Source, file_row: File | None) -> List[str]:
    miss: List[str] = []
    if src.kind not in KINDS:
        return ["来源类型不在允许范围（仅自有/公有领域/AI 生成）"]
    if not (src.author_or_tool or "").strip():
        miss.append("作者或模型版本")
    if not (src.license or "").strip():
        miss.append("许可或生成凭证")
    if not (src.evidence or "").strip():
        miss.append("生成任务或公有领域依据")
    if not (src.evidence_path or "").strip():
        miss.append("证据链接或相对路径")
    if not src.sha256:
        miss.append("SHA256")
    if src.kind in ("procedural", "ai_generated", "own_photo", "public_domain"):
        if not file_row:
            miss.append("原始文件")
        elif file_row.sha256 != src.sha256:
            miss.append("哈希与文件不一致")
    if src.kind == "ai_generated":
        if not (src.ai_label or "").strip():
            miss.append("AI 标识文字")
        if not (src.ai_label_position or "").strip():
            miss.append("AI 标识位置")
    if not (src.usage_scope or "").strip():
        miss.append("使用范围")
    if src.acquired_at is None:
        miss.append("取得时间")
    return miss


def sources_for_version(db: Session, version_id: str) -> List[Source]:
    links = db.query(SourceLink).filter(SourceLink.design_version_id == version_id).all()
    ids = [l.source_id for l in links]
    if not ids:
        return []
    return db.query(Source).filter(Source.id.in_(ids)).order_by(Source.created_at).all()


def latest_review(db: Session, version_id: str) -> ArchitectureReview | None:
    return (
        db.query(ArchitectureReview)
        .filter(ArchitectureReview.design_version_id == version_id)
        .order_by(ArchitectureReview.created_at.desc())
        .first()
    )


REVIEW_LABEL = {"pending": "待复核", "approved": "已通过", "rejected": "未通过", "not_applicable": "不适用"}


def source_rows(db: Session, project: Project, items: List[Dict]) -> List[List[str]]:
    """One row per (production item × source). items: [{item_id, slot, design_label, version_id}]"""
    rows: List[List[str]] = []
    for it in items:
        review = latest_review(db, it["version_id"])
        for s in sources_for_version(db, it["version_id"]):
            rows.append(
                [
                    it["item_id"],
                    project.theme,
                    it["design_label"],
                    KINDS.get(s.kind, s.kind),
                    s.author_or_tool,
                    s.evidence,
                    s.evidence_path,
                    s.sha256,
                    s.acquired_at.isoformat() if s.acquired_at else "",
                    s.usage_scope,
                    (f"{s.ai_label}（{s.ai_label_position}）" if s.kind == "ai_generated" else "非 AI，无需标识"),
                    (review.reviewer if review else ""),
                    (REVIEW_LABEL.get(review.status, review.status) if review else "无需复核"),
                ]
            )
    return rows


def to_csv(header: List[str], rows: List[List[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def next_code(db: Session, project_id: str, kind: str) -> str:
    prefix = {"procedural": "GEN", "ai_generated": "AIG", "own_photo": "OWN", "public_domain": "PD"}[kind]
    n = db.query(Source).filter(Source.project_id == project_id, Source.kind == kind).count() + 1
    return f"{prefix}-{n:03d}"


def version_label(design: Design, version: DesignVersion) -> str:
    return f"{design.slot} {design.name} v{version.number}"
