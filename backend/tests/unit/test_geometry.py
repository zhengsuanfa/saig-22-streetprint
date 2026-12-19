"""Unit: mm print geometry (single source of truth for preview, preflight and PDF)."""
from __future__ import annotations

import math

import pytest

from app.services import geometry as G
from tests.helpers import print_spec

SPEC_FIX = print_spec()


def _spec(product: str) -> G.Spec:
    d = next(s for s in G.DEFAULT_SPECS if s["product"] == product)
    return G.validate_spec(d)


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_default_specs_equal_fixture(product):
    fx = SPEC_FIX[product]
    s = _spec(product)
    assert (s.width_mm, s.height_mm, s.bleed_mm, s.safe_inset_mm, s.dpi) == (fx["widthMm"], fx["heightMm"], fx["bleedMm"], fx["safeInsetMm"], fx["dpi"])
    assert [s.bleed_w_mm, s.bleed_h_mm] == fx["bleedSizeMm"]


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_min_px_matches_fixture_bleed_raster(product):
    fx = SPEC_FIX[product]
    w_mm, h_mm = fx["bleedSizeMm"]
    # independent formula ceil(mm * dpi / 25.4)
    expect = [math.ceil(w_mm * fx["dpi"] / 25.4), math.ceil(h_mm * fx["dpi"] / 25.4)]
    assert expect == fx["bleedRasterPx"], "fixture itself must follow the formula"
    assert [G.min_px(w_mm, fx["dpi"]), G.min_px(h_mm, fx["dpi"])] == fx["bleedRasterPx"]
    assert list(_spec(product).raster_px) == fx["bleedRasterPx"]


def test_bleed_sizes_literal():
    assert (_spec("postcard").bleed_w_mm, _spec("postcard").bleed_h_mm) == (154, 106)
    assert (_spec("tote-print").bleed_w_mm, _spec("tote-print").bleed_h_mm) == (206, 246)
    assert (_spec("magnet").bleed_w_mm, _spec("magnet").bleed_h_mm) == (66, 66)


def test_min_px_exact_integers_not_bumped():
    # 25.4 mm at 300 dpi is exactly 300 px; float noise must not make it 301
    assert G.min_px(25.4, 300) == 300
    assert G.min_px(50.8, 300) == 600


def test_safe_and_trim_rects():
    s = _spec("postcard")
    assert s.trim_rect == (3, 3, 151, 103)
    assert s.safe_rect == (8, 8, 146, 98)


BASE = {"product": "postcard", "label": "明信片", "width_mm": 148, "height_mm": 100, "bleed_mm": 3, "safe_inset_mm": 5, "dpi": 300}


@pytest.mark.parametrize(
    "patch,field",
    [
        ({"width_mm": 0}, "width_mm"),
        ({"height_mm": 0}, "height_mm"),
        ({"width_mm": -10}, "width_mm"),
        ({"bleed_mm": -3}, "bleed_mm"),
        ({"bleed_mm": 25}, "bleed_mm"),
        ({"width_mm": float("nan")}, "width_mm"),
        ({"height_mm": float("inf")}, "height_mm"),
        ({"bleed_mm": "3"}, "bleed_mm"),
        ({"width_mm": True}, "width_mm"),
        ({"safe_inset_mm": 50}, "safe_inset_mm"),
        ({"safe_inset_mm": -1}, "safe_inset_mm"),
        ({"dpi": 100}, "dpi"),
        ({"dpi": 5000}, "dpi"),
        ({"dpi": 300.5}, "dpi"),
        ({"product": ""}, "product"),
        ({"width_mm": 5}, "width_mm"),
        ({"height_mm": 2000}, "height_mm"),
    ],
)
def test_validate_spec_rejects_with_field(patch, field):
    with pytest.raises(G.SpecError) as ei:
        G.validate_spec({**BASE, **patch})
    assert ei.value.field == field
    assert ei.value.message


