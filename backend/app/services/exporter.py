"""Builds the proofing package: 9 production PDFs + 9 proof PDFs + mock-ups + source CSV + spec list + checksums + notes."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime
from typing import Dict, List

from sqlalchemy.orm import Session

from ..config import APP_VERSION, settings
from ..models import Export, File, Job, Project, now
from . import geometry as G
from . import jobs as J
from .generation import current_items, load_master
from .mockup import mockup
from .pdfgen import build_pdf, slug_for
from .preflight import COLOR_NOTE, evaluate
from .render import render_bleed_raster, to_jpeg_bytes
from .sources import TEMPLATE_HEADER, latest_review, source_rows, sources_for_version, to_csv, REVIEW_LABEL
from .storage import abs_path, save_bytes

SPEC_HEADER = ["作品ID", "方案", "产品", "成品宽mm", "成品高mm", "每边出血mm", "含出血宽mm", "含出血高mm", "安全内缩mm", "dpi", "像素下限宽", "像素下限高", "PDF内图像宽px", "PDF内图像高px", "有效ppi", "色彩", "文件", "SHA256"]


def _safe(name: str) -> str:
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", name).strip("_")


def item_id(project: Project, slot: str, product: str) -> str:
    return f"{project.id[-6:].upper()}-{slot}-{product}"


def preflight_all(db: Session, project: Project) -> List[Dict]:
    out = []
    for it in current_items(db, project):
        status, checks, spec_d, transform = evaluate(db, project, it["placement"], it["spec"], it["version"], it["design"])
        out.append({"item": it, "status": status, "checks": checks, "spec": spec_d, "transform": transform})
    return out


def blocking_summary(results: List[Dict]) -> List[Dict]:
    blocked = []
    for r in results:
        bad = [c for c in r["checks"] if c["blocking"]]
        if bad:
            it = r["item"]
            blocked.append({
                "slot": it["design"].slot, "design": it["design"].name, "product": it["spec"].product, "productLabel": it["spec"].label,
                "placementId": it["placement"].id, "problems": [{"id": c["id"], "label": c["label"], "detail": c["detail"]} for c in bad],
            })
    return blocked


def execute_export_job(db: Session, job: Job) -> Dict:
    ex = db.get(Export, job.payload["export_id"])
    project = db.get(Project, ex.project_id)
    ex.status = "running"
    db.commit()
    results = preflight_all(db, project)
    if len(results) != 9:
        ex.status = "failed"
        db.commit()
        raise J.FatalError("INCOMPLETE_SET", f"当前只有 {len(results)} 件配置，需要 3 套 × 3 品类 = 9 件")
    blocked = blocking_summary(results)
    if ex.mode == "production" and blocked:
        ex.status = "blocked"
        ex.blocked = blocked
        db.commit()
        raise J.FatalError("EXPORT_BLOCKED", "预检未通过，拒绝正式出稿", details=blocked)
    opts = ex.options or {}
    root = _safe(f"{project.theme}_打样包" if ex.mode == "production" else f"{project.theme}_校验包")
    files: Dict[str, bytes] = {}
    spec_rows: List[List] = []
    items_meta: List[Dict] = []
    src_items: List[Dict] = []
    masters: Dict[str, object] = {}
    for idx, r in enumerate(results):
        J.heartbeat(db, job, progress=idx / 10)
        it = r["item"]
        d, v, p, srow = it["design"], it["version"], it["placement"], it["spec"]
        spec = G.validate_spec({"product": srow.product, "label": srow.label, "width_mm": srow.width_mm, "height_mm": srow.height_mm, "bleed_mm": srow.bleed_mm, "safe_inset_mm": srow.safe_inset_mm, "dpi": srow.dpi})
        if v.id not in masters:
            masters[v.id] = load_master(db, v)
        master = masters[v.id]
        placed = G.place(spec, v.master_w, v.master_h, G.transform_from_row(p))
        raster = render_bleed_raster(master, spec, placed)
        srcs = sources_for_version(db, v.id)
        ai = any(s.kind == "ai_generated" for s in srcs)
        iid = item_id(project, d.slot, spec.product)
        label = f"{d.slot} {d.name}"
        base = _safe(f"{d.slot}_{d.name}_{G.PRODUCT_SHORT.get(spec.product, spec.product)}_{spec.bleed_w_mm:g}x{spec.bleed_h_mm:g}mm")
        meta = {
            "subject": f"{project.theme}｜{label}｜{spec.label} {spec.width_mm:g}×{spec.height_mm:g} mm +{spec.bleed_mm:g} mm 出血",
            "keywords": f"item={iid}; design_version={v.id}; provider={v.provider}; ai_generated={'yes' if ai else 'no'}; seed={v.seed}; request={v.request_id}; spec_version={srow.version}",
        }
        pdf = build_pdf(raster=raster, spec=spec, placed=placed, title=f"{project.theme} {label} {spec.label}", meta=meta,
                        ai_label=("AI 生成" if ai else None), proof=False, slug_text=slug_for(spec, label, f"| {iid}"))
        prod_path = f"{root}/print/{base}.pdf"
        files[prod_path] = pdf
        if opts.get("include_proof", True):
            files[f"{root}/proof/{base}_校验稿.pdf"] = build_pdf(raster=raster, spec=spec, placed=placed, title=f"校验稿 {label} {spec.label}", meta=meta,
                                                                ai_label=("AI 生成" if ai else None), proof=True, key_regions=v.key_regions, slug_text=slug_for(spec, label, f"| {iid} | 校验稿"))
        files[f"{root}/mockups/{base}_样机预览.jpg"] = to_jpeg_bytes(mockup(raster, spec), 86)
        sha = hashlib.sha256(pdf).hexdigest()
        spec_rows.append([iid, label, spec.label, f"{spec.width_mm:g}", f"{spec.height_mm:g}", f"{spec.bleed_mm:g}", f"{spec.bleed_w_mm:g}", f"{spec.bleed_h_mm:g}",
                          f"{spec.safe_inset_mm:g}", spec.dpi, spec.raster_px[0], spec.raster_px[1], raster.size[0], raster.size[1], f"{placed.effective_ppi:.0f}", "RGB (sRGB)", f"print/{base}.pdf", sha])
        rv = latest_review(db, v.id)
        items_meta.append({
            "itemId": iid, "slot": d.slot, "design": d.name, "designVersionId": v.id, "versionNumber": v.number, "product": spec.product,
            "productLabel": spec.label, "spec": spec.summary(), "specVersion": srow.version, "transform": r["transform"],
            "file": f"print/{base}.pdf", "sha256": sha, "bytes": len(pdf), "imagePx": list(raster.size), "effectivePpi": round(placed.effective_ppi, 1),
            "aiGenerated": ai, "aiLabel": ("AI 生成｜" + G.describe_label_position(spec)) if ai else None, "provider": v.provider,
            "modelVersion": v.model_version, "seed": v.seed, "requestId": v.request_id, "preflight": r["status"],
            "architectureReview": ({"status": rv.status, "reviewer": rv.reviewer, "basis": rv.basis} if rv else None),
            "sources": [s.code for s in srcs],
            "ai": (_ai_summary(v.ai_meta) if v.ai_meta else None),
        })
        for s_ in srcs:  # AI originals travel with the package so the source table's relative paths resolve
            if s_.kind == "ai_generated" and "_ai_raw_" in (s_.evidence_path or "") and s_.file_id:
                key = f"{root}/{s_.evidence_path}"
                if key not in files:
                    fr = db.get(File, s_.file_id)
                    files[key] = abs_path(fr).read_bytes()
        src_items.append({"item_id": iid, "design_label": label, "version_id": v.id})
    J.heartbeat(db, job, progress=0.92)
    files[f"{root}/素材来源表.csv"] = to_csv(TEMPLATE_HEADER, source_rows(db, project, src_items))
    files[f"{root}/规格清单.csv"] = to_csv(SPEC_HEADER, [[str(x) for x in row] for row in spec_rows])
    manifest = {
        "app": "街印 StreetPrint", "version": APP_VERSION, "env": settings.env, "exportId": ex.id, "mode": ex.mode,
        "project": {"id": project.id, "theme": project.theme, "motifs": project.motifs, "preserveArchitecture": project.preserve_architecture},
        "revisionId": project.active_revision_id, "createdAt": now().isoformat(), "itemCount": len(items_meta), "items": items_meta,
        "color": COLOR_NOTE, "units": "mm；PDF 单位换算 1 pt = 25.4/72 mm",
        "notes": "生成图不是史料；原貌复核依据见来源表。校验稿（proof/）含辅助线，不可直接印刷；样机（mockups/）仅预览。",
    }
    files[f"{root}/manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    files[f"{root}/打样说明.md"] = _readme(project, ex, items_meta).encode("utf-8")
    sums = "".join(f"{hashlib.sha256(b).hexdigest()}  {path[len(root) + 1:]}\n" for path, b in sorted(files.items()))
    files[f"{root}/checksums.sha256"] = sums.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(files):
            z.writestr(path, files[path])
    J.heartbeat(db, job, progress=0.97)
    zname = f"{root}.zip"
    zf = save_bytes(db, buf.getvalue(), name=zname, mime="application/zip", kind="export", owner_id=ex.owner_id, project_id=project.id)
    # individual production PDFs are also addressable via /files/:id
    pdf_ids = {}
    for m in items_meta:
        fr = save_bytes(db, files[f"{root}/{m['file']}"], name=m["file"].split("/")[-1], mime="application/pdf", kind="print_pdf", owner_id=ex.owner_id, project_id=project.id)
        m["fileId"] = fr.id
        pdf_ids[m["itemId"]] = fr.id
    ex.file_id = zf.id
    ex.items = items_meta
    ex.manifest = {k: v for k, v in manifest.items() if k != "items"}
    ex.status = "ready"
    ex.finished_at = now()
    db.commit()
    return {"export_id": ex.id, "file_id": zf.id, "sha256": zf.sha256, "bytes": zf.size, "items": len(items_meta), "pdf_file_ids": pdf_ids}


def _ai_summary(meta: dict) -> dict:
    raw = meta.get("raw") or {}
    comp = meta.get("compose") or {}
    vc = meta.get("visionCheck") or {}
    return {"rawPx": raw.get("px"), "rawSha256": raw.get("sha256"), "model": raw.get("model"), "saigRequestId": raw.get("saigRequestId"),
            "upstreamRequestId": raw.get("upstreamRequestId"), "composer": comp.get("composer"), "layout": comp.get("layout"),
            "upscaled": comp.get("upscaled"), "visionCheck": {k: vc.get(k) for k in ("status", "flags", "note", "model")} if vc else None,
            "visionCheckIsAdvisory": True}


def _readme(project: Project, ex: Export, items: List[Dict]) -> str:
    lines = [
        f"# {project.theme} · {'打样包' if ex.mode == 'production' else '校验包（非正式出稿）'}",
        "",
        f"- 导出编号：{ex.id}　生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}　件数：{len(items)}（3 套 × 3 品类）",
        "- 目录：print/ 生产 PDF（只含图案、裁切标记与文件信息条）；proof/ 校验稿（含出血红线、裁切黑线、安全区绿色虚线、关键内容橙框）；mockups/ 样机预览（不可印刷）",
        "- 每个 PDF：MediaBox 在 BleedBox 外再扩，用于放置裁切标记；TrimBox = 成品尺寸；BleedBox = 成品 + 每边出血；出血区为图案的实际延展内容。",
        "- 尺寸以 mm 建模；PDF 单位 1 pt = 25.4/72 mm；像素下限 = ceil(含出血 mm × dpi / 25.4)。",
        f"- 色彩：{COLOR_NOTE}",
        "- 来源：见 素材来源表.csv（逐件 × 逐来源，含 SHA256、作者/模型版本、生成凭证或公有领域依据、AI 标识与原貌审核）。",
        "- 校验：`shasum -a 256 -c checksums.sha256`。",
        "",
        "## 打样前需人工确认",
        "1. 用厂家实际规格核对 规格清单.csv（本包使用的规格版本见 manifest.json）。",
        "2. 打印 proof/ 中的校验稿时选择「实际大小」，用尺量裁切线。",
        "3. 历史建筑表现以人工复核结论为准，生成图不是史料。",
        "4. 需要 CMYK 时请由印厂按其 ICC 转换并出数码样确认色差。",
        "",
        "| 作品ID | 方案 | 产品 | 含出血 mm | 图像 px | 有效 ppi | AI | 复核 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for m in items:
        rv = m.get("architectureReview") or {}
        lines.append(f"| {m['itemId']} | {m['slot']} {m['design']} v{m['versionNumber']} | {m['productLabel']} | {m['spec']['bleed_size_mm'][0]:g}×{m['spec']['bleed_size_mm'][1]:g} | {m['imagePx'][0]}×{m['imagePx'][1]} | {m['effectivePpi']:.0f} | {'是' if m['aiGenerated'] else '否'} | {REVIEW_LABEL.get(rv.get('status', ''), '无需')} |")
    return "\n".join(lines) + "\n"
