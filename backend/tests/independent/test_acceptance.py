"""Independent acceptance checks (CLAUDE.md §2–§5) on the real 9-item proofing package, downloaded through the API.

All PDF facts are read with pypdf / pypdfium2 — never with ReportLab, which writes the files. Expectations come from
docs/fixtures (print-spec.json, expected-manifest.csv, sources-template.csv), not from the app's own constants.
"""
from __future__ import annotations

import csv
import io
import json
import re

import pytest

from tests import helpers as H

pytestmark = pytest.mark.slow

FIX = H.print_spec()
LABEL_TO_ID = {v["label"]: k for k, v in FIX.items()}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _csv_rows(raw: bytes):
    rows = H.read_csv_text(raw.decode("utf-8"))
    return rows[0], [dict(zip(rows[0], r)) for r in rows[1:] if r]


def _check_package(client, h, ex: dict, *, ai: bool, specs: dict = None):
    """Full independent check of one production export. Returns {'pdfs': {(slot, product): facts}, 'manifest': ...}."""
    specs = specs or {k: dict(widthMm=v["widthMm"], heightMm=v["heightMm"], bleedMm=v["bleedMm"], safeInsetMm=v["safeInsetMm"], dpi=v["dpi"]) for k, v in FIX.items()}
    data, hdr = H.download(client, ex["file"]["url"])
    assert H.sha256(data) == hdr["x-content-sha256"] == ex["file"]["sha256"]
    assert hdr["content-type"] == "application/zip"
    z, root = H.open_zip(data)
    names = z.namelist()
    assert root.endswith("_打样包")
    prints = sorted(n for n in names if n.startswith(f"{root}/print/") and n.endswith(".pdf"))
    proofs = [n for n in names if n.startswith(f"{root}/proof/")]
    mockups = [n for n in names if n.startswith(f"{root}/mockups/")]
    assert len(prints) == 9 and len(proofs) == 9 and len(mockups) == 9, (len(prints), len(proofs), len(mockups))
    for req in ("素材来源表.csv", "规格清单.csv", "manifest.json", "打样说明.md", "checksums.sha256"):
        assert f"{root}/{req}" in names, req

    # checksums.sha256 covers every other entry and matches the bytes
    sums = {}
    for line in z.read(f"{root}/checksums.sha256").decode("utf-8").splitlines():
        digest, _, path = line.partition("  ")
        sums[path] = digest
    assert set(sums) == {n[len(root) + 1:] for n in names if not n.endswith("checksums.sha256")}
    for path, digest in sums.items():
        assert H.sha256(z.read(f"{root}/{path}")) == digest, path

    manifest = json.loads(z.read(f"{root}/manifest.json"))
    assert manifest["itemCount"] == 9 and len(manifest["items"]) == 9 and manifest["mode"] == "production"
    by_file = {m["file"]: m for m in manifest["items"]}
    assert len({(m["slot"], m["product"]) for m in manifest["items"]}) == 9, "3 designs x 3 products, no duplicates"

    out = {}
    hashes = set()
    for n in prints:
        b = z.read(n)
        rel = n[len(root) + 1:]
        m = by_file[rel]
        assert m["sha256"] == H.sha256(b) == sums[rel]
        hashes.add(m["sha256"])
        product = m["product"]
        sp = specs[product]
        f = H.pdf_facts(b)
        assert f["pages"] == 1
        # TrimBox / BleedBox within 0.1 mm of the spec (pypdf)
        assert f["trim_size"] == pytest.approx((sp["widthMm"], sp["heightMm"]), abs=0.1), (rel, f["trim_size"])
        assert f["bleed_size"] == pytest.approx((sp["widthMm"] + 2 * sp["bleedMm"], sp["heightMm"] + 2 * sp["bleedMm"]), abs=0.1), (rel, f["bleed_size"])
        t, bl, me = f["trim"], f["bleed"], f["media"]
        for i, sgn in enumerate((-1, -1, 1, 1)):
            assert bl[i] - t[i] == pytest.approx(sgn * sp["bleedMm"], abs=0.1)
        assert me[0] < bl[0] and me[1] < bl[1] and me[2] > bl[2] and me[3] > bl[3], "MediaBox must extend beyond BleedBox"
        # raster pixels >= ceil(bleed mm * dpi / 25.4)
        need = (H.min_px(sp["widthMm"] + 2 * sp["bleedMm"], sp["dpi"]), H.min_px(sp["heightMm"] + 2 * sp["bleedMm"], sp["dpi"]))
        assert len(f["images"]) == 1 and f["images"][0][0] >= need[0] and f["images"][0][1] >= need[1], (rel, f["images"], need)
        # outer edge coverage: the bleed strips carry real artwork; nothing but marks/slug outside the BleedBox
        img, ppm, page_h = H.render(b, px_per_mm=5.0)
        for side, rect in H.bleed_strips_mm(t, bl).items():
            wf = H.white_fraction(img, H.mm_rect_to_px(rect, ppm, page_h))
            assert wf < 0.5, f"{rel}: bleed strip {side} {wf:.0%} blank"
        assert H.outside_bleed_nonwhite_fraction(img, bl, ppm, page_h) < 0.04
        # AI mark: present iff AI content
        assert ("AI 生成" in f["text"]) == ai, (rel, f["text"][:80])
        assert m["aiGenerated"] == ai
        out[(m["slot"], product)] = {"facts": f, "bytes": b, "manifest": m}
    assert len(hashes) == 9

    # 规格清单.csv vs expected-manifest.csv (fixture sizes) — only when the default example spec is in force
    spec_header, spec_rows = _csv_rows(z.read(f"{root}/规格清单.csv"))
    assert len(spec_rows) == 9
    for r in spec_rows:
        assert r["SHA256"] == by_file[r["文件"]]["sha256"]

    # 素材来源表.csv: template header, one or more evidence rows per item, no empty evidence
    src_header, src_rows = _csv_rows(z.read(f"{root}/素材来源表.csv"))
    assert src_header == H.sources_template_header()
    assert {r["作品ID"] for r in src_rows} == {m["itemId"] for m in manifest["items"]}
    for r in src_rows:
        assert HEX64.match(r["SHA256"]), r
        for col in ("作者或模型版本", "生成任务或公有领域依据", "证据链接或相对路径", "取得时间", "使用范围", "来源类型", "AI标识"):
            assert r[col].strip(), (col, r)
        assert r["审核状态"] in ("已通过", "不适用", "无需复核"), r
        if r["审核状态"] == "已通过":
            assert r["原貌审核人"].strip()
        if ai:
            assert r["来源类型"] == "AI 生成" and r["AI标识"].startswith("AI 生成") and "右下角" in r["AI标识"], r
        else:
            assert r["来源类型"].startswith("自有")
    readme = z.read(f"{root}/打样说明.md").decode("utf-8")
    assert "TrimBox" in readme and "BleedBox" in readme and "checksums.sha256" in readme
    return {"pdfs": out, "manifest": manifest, "spec_rows": spec_rows, "src_rows": src_rows, "zip": data}


