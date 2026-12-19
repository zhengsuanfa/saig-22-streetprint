"""INDEPENDENT BLIND SET (CLAUDE.md §5): five Jiang'an themes that took no part in development.

tests/blind/blind_themes.json is read ONLY by this file. It must not be used by app code, fixtures, demos, other tests or
for tuning the generator — regression/training samples (briefs.json, cases.json) are not a substitute for this blind run.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest
from PIL import Image
import io

from app.services.procedural import hamming, structural_signature
from tests import helpers as H

pytestmark = pytest.mark.slow

BLIND = json.loads((Path(__file__).with_name("blind_themes.json")).read_text(encoding="utf-8"))["themes"]
DEV_THEMES = {b["theme"].strip() for b in H.briefs()} | {"巴公房子", "黎黄陂路", "坤厚里"}


def test_blind_set_is_disjoint_from_development_material():
    assert len(BLIND) == 5
    themes = [b["theme"] for b in BLIND]
    assert len(set(themes)) == 5
    assert not set(themes) & DEV_THEMES
    cases_text = json.dumps(H.cases(), ensure_ascii=False)
    for t in themes:
        assert t not in cases_text


@pytest.mark.parametrize("brief", BLIND, ids=[b["theme"] for b in BLIND])
def test_blind_theme_generates_three_print_ready_designs(app_client, brief):
    h = H.new_designer(app_client, "blind")
    p = H.create_project(app_client, h, brief["theme"], brief["motifs"], brief["preserveArchitecture"])
    rev, job = H.generate(app_client, h, p["id"])
    assert job["status"] == "succeeded", job
    designs = rev["designs"]
    assert len(designs) == 3 and len({d["id"] for d in designs}) == 3
    assert {d["styleKey"] for d in designs} == {"woodcut", "cyanotype", "lattice"}
    for d in designs:
        v = d["activeVersion"]
        assert v["status"] == "ready" and brief["theme"] in v["promptSummary"], v["promptSummary"]
    # three structurally different images (not recolours), measured on the real masters
    sigs = {}
    for d in designs:
        data, _ = H.download(app_client, d["activeVersion"]["master"]["url"])
        sigs[d["slot"]] = structural_signature(Image.open(io.BytesIO(data)))
    dists = {a + b: round(hamming(sigs[a], sigs[b]), 3) for a, b in itertools.combinations("ABC", 2)}
    assert min(dists.values()) >= 0.25, dists
    # default placement: key content inside the safe area and the bleed fully covered, for all 9 items
    pf = app_client.post(f"/api/v1/projects/{p['id']}/preflight", headers=h).json()
    assert pf["total"] == 9
    for it in pf["items"]:
        by = {c["id"]: c for c in it["checks"]}
        for cid in ("safe_zone", "bleed_fill", "resolution"):
            assert by[cid]["status"] == "pass", (brief["theme"], it["slot"], it["product"], by[cid])
        expect_arch = "fail" if brief["preserveArchitecture"] else "na"
        assert by["architecture"]["status"] == expect_arch
    # the 9 PDFs parse with an independent library and carry the fixture sizes
    ex = H.export(app_client, h, p["id"], "proof", include_proof=False)
    fx = H.print_spec()
    assert len(ex["items"]) == 9
    for it in ex["items"]:
        b, hdr = H.download(app_client, it["fileUrl"])
        assert hdr["x-content-sha256"] == H.sha256(b)
        f = H.pdf_facts(b)
        s = fx[it["product"]]
        assert f["pages"] == 1
        assert f["trim_size"] == pytest.approx((s["widthMm"], s["heightMm"]), abs=0.1)
        assert f["bleed_size"] == pytest.approx(tuple(s["bleedSizeMm"]), abs=0.1)
        assert f["images"][0][0] >= s["bleedRasterPx"][0] and f["images"][0][1] >= s["bleedRasterPx"][1]
