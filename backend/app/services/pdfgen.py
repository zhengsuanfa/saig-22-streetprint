"""Production and proof PDFs written with ReportLab (verification uses different libraries: pypdf / pdfium / pdf-lib).

Production PDF (one page):
  MediaBox  = trim + (bleed + gap + mark + slug) on every side — enlarged so marks/slug sit outside the finished size
  BleedBox  = trim + bleed, fully covered by the artwork raster (real extended content, never mirrored or blank)
  TrimBox   = finished size
  Crop marks in registration colour outside the BleedBox; slug line (file facts) outside the BleedBox.
  The AI mark (only when any source is AI-generated) is vector text inside the safe area.
  No mock-up, shadow, perspective, guide or UI is drawn into production files.
Proof PDF: the same page plus a separate proof layer (bleed red, trim black, safe green dashed, key regions orange).
"""
from __future__ import annotations

import io
from datetime import datetime
from typing import Dict, List, Optional

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from ..config import FONT_PATH
from .geometry import Placed, Spec, label_rect, mm_to_pt, pdf_layout, region_to_mm

FONT_NAME = "StreetPrintCJK"
_font_ready = False


def _ensure_font() -> None:
    global _font_ready
    if not _font_ready:
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH)))
        _font_ready = True


def build_pdf(
    *,
    raster: Image.Image,
    spec: Spec,
    placed: Placed,
    title: str,
    meta: Dict[str, str],
    ai_label: Optional[str],
    proof: bool = False,
    key_regions: Optional[List[Dict]] = None,
    slug_text: str = "",
) -> bytes:
    _ensure_font()
    lay = pdf_layout(spec)
    P = mm_to_pt
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(P(lay["media_w"]), P(lay["media_h"])), pageCompression=1, invariant=0)
    c.setTitle(title)
    c.setAuthor(meta.get("author", "街印 StreetPrint"))
    c.setSubject(meta.get("subject", ""))
    c.setKeywords(meta.get("keywords", ""))
    c.setCreator("街印 StreetPrint 文创设计台")
    c.setProducer("StreetPrint pdfgen (ReportLab)")

    m = lay["margin"]
    b = spec.bleed_mm
    W, H = spec.width_mm, spec.height_mm
    trim = (P(m), P(m), P(m + W), P(m + H))
    bleed = (P(m - b), P(m - b), P(m + W + b), P(m + H + b))
    c.setTrimBox(trim)
    c.setBleedBox(bleed)
    c.setArtBox(trim)
    c.setCropBox((0, 0, P(lay["media_w"]), P(lay["media_h"])))

    # artwork raster exactly on the bleed box
    c.drawImage(ImageReader(raster), bleed[0], bleed[1], width=bleed[2] - bleed[0], height=bleed[3] - bleed[1])

    # visible AI mark inside the safe area (bleed-box coords y-down -> PDF y-up)
    if ai_label:
        lx0, ly0, lx1, ly1 = label_rect(spec)
        x0, y0 = P(m - b + lx0), P(m - b + (spec.bleed_h_mm - ly1))
        w, h = P(lx1 - lx0), P(ly1 - ly0)
        c.setFillColorRGB(1, 1, 1)
        c.setStrokeColorRGB(0.2, 0.14, 0.1)
        c.setLineWidth(0.4)
        c.roundRect(x0, y0, w, h, P(0.8), stroke=1, fill=1)
        c.setFillColorRGB(0.2, 0.14, 0.1)
        c.setFont(FONT_NAME, 6.5)
        c.drawCentredString(x0 + w / 2, y0 + h / 2 - 2.2, ai_label)

    # crop marks (registration colour) outside the bleed box
    c.setStrokeColorCMYK(1, 1, 1, 1)
    c.setLineWidth(0.25)
    gap, ml = lay["mark_gap"], lay["mark_len"]
    for tx in (m, m + W):
        for ty in (m, m + H):
            sgn_x = -1 if tx == m else 1
            sgn_y = -1 if ty == m else 1
            # horizontal mark on trim line ty, outside in x
            xa = tx + sgn_x * (b + gap)
            c.line(P(xa), P(ty), P(xa + sgn_x * ml), P(ty))
            # vertical mark on trim line tx, outside in y
            ya = ty + sgn_y * (b + gap)
            c.line(P(tx), P(ya), P(tx), P(ya + sgn_y * ml))

    if slug_text:
        c.setFillColorCMYK(0, 0, 0, 1)
        c.setFont(FONT_NAME, 5)
        c.drawString(P(m), P(m - b - gap - ml - 2.5), slug_text[:160])

    if proof:
        _proof_layer(c, spec, placed, lay, key_regions or [])

    c.showPage()
    c.save()
    return buf.getvalue()


def _proof_layer(c, spec: Spec, placed: Placed, lay: Dict[str, float], key_regions: List[Dict]) -> None:
    P = mm_to_pt
    m, b = lay["margin"], spec.bleed_mm
    W, H = spec.width_mm, spec.height_mm
    c.saveState()
    c.setLineWidth(0.6)
    c.setStrokeColorRGB(0.86, 0.1, 0.1)
    c.rect(P(m - b), P(m - b), P(W + 2 * b), P(H + 2 * b), stroke=1, fill=0)
    c.setStrokeColorRGB(0, 0, 0)
    c.rect(P(m), P(m), P(W), P(H), stroke=1, fill=0)
    s = spec.safe_inset_mm
    c.setStrokeColorRGB(0.1, 0.62, 0.24)
    c.setDash(3, 2)
    c.rect(P(m + s), P(m + s), P(W - 2 * s), P(H - 2 * s), stroke=1, fill=0)
    c.setStrokeColorRGB(0.95, 0.5, 0.1)
    c.setDash(1.5, 1.5)
    for r in key_regions:
        x0, y0, x1, y1 = region_to_mm(placed, tuple(r["box"]))
        c.rect(P(m - b + x0), P(m - b + (spec.bleed_h_mm - y1)), P(x1 - x0), P(y1 - y0), stroke=1, fill=0)
    c.setDash()
    c.setFillColorRGB(0.2, 0.14, 0.1)
    c.setFont(FONT_NAME, 6)
    top = P(m + H + b + 2)
    c.drawString(P(m), top, f"校验稿 · 不可直接印刷 ｜ 红=出血 {b:g}mm  黑=裁切 {W:g}×{H:g}mm  绿虚线=安全区内缩 {s:g}mm  橙=关键内容")
    c.restoreState()


def slug_for(spec: Spec, design_label: str, extra: str = "") -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"街印 StreetPrint | {design_label} | {spec.label} 成品 {spec.width_mm:g}×{spec.height_mm:g} mm | 出血 {spec.bleed_mm:g} mm | "
        f"含出血 {spec.bleed_w_mm:g}×{spec.bleed_h_mm:g} mm | {spec.dpi} dpi | RGB(sRGB) | {ts} {extra}"
    )