@pytest.fixture(scope="module")
def flow(app_client):
    """create -> generate -> approve 3 architecture reviews -> production export -> download (all via the API)."""
    h = H.new_designer(app_client, "acceptance")
    brief = H.briefs()[0]
    p = H.create_project(app_client, h, brief["theme"], brief["motifs"], brief["preserveArchitecture"])
    rev, job = H.generate(app_client, h, p["id"])
    assert job["status"] == "succeeded"
    H.approve_reviews(app_client, h, p["id"])
    ex = H.export(app_client, h, p["id"], "production")
    return {"h": h, "project": p, "revision": rev, "export": ex}


def test_full_flow_nine_pdfs_independently_verified(app_client, flow):
    res = _check_package(app_client, flow["h"], flow["export"], ai=False)
    # expected-manifest.csv: every (方案, 产品) row with its sizes
    exp = H.expected_manifest()
    assert len(exp) == 9
    got = {(r["方案"].split()[0], r["产品"]): r for r in res["spec_rows"]}
    for e in exp:
        r = got[(e["方案"], e["产品"])]
        for col in ("成品宽mm", "成品高mm", "含出血宽mm", "含出血高mm", "每边出血mm"):
            assert float(r[col]) == float(e[col]), (e, col, r[col])
        f = res["pdfs"][(e["方案"], LABEL_TO_ID[e["产品"]])]["facts"]
        assert f["bleed_size"] == pytest.approx((float(e["含出血宽mm"]), float(e["含出血高mm"])), abs=0.1)
    # each production PDF also downloadable on its own with the same bytes
    for it in flow["export"]["items"]:
        b, hdr = H.download(app_client, it["fileUrl"])
        assert H.sha256(b) == it["sha256"] == hdr["x-content-sha256"]