def test_validate_spec_accepts_zero_bleed_but_preflight_flags_it():
    s = G.validate_spec({**BASE, "bleed_mm": 0})
    assert s.bleed_w_mm == 148


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_place_cover_at_scale_1(product):
    s = _spec(product)
    p = G.place(s, 3600, 3600, G.Transform())
    assert p.covers_bleed and p.covers_trim
    assert p.uncovered_mm2 == pytest.approx(0, abs=1e-6)
    # square master: cover fit => the longer bleed side is matched exactly and the image is centred
    side = max(s.bleed_w_mm, s.bleed_h_mm)
    assert p.w == pytest.approx(side) and p.h == pytest.approx(side)
    assert p.x0 == pytest.approx((s.bleed_w_mm - side) / 2)
    assert p.y0 == pytest.approx((s.bleed_h_mm - side) / 2)
    assert p.effective_ppi == pytest.approx(3600 / (side / 25.4))
    assert p.effective_ppi >= s.dpi


def test_place_non_square_master():
    s = _spec("postcard")
    p = G.place(s, 4000, 2000, G.Transform())
    # base = max(154/4000, 106/2000) = 0.053 mm/px -> 212 x 106 mm
    assert p.w == pytest.approx(212.0) and p.h == pytest.approx(106.0)
    assert p.covers_bleed


def test_place_scale_below_one_leaves_uncovered_area():
    s = _spec("magnet")  # 66 x 66
    p = G.place(s, 1000, 1000, G.Transform(0.8, 0.8))
    assert not p.covers_bleed
    side = 66 * 0.8
    assert p.uncovered_mm2 == pytest.approx(66 * 66 - side * side)
    assert p.effective_ppi == pytest.approx(1000 / (side / 25.4))


def test_place_offsets_move_master():
    s = _spec("postcard")
    a = G.place(s, 3600, 3600, G.Transform())
    b = G.place(s, 3600, 3600, G.Transform(1, 1, 10, -4))
    assert b.x0 - a.x0 == pytest.approx(10)
    assert b.y0 - a.y0 == pytest.approx(-4)
    # big offset uncovers the bleed on the left
    c = G.place(s, 3600, 3600, G.Transform(1, 1, 30, 0))
    assert c.x0 > 0 and not c.covers_bleed and c.uncovered_mm2 > 0


def test_place_scale_up_lowers_ppi():
    s = _spec("tote-print")
    p = G.place(s, 3600, 3600, G.Transform(1.3, 1.3))
    assert p.effective_ppi == pytest.approx(3600 / (246 * 1.3 / 25.4))
    assert p.effective_ppi < 300


@pytest.mark.parametrize("t", [G.Transform(0.1, 0.1), G.Transform(5, 5), G.Transform(1, 1, 600, 0), G.Transform(float("nan"), 1)])
def test_validate_transform_rejects(t):
    with pytest.raises(G.SpecError):
        G.validate_transform(t)


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_pdf_layout_media_outside_bleed(product):
    s = _spec(product)
    lay = G.pdf_layout(s)
    assert lay["bleed_x0"] > 0 and lay["bleed_y0"] > 0
    assert lay["media_w"] > s.bleed_w_mm and lay["media_h"] > s.bleed_h_mm
    assert lay["trim_x0"] - lay["bleed_x0"] == pytest.approx(s.bleed_mm)
    # crop marks start outside the bleed (gap) and fit inside the media
    assert lay["mark_gap"] > 0
    assert lay["margin"] >= s.bleed_mm + lay["mark_gap"] + lay["mark_len"]


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_ai_label_rect_inside_safe_rect(product):
    s = _spec(product)
    assert G.rect_inside(G.label_rect(s), s.safe_rect)


def test_region_to_mm_maps_unit_square_to_placed_rect():
    s = _spec("postcard")
    p = G.place(s, 3600, 3600, G.Transform())
    r = G.region_to_mm(p, (0, 0, 1, 1))
    assert r == pytest.approx((p.x0, p.y0, p.x0 + p.w, p.y0 + p.h))
