"""Preflight: decides whether one placement (design version × product) may enter the production-ready state."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..models import Design, DesignVersion, File, Placement, Preflight, Project, ProductSpec, new_id
from . import geometry as G
from .sources import REVIEW_LABEL, latest_review, missing_fields, sources_for_version
from .storage import abs_path

COLOR_NOTE = "输出为 RGB（sRGB）。CMYK / ICC 输出意图 / PDF/X 未启用：需厂家 ICC 配置后才能真实转换，界面已禁用，不改名冒充。"


def _check(cid: str, label: str, status: str, detail: str, blocking: bool = True, value=None) -> Dict:
    return {"id": cid, "label": label, "status": status, "blocking": blocking and status == "fail", "detail": detail, "value": value}


def evaluate(
    db: Session,
    project: Project,
    placement: Placement,
    spec_row: ProductSpec,
    version: Optional[DesignVersion] = None,
    design: Optional[Design] = None,
) -> Tuple[str, List[Dict], Dict, Dict]:
    version = version or db.get(DesignVersion, placement.design_version_id)
    design = design or db.get(Design, placement.design_id)
    checks: List[Dict] = []
    spec_d = {
        "product": spec_row.product, "label": spec_row.label, "width_mm": spec_row.width_mm, "height_mm": spec_row.height_mm,
        "bleed_mm": spec_row.bleed_mm, "safe_inset_mm": spec_row.safe_inset_mm, "dpi": spec_row.dpi, "version": spec_row.version,
    }
    try:
        spec = G.validate_spec(spec_d)
    except G.SpecError as e:
        checks.append(_check("spec", "规格有效", "fail", e.message))
        return "blocked", checks, spec_d, {}
    checks.append(_check("spec", "规格有效", "pass", f"成品 {spec.width_mm:g}×{spec.height_mm:g} mm，含出血 {spec.bleed_w_mm:g}×{spec.bleed_h_mm:g} mm，{spec.dpi} dpi，像素下限 {spec.raster_px[0]}×{spec.raster_px[1]}"))
    if spec.bleed_mm <= 0:
        checks.append(_check("bleed", "带出血", "fail", "出血为 0，裁切偏差会露白"))
    else:
        checks.append(_check("bleed", "带出血", "pass", f"每边 {spec.bleed_mm:g} mm"))

    ok_master = bool(version and version.status == "ready" and version.master_file_id)
    master_ok_detail = "方案未就绪"
    if ok_master:
        f = db.get(File, version.master_file_id)
        if f and abs_path(f).exists():
            master_ok_detail = f"母图 {version.master_w}×{version.master_h}px，SHA256 {f.sha256[:12]}…"
        else:
            ok_master = False
            master_ok_detail = "母图文件缺失"
    checks.append(_check("design", "图案母图", "pass" if ok_master else "fail", master_ok_detail))
    transform = {"scale_x": placement.scale_x, "scale_y": placement.scale_y, "offset_x_mm": placement.offset_x_mm, "offset_y_mm": placement.offset_y_mm, "lock_ratio": placement.lock_ratio}
    if not ok_master:
        return "blocked", checks, spec_d, transform

    placed = G.place(spec, version.master_w, version.master_h, G.transform_from_row(placement))
    transform["placed_mm"] = placed.as_dict()
    if placed.effective_ppi + 1e-6 >= spec.dpi:
        checks.append(_check("resolution", "分辨率", "pass", f"有效 {placed.effective_ppi:.0f} ppi ≥ {spec.dpi}", value=round(placed.effective_ppi, 1)))
    else:
        checks.append(_check("resolution", "分辨率", "fail", f"有效 {placed.effective_ppi:.0f} ppi < {spec.dpi}，放大过度会糊", value=round(placed.effective_ppi, 1)))
    if placed.covers_bleed:
        checks.append(_check("bleed_fill", "出血区有图", "pass", "图案铺满含出血区域（延展内容，非镜像/留白）"))
    else:
        checks.append(_check("bleed_fill", "出血区有图", "fail", f"有 {placed.uncovered_mm2:.1f} mm² 空白，{'裁切区内也有空白' if not placed.covers_trim else '空白在出血区'}"))
    safe = spec.safe_rect
    outside = [r["name"] for r in (version.key_regions or []) if not G.rect_inside(G.region_to_mm(placed, tuple(r["box"])), safe)]
    if outside:
        checks.append(_check("safe_zone", "关键内容在安全区内", "fail", "越过安全线：" + "、".join(outside)))
    else:
        names = "、".join(r["name"] for r in (version.key_regions or [])) or "无指定关键内容（四方连续）"
        checks.append(_check("safe_zone", "关键内容在安全区内", "pass", names))
    stretched = abs(placement.scale_x - placement.scale_y) > 1e-6
    if stretched and project.preserve_architecture and version.depicts_architecture:
        checks.append(_check("ratio", "等比缩放", "fail", "非等比缩放会改变建筑比例（原貌约束开启）"))
    elif stretched:
        checks.append(_check("ratio", "等比缩放", "warn", "非等比缩放", blocking=False))
    else:
        checks.append(_check("ratio", "等比缩放", "pass", "锁定比例"))

    srcs = sources_for_version(db, version.id)
    if not srcs:
        checks.append(_check("sources", "来源证据完整", "fail", "没有任何来源记录"))
    else:
        problems = []
        for s in srcs:
            miss = missing_fields(s, db.get(File, s.file_id) if s.file_id else None)
            if miss:
                problems.append(f"{s.code}（{s.title}）缺：" + "、".join(miss))
        if problems:
            checks.append(_check("sources", "来源证据完整", "fail", "；".join(problems), value=len(problems)))
        else:
            checks.append(_check("sources", "来源证据完整", "pass", f"{len(srcs)} 条来源均有哈希、作者/工具、许可或凭证、路径"))
    ai_srcs = [s for s in srcs if s.kind == "ai_generated"]
    if ai_srcs:
        bad = [s.code for s in ai_srcs if not (s.ai_label and s.ai_label_position)]
        if bad:
            checks.append(_check("ai_label", "AI 标识", "fail", "AI 内容缺标识：" + "、".join(bad)))
        else:
            checks.append(_check("ai_label", "AI 标识", "pass", f"印面标注「{ai_srcs[0].ai_label}」：{G.describe_label_position(spec)}"))
    else:
        checks.append(_check("ai_label", "AI 标识", "na", "本方案不含 AI 生成内容（程序生成/自有），无需 AI 标识", blocking=False))

    vc = (version.ai_meta or {}).get("visionCheck") if version.ai_generated else None
    if vc and vc.get("status") == "flagged":
        names = {"has_text": "画面疑似有文字", "text_garbled": "文字疑似乱码", "subject_cropped": "主体疑似被边缘截断"}
        checks.append(_check("ai_selfcheck", "AI 视觉自检（辅助）", "warn", "；".join(names.get(f, f) for f in vc.get("flags", [])) + f"｜{vc.get('note', '')}｜仅辅助提示，请人工确认", blocking=False))
    elif vc and vc.get("status") == "clear":
        checks.append(_check("ai_selfcheck", "AI 视觉自检（辅助）", "pass", f"未发现文字/乱码/截断｜{vc.get('note', '')}｜仅辅助提示，不替代人工复核", blocking=False))
    elif vc and vc.get("status") == "error":
        checks.append(_check("ai_selfcheck", "AI 视觉自检（辅助）", "warn", f"自检未完成：{vc.get('message', '')}（不影响出稿判断，请人工检查）", blocking=False))
    if project.preserve_architecture and version.depicts_architecture:
        rv = latest_review(db, version.id)
        if rv and rv.status in ("approved", "not_applicable"):
            checks.append(_check("architecture", "建筑原貌复核", "pass", f"{REVIEW_LABEL[rv.status]}｜复核人 {rv.reviewer}｜依据：{rv.basis[:60]}"))
        elif rv and rv.status == "rejected":
            checks.append(_check("architecture", "建筑原貌复核", "fail", f"复核未通过：{rv.notes[:80]}"))
        else:
            checks.append(_check("architecture", "建筑原貌复核", "fail", "原貌待人工复核（生成图不是史料，需对照可靠依据）"))
    else:
        checks.append(_check("architecture", "建筑原貌复核", "na", "未开启原貌约束或未描绘建筑", blocking=False))
    checks.append(_check("color", "色彩模式", "warn", COLOR_NOTE, blocking=False))
    status = "blocked" if any(c["blocking"] for c in checks) else "ready"
    return status, checks, spec_d, transform


def run_for_placement(db: Session, project: Project, placement: Placement, spec_row: ProductSpec) -> Preflight:
    status, checks, spec_d, transform = evaluate(db, project, placement, spec_row)
    pf = Preflight(
        id=new_id("pf"),
        project_id=project.id,
        placement_id=placement.id,
        design_version_id=placement.design_version_id,
        product=placement.product,
        spec_snapshot=spec_d,
        transform_snapshot=transform,
        checks=checks,
        status=status,
    )
    db.add(pf)
    db.flush()
    return pf