def test_package_sources_traceable_to_generation_records(app_client, flow):
    h, pid = flow["h"], flow["project"]["id"]
    srcs = {s["sha256"]: s for s in app_client.get(f"/api/v1/projects/{pid}/sources", headers=h).json()}
    for d in flow["revision"]["designs"]:
        v = d["activeVersion"]
        s = srcs[v["master"]["sha256"]]
        assert s["complete"] and s["kind"] == "procedural"
        assert str(v["seed"]) in s["evidence"] and v["requestId"] in s["evidence"]
        m, _ = H.download(app_client, v["master"]["url"])
        assert H.sha256(m) == s["sha256"], "source hash must be the hash of the real master bytes"
    csv_r = app_client.get(f"/api/v1/projects/{pid}/sources.csv", headers=h)
    assert csv_r.status_code == 200 and "attachment" in csv_r.headers["content-disposition"]
    header = H.read_csv_text(csv_r.content.decode("utf-8"))[0]
    assert header == H.sources_template_header()


def test_preview_geometry_equals_export_geometry(app_client):
    """The transform the browser preview shows is the one the server renders (same mm model)."""
    h = H.new_designer(app_client, "geometry-parity")
    p = H.create_project(app_client, h, "几何一致性", ["梧桐"])
    H.generate(app_client, h, p["id"])
    pls = app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()
    pl = next(x for x in pls if x["slot"] == "C" and x["product"] == "tote-print")
    pl = app_client.patch(f"/api/v1/placements/{pl['id']}", json={"scaleX": 1.1, "offsetXMm": 3.0, "offsetYMm": -2.0, "version": pl["version"]}, headers=h).json()
    ex = H.export(app_client, h, p["id"], "proof", include_proof=False)
    item = next(i for i in ex["items"] if i["slot"] == "C" and i["product"] == "tote-print")
    assert item["transform"]["placed_mm"] == pytest.approx(pl["geometry"])
    assert item["effectivePpi"] == pytest.approx(pl["geometry"]["effective_ppi"], abs=0.1)


def test_ai_path_labels_pdfs_and_source_table(app_client):
    h = H.new_designer(app_client, "ai-path")
    p = H.create_project(app_client, h, "AI标识路径", ["红砖"])
    rev, job = H.generate(app_client, h, p["id"], provider="test-stub")
    assert job["status"] == "succeeded"
    assert all(d["activeVersion"]["aiGenerated"] and d["activeVersion"]["provider"] == "test-stub" for d in rev["designs"])
    srcs = app_client.get(f"/api/v1/projects/{p['id']}/sources", headers=h).json()
    assert {s["kind"] for s in srcs} == {"ai_generated"} and all(s["aiLabel"] == "AI 生成" and s["aiLabelPosition"] for s in srcs)
    H.approve_reviews(app_client, h, p["id"])
    ex = H.export(app_client, h, p["id"], "production")
    res = _check_package(app_client, h, ex, ai=True)
    for r in res["src_rows"]:
        assert r["AI标识"].startswith("AI 生成（"), r["AI标识"]
    for (slot, product), x in res["pdfs"].items():
        assert x["manifest"]["aiLabel"].startswith("AI 生成｜"), x["manifest"]
        assert "ai_generated=yes" in x["facts"]["keywords"]


# ------------------------------------------------------------------ robustness scenarios

def test_unseen_theme_end_to_end(app_client):
    """A Jiang'an theme never used in development (not in briefs.json / cases.json / blind set)."""
    h = H.new_designer(app_client, "unseen")
    p = H.create_project(app_client, h, "鄱阳街", ["八七会址", "红砖", "拱窗"])
    rev, job = H.generate(app_client, h, p["id"])
    assert job["status"] == "succeeded"
    assert all("鄱阳街" in d["activeVersion"]["promptSummary"] for d in rev["designs"])
    pf = app_client.post(f"/api/v1/projects/{p['id']}/preflight", headers=h).json()
    for it in pf["items"]:
        by = {c["id"]: c["status"] for c in it["checks"]}
        assert by["resolution"] == by["bleed_fill"] == by["safe_zone"] == by["sources"] == "pass", (it["slot"], it["product"], by)
    H.approve_reviews(app_client, h, p["id"])
    _check_package(app_client, h, H.export(app_client, h, p["id"], "production"), ai=False)


