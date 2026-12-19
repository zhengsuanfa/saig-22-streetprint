"""Unit: local procedural generator — determinism, three structurally different styles, key regions in the safe area."""
from __future__ import annotations

import itertools
import random

import pytest
from PIL import Image, ImageOps

from app.services import geometry as G
from app.services import procedural as P

THEMES = ["老街", "江滩晨雾", "里分人家", "铁路旧站", "租界街巷", "梧桐小路", "红砖洋楼", "码头仓库", "石库门里", "钟楼广场", "街角咖啡", "旧邮局"]
MOTIF_POOL = ["红砖", "阳台", "梧桐", "树影", "街角", "石板路", "拱窗", "穹顶", "路灯", "单车", "铁艺"]


def _inputs(n: int, seed: int = 2212):
    rng = random.Random(seed)
    for i in range(n):
        theme = THEMES[i % len(THEMES)]
        motifs = rng.sample(MOTIF_POOL, k=rng.randint(0, 3))
        yield P.GenInput(theme=theme, motifs=motifs, requirements="", seed=rng.randint(1, 2**31 - 1))


@pytest.mark.parametrize("slot", ["A", "B", "C"])
def test_same_seed_same_pixels(slot):
    inp = P.GenInput(theme="江岸老街", motifs=["红砖", "阳台"], seed=424242)
    a = P.generate(slot, inp, 600)
    b = P.generate(slot, inp, 600)
    assert a.image.size == (600, 600)
    assert a.image.tobytes() == b.image.tobytes()
    assert a.key_regions == b.key_regions and a.palette == b.palette


@pytest.mark.parametrize("slot", ["A", "B", "C"])
def test_different_seed_different_pixels(slot):
    a = P.generate(slot, P.GenInput(theme="江岸老街", motifs=[], seed=1), 400)
    b = P.generate(slot, P.GenInput(theme="江岸老街", motifs=[], seed=2), 400)
    assert a.image.tobytes() != b.image.tobytes()


def test_three_styles_pairwise_structurally_distinct():
    worst = 1.0
    detail = []
    for inp in _inputs(10):
        sigs = {s: P.structural_signature(P.generate(s, inp, 800).image) for s in "ABC"}
        for a, b in itertools.combinations("ABC", 2):
            d = P.hamming(sigs[a], sigs[b])
            detail.append((inp.theme, inp.seed, a + b, round(d, 3)))
            worst = min(worst, d)
    assert worst >= 0.25, f"min pairwise structural distance {worst:.3f}: {sorted(detail, key=lambda x: x[3])[:5]}"


def _recolours(img: Image.Image):
    r, g, b = img.split()
    yield "channel-swap", Image.merge("RGB", (b, r, g))
    yield "tone-map", ImageOps.colorize(img.convert("L"), (20, 30, 90), (250, 240, 200))
    h, s, v = img.convert("HSV").split()
    yield "hue+120", Image.merge("HSV", (h.point(lambda x: (x + 85) % 256), s, v)).convert("RGB")


@pytest.mark.parametrize("slot", ["A", "B", "C"])
def test_pure_recolour_is_structurally_same(slot):
    """Proves the metric: changing only colours must NOT look like a new design (distance < 0.1)."""
    img = P.generate(slot, P.GenInput(theme="江岸老街", motifs=["红砖"], seed=77), 800).image
    sig = P.structural_signature(img)
    dists = {name: round(P.hamming(sig, P.structural_signature(rc)), 3) for name, rc in _recolours(img)}
    assert max(dists.values()) < 0.1, f"style {slot}: recolour distances {dists}"


def test_recolour_far_below_style_threshold():
    """Weaker property the product actually relies on: recolours stay well under the 0.25 'different design' bar."""
    for slot in "ABC":
        for inp in _inputs(4, seed=99):
            img = P.generate(slot, inp, 800).image
            sig = P.structural_signature(img)
            for name, rc in _recolours(img):
                d = P.hamming(sig, P.structural_signature(rc))
                assert d < 0.25, (slot, inp.theme, inp.seed, name, d)


@pytest.mark.parametrize("product", ["postcard", "tote-print", "magnet"])
def test_key_regions_inside_safe_rect_default_placement(product):
    spec = G.validate_spec(next(s for s in G.DEFAULT_SPECS if s["product"] == product))
    bad = []
    checked = 0
    for inp in _inputs(12, seed=sum(map(ord, product))):
        for slot in "ABC":
            out = P.generate(slot, inp, 1000)
            placed = G.place(spec, out.image.size[0], out.image.size[1], G.Transform())
            for r in out.key_regions:
                checked += 1
                rect = G.region_to_mm(placed, tuple(r["box"]))
                if not G.rect_inside(rect, spec.safe_rect):
                    bad.append((slot, inp.theme, inp.seed, r["name"], [round(v, 2) for v in rect]))
    assert checked > 0
    assert not bad, f"key regions outside safe rect {spec.safe_rect}: {bad[:5]}"


def test_styles_are_named_and_distinct():
    assert {v["key"] for v in P.STYLES.values()} == {"woodcut", "cyanotype", "lattice"}


def test_summary_carries_theme_and_seed():
    inp = P.GenInput(theme="测试主题", motifs=["红砖"], seed=12345)
    for slot in "ABC":
        out = P.generate(slot, inp, 400)
        assert "测试主题" in out.summary and "seed=12345" in out.summary


def test_extract_features_from_motifs():
    f = P.extract_features(["红砖", "转角阳台"])
    assert f["brick"] and f["balcony"] and f["corner"]
    assert not f["dome"]
