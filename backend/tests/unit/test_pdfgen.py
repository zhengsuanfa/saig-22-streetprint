"""Unit: production/proof PDF writer, verified with pypdf + pypdfium2 (independent of ReportLab)."""
from __future__ import annotations

import pytest

from app.config import settings
from app.services import geometry as G
from app.services import procedural as P
from app.services.pdfgen import build_pdf, slug_for
from app.services.render import render_bleed_raster
from tests import helpers as H

FIX = H.print_spec()
_MASTERS = {}


def _master(slot: str):
    if slot not in _MASTERS:
        _MASTERS[slot] = P.generate(slot, P.GenInput(theme="单元测试老街", motifs=["红砖", "阳台"], seed=9090), settings.master_px)
    return _MASTERS[slot]


def _pdf(product: str, slot: str = "A", ai: bool = False, proof: bool = False, t: G.Transform = G.Transform()):
    spec = G.validate_spec(next(s for s in G.DEFAULT_SPECS if s["product"] == product))
    out = _master(slot)
    placed = G.place(spec, out.image.size[0], out.image.size[1], t)
    raster = render_bleed_raster(out.image, spec, placed)
    pdf = build_pdf(raster=raster, spec=spec, placed=placed, title="unit", meta={"keywords": "unit"}, ai_label=("AI 生成" if ai else None),
                    proof=proof, key_regions=out.key_regions, slug_text=slug_for(spec, f"{slot} unit"))
    return spec, raster, pdf


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
@pytest.mark.parametrize("slot", ["A", "B", "C"])
def test_boxes_and_pixels_pypdf(product, slot):
    fx = FIX[product]
    spec, raster, pdf = _pdf(product, slot)
    f = H.pdf_facts(pdf)
    assert f["pages"] == 1
    assert f["trim_size"] == pytest.approx((fx["widthMm"], fx["heightMm"]), abs=0.1)
    assert f["bleed_size"] == pytest.approx(tuple(fx["bleedSizeMm"]), abs=0.1)
    t, b, m = f["trim"], f["bleed"], f["media"]
    # BleedBox = TrimBox grown by the bleed on every side
    for i, sgn in enumerate((-1, -1, 1, 1)):
        assert b[i] - t[i] == pytest.approx(sgn * fx["bleedMm"], abs=0.1)
    # MediaBox strictly larger than BleedBox on every side (room for crop marks outside the finished size)
    assert m[0] < b[0] and m[1] < b[1] and m[2] > b[2] and m[3] > b[3]
    assert len(f["images"]) == 1, "production page must carry exactly one artwork raster"
    w, h = f["images"][0]
    assert w >= fx["bleedRasterPx"][0] and h >= fx["bleedRasterPx"][1], (w, h, fx["bleedRasterPx"])
    assert "AI 生成" not in f["text"], "non-AI artwork must not carry the AI mark"


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
@pytest.mark.parametrize("slot", ["A", "B", "C"])
def test_bleed_has_real_content_and_outside_is_white(product, slot):
    spec, raster, pdf = _pdf(product, slot)
    f = H.pdf_facts(pdf)
    img, ppm, page_h = H.render(pdf, px_per_mm=6.0)
    for side, rect in H.bleed_strips_mm(f["trim"], f["bleed"]).items():
        wf = H.white_fraction(img, H.mm_rect_to_px(rect, ppm, page_h))
        assert wf < 0.5, f"{slot}/{product}: bleed strip {side} is {wf:.0%} blank white"
    frac = H.outside_bleed_nonwhite_fraction(img, f["bleed"], ppm, page_h)
    assert 0 < frac < 0.04, f"outside BleedBox should be white except marks/slug, got {frac:.2%} non-white"


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_crop_marks_outside_bleed(product):
    spec, raster, pdf = _pdf(product, "B")
    f = H.pdf_facts(pdf)
    img, ppm, page_h = H.render(pdf, px_per_mm=8.0)
    tx0, ty0, tx1, ty1 = f["trim"]
    bx0, by0, bx1, by1 = f["bleed"]
    # horizontal mark on the bottom trim line, left of the bleed: x in [bx0-6, bx0-1], y = ty0
    l, t, r, b = H.mm_rect_to_px((bx0 - 6.0, ty0 - 0.3, bx0 - 0.6, ty0 + 0.3), ppm, page_h)
    assert H.white_fraction(img, (l, t, r, b)) < 0.9, "no crop mark found on the bottom-left trim line"
    # vertical mark on the right trim line, above the bleed
    l, t, r, b = H.mm_rect_to_px((tx1 - 0.3, by1 + 0.6, tx1 + 0.3, by1 + 6.0), ppm, page_h)
    assert H.white_fraction(img, (l, t, r, b)) < 0.9, "no crop mark found on the top-right trim line"
    # nothing drawn inside the gap between the bleed edge and the marks (marks never enter the bleed)
    l, t, r, b = H.mm_rect_to_px((bx1 + 0.15, ty0 + 2, bx1 + 0.85, ty1 - 2), ppm, page_h)
    assert H.white_fraction(img, (l, t, r, b)) > 0.98


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_ai_label_visible_inside_safe_rect(product):
    import pypdfium2 as pdfium

    spec, raster, pdf = _pdf(product, "A", ai=True)
    f = H.pdf_facts(pdf)
    assert "AI 生成" in f["text"], "pypdf cannot find the visible AI mark"
    doc = pdfium.PdfDocument(pdf)
    tp = doc[0].get_textpage()
    found = tp.search("AI 生成").get_next()
    assert found, "pdfium cannot find the AI mark"
    idx, cnt = found
    boxes = [tp.get_charbox(idx + k) for k in range(cnt)]
    boxes = [bx for bx in boxes if bx[2] - bx[0] > 0.5]  # skip the zero-width space glyph
    x0 = min(b[0] for b in boxes) / H.PT_PER_MM
    y0 = min(b[1] for b in boxes) / H.PT_PER_MM
    x1 = max(b[2] for b in boxes) / H.PT_PER_MM
    y1 = max(b[3] for b in boxes) / H.PT_PER_MM
    tx0, ty0, tx1, ty1 = f["trim"]
    s = spec.safe_inset_mm
    assert x0 >= tx0 + s - 0.05 and y0 >= ty0 + s - 0.05 and x1 <= tx1 - s + 0.05 and y1 <= ty1 - s + 0.05, ((x0, y0, x1, y1), f["trim"])
    tp.close()
    doc.close()


def test_proof_layer_only_in_proof_pdf():
    _, _, prod = _pdf("postcard", "A", proof=False)
    _, _, proof = _pdf("postcard", "A", proof=True)
    assert "校验稿" not in H.pdf_facts(prod)["text"]
    assert "校验稿" in H.pdf_facts(proof)["text"]
    # same boxes in both
    assert H.pdf_facts(prod)["trim"] == pytest.approx(H.pdf_facts(proof)["trim"])


def test_uncovered_placement_renders_white_bleed():
    """When the artwork is shrunk the raster really leaves white paper — which preflight must block."""
    spec, raster, pdf = _pdf("magnet", "B", t=G.Transform(0.8, 0.8))
    f = H.pdf_facts(pdf)
    img, ppm, page_h = H.render(pdf, px_per_mm=6.0)
    strips = H.bleed_strips_mm(f["trim"], f["bleed"])
    assert H.white_fraction(img, H.mm_rect_to_px(strips["left"], ppm, page_h)) > 0.9