def test_changed_spec_reflected_in_new_export(app_client, flow):
    h, pid = flow["h"], flow["project"]["id"]
    r = app_client.put(f"/api/v1/projects/{pid}/specs/postcard", json={"widthMm": 150, "heightMm": 105, "bleedMm": 2, "safeInsetMm": 5, "dpi": 300}, headers=h)
    assert r.status_code == 200, r.text
    try:
        pf = app_client.get(f"/api/v1/projects/{pid}/preflight", headers=h).json()
        assert pf["status"] == "ready", [(i["slot"], i["product"], [c for c in i["checks"] if c["blocking"]]) for i in pf["items"] if i["status"] != "ready"]
        ex = H.export(app_client, h, pid, "production")
        specs = {k: dict(widthMm=v["widthMm"], heightMm=v["heightMm"], bleedMm=v["bleedMm"], safeInsetMm=v["safeInsetMm"], dpi=v["dpi"]) for k, v in FIX.items()}
        specs["postcard"] = dict(widthMm=150, heightMm=105, bleedMm=2, safeInsetMm=5, dpi=300)
        res = _check_package(app_client, h, ex, ai=False, specs=specs)
        for slot in "ABC":
            f = res["pdfs"][(slot, "postcard")]["facts"]
            assert f["trim_size"] == pytest.approx((150, 105), abs=0.1) and f["bleed_size"] == pytest.approx((154, 109), abs=0.1)
            assert f["images"][0][0] >= H.min_px(154) and f["images"][0][1] >= H.min_px(109)
            # the other products keep the fixture sizes
            assert res["pdfs"][(slot, "magnet")]["facts"]["bleed_size"] == pytest.approx((66, 66), abs=0.1)
        assert all(m["specVersion"] == 2 for m in res["manifest"]["items"] if m["product"] == "postcard")
        # the earlier package is unchanged (old file still 154 x 106)
        first = next(i for i in flow["export"]["items"] if i["product"] == "postcard")
        old = H.download(app_client, first["fileUrl"])[0]
        assert H.sha256(old) == first["sha256"]
        assert H.pdf_facts(old)["bleed_size"] == pytest.approx((154, 106), abs=0.1)
    finally:
        cur = {s["product"]: s for s in app_client.get(f"/api/v1/projects/{pid}/specs", headers=h).json()}["postcard"]
        app_client.put(f"/api/v1/projects/{pid}/specs/postcard", json={"widthMm": 148, "heightMm": 100, "bleedMm": 3, "safeInsetMm": 5, "dpi": 300, "version": cur["version"]}, headers=h)


def test_pulled_source_blocks_production_export(app_client, flow):
    h, pid = flow["h"], flow["project"]["id"]
    srcs = app_client.get(f"/api/v1/projects/{pid}/sources", headers=h).json()
    target = next(s for s in srcs if s["kind"] == "procedural")
    r = app_client.patch(f"/api/v1/sources/{target['id']}", json={"evidence": "", "version": target["version"]}, headers=h)
    assert r.status_code == 200 and r.json()["complete"] is False and "生成任务或公有领域依据" in r.json()["missing"]
    try:
        err = H.assert_error(app_client.post(f"/api/v1/projects/{pid}/exports", json={"mode": "production"}, headers=h), 409, "EXPORT_BLOCKED")
        blocked = err["details"]["blocked"]
        assert len(blocked) == 3, "exactly the 3 products of the affected design are blocked"
        for b in blocked:
            src_prob = [pr for pr in b["problems"] if pr["id"] == "sources"]
            assert src_prob and target["code"] in src_prob[0]["detail"], b
        pf = app_client.get(f"/api/v1/projects/{pid}/preflight", headers=h).json()
        assert pf["status"] == "blocked" and pf["readyCount"] == 6
    finally:
        cur = next(s for s in app_client.get(f"/api/v1/projects/{pid}/sources", headers=h).json() if s["id"] == target["id"])
        rr = app_client.patch(f"/api/v1/sources/{target['id']}", json={"evidence": target["evidence"], "version": cur["version"]}, headers=h)
        assert rr.json()["complete"] is True
    assert app_client.get(f"/api/v1/projects/{pid}/preflight", headers=h).json()["status"] == "ready"


def test_upstream_timeout_then_successful_retry(app_client):
    h = H.new_designer(app_client, "timeout")
    p = H.create_project(app_client, h, "超时重试验收")
    rev, job = H.generate(app_client, h, p["id"], simulate="upstream_timeout_once")
    assert job["status"] == "succeeded" and job["attempts"] == 2
    ev = [e["event"] for e in job["log"]]
    assert "simulated_fault" in ev and "retry_scheduled" in ev
    assert [d["versionCount"] for d in rev["designs"]] == [1, 1, 1]
    assert len(app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()) == 9
