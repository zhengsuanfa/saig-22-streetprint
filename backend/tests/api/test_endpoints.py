"""API: normal + illegal input for each core endpoint (projects, specs, generations, designs, jobs, placements, preflight, exports)."""
from __future__ import annotations

import pytest

from app.services import geometry as G
from tests import helpers as H
from tests.helpers import assert_error


# ------------------------------------------------------------------ projects

@pytest.mark.parametrize(
    "body",
    [
        {"theme": "  "},
        {"theme": ""},
        {"theme": "巷"},
        {},
        {"theme": "老街", "motifs": ["这是一个超过十二个字的非常长的元素名字"]},
        {"theme": "老街", "motifs": [str(i) for i in range(9)]},
        {"theme": "老" * 61},
        {"theme": "老街", "preserveArchitecture": "maybe"},
    ],
)
def test_create_project_rejects_bad_input(app_client, designer, body):
    assert_error(app_client.post("/api/v1/projects", json=body, headers=designer), 422, "VALIDATION_ERROR")


def test_create_project_cleans_input_and_seeds_example_specs(app_client, designer):
    p = H.create_project(app_client, designer, "  江岸测试  ", ["红砖", " ", "红砖", "阳台"])
    assert p["theme"] == "江岸测试"
    assert p["motifs"] == ["红砖", "阳台"]
    specs = {s["product"]: s for s in p["specs"]}
    fx = H.print_spec()
    for pid, s in specs.items():
        assert s["origin"] == "example"
        assert [s["widthMm"], s["heightMm"], s["bleedMm"], s["safeInsetMm"], s["dpi"]] == [fx[pid][k] for k in ("widthMm", "heightMm", "bleedMm", "safeInsetMm", "dpi")]
        assert s["bleedSizeMm"] == fx[pid]["bleedSizeMm"] and s["rasterPx"] == fx[pid]["bleedRasterPx"]


def test_patch_project_optimistic_lock(app_client, designer):
    p = H.create_project(app_client, designer, "乐观锁测试")
    r = app_client.patch(f"/api/v1/projects/{p['id']}", json={"theme": "新主题名", "version": p["version"]}, headers=designer)
    assert r.status_code == 200 and r.json()["version"] == p["version"] + 1 and r.json()["theme"] == "新主题名"
    err = assert_error(app_client.patch(f"/api/v1/projects/{p['id']}", json={"theme": "再改", "version": p["version"]}, headers=designer), 409, "CONFLICT")
    assert err["details"]["currentVersion"] == p["version"] + 1
    assert_error(app_client.patch(f"/api/v1/projects/{p['id']}", json={"theme": " ", "version": p["version"] + 1}, headers=designer), 422)


# ------------------------------------------------------------------ specs

def _put(app_client, h, pid, product, **kw):
    body = {"widthMm": 148, "heightMm": 100, "bleedMm": 3, "safeInsetMm": 5, "dpi": 300}
    body.update(kw)
    return app_client.put(f"/api/v1/projects/{pid}/specs/{product}", json=body, headers=h)


@pytest.mark.parametrize(
    "kw,field",
    [({"widthMm": 0}, "width_mm"), ({"bleedMm": -3}, "bleed_mm"), ({"heightMm": -1}, "height_mm"), ({"safeInsetMm": 60}, "safe_inset_mm"), ({"dpi": 72}, "dpi")],
)
def test_invalid_spec_rejected_and_previous_kept(app_client, designer, kw, field):
    p = H.create_project(app_client, designer, "规格测试")
    before = {s["product"]: s for s in app_client.get(f"/api/v1/projects/{p['id']}/specs", headers=designer).json()}["postcard"]
    err = assert_error(_put(app_client, designer, p["id"], "postcard", **kw), 422, "INVALID_SPEC")
    assert err["details"]["field"] == field
    assert err["details"]["kept"]["widthMm"] == before["widthMm"] and err["details"]["kept"]["version"] == before["version"]
    after = {s["product"]: s for s in app_client.get(f"/api/v1/projects/{p['id']}/specs", headers=designer).json()}["postcard"]
    assert after == before


def test_spec_non_numeric_is_validation_error(app_client, designer):
    p = H.create_project(app_client, designer, "规格类型")
    assert_error(_put(app_client, designer, p["id"], "postcard", widthMm="wide"), 422, "VALIDATION_ERROR")
    assert_error(_put(app_client, designer, p["id"], "no-such-product"), 404, "NOT_FOUND")


def test_valid_spec_change_versioned_with_history_and_conflict(app_client, designer):
    p = H.create_project(app_client, designer, "规格版本")
    r = _put(app_client, designer, p["id"], "postcard", widthMm=150, heightMm=105, bleedMm=2, version=1)
    assert r.status_code == 200, r.text
    s = r.json()
    assert (s["widthMm"], s["heightMm"], s["bleedMm"], s["version"], s["origin"]) == (150, 105, 2, 2, "manual")
    assert s["bleedSizeMm"] == [154, 109] and s["rasterPx"] == [H.min_px(154), H.min_px(109)]
    hist = app_client.get(f"/api/v1/projects/{p['id']}/specs/postcard/versions", headers=designer).json()
    assert hist["history"][0]["data"]["width_mm"] == 148
    assert_error(_put(app_client, designer, p["id"], "postcard", version=1), 409, "CONFLICT")


def test_spec_import_is_all_or_nothing(app_client, designer):
    p = H.create_project(app_client, designer, "规格导入")
    bad = [{"id": "postcard", "widthMm": 150, "heightMm": 100, "bleedMm": 3}, {"id": "magnet", "widthMm": -60, "heightMm": 60, "bleedMm": 3}]
    err = assert_error(app_client.post(f"/api/v1/projects/{p['id']}/specs/import", json=bad, headers=designer), 422, "INVALID_SPEC")
    assert err["details"]["index"] == 1
    specs = {s["product"]: s for s in app_client.get(f"/api/v1/projects/{p['id']}/specs", headers=designer).json()}
    assert specs["postcard"]["widthMm"] == 148 and specs["postcard"]["version"] == 1
    assert_error(app_client.post(f"/api/v1/projects/{p['id']}/specs/import", json=[{"id": "mug", "widthMm": 10, "heightMm": 10, "bleedMm": 1}], headers=designer), 422, "INVALID_SPEC")
    assert_error(app_client.post(f"/api/v1/projects/{p['id']}/specs/import", json=[], headers=designer), 422, "INVALID_SPEC")
    fixture = [{k: v for k, v in s.items() if k in ("id", "label", "widthMm", "heightMm", "bleedMm", "safeInsetMm", "dpi")} for s in H.print_spec().values()]
    r = app_client.post(f"/api/v1/projects/{p['id']}/specs/import", json=fixture, headers=designer)
    assert r.status_code == 200 and all(s["origin"] == "imported" for s in r.json())


# ------------------------------------------------------------------ generations / jobs

def test_generation_records_provenance(app_client, owner_a, gen_project):
    rev = gen_project["revision"]
    assert rev["status"] == "ready" and len(rev["designs"]) == 3
    assert {d["styleKey"] for d in rev["designs"]} == {"woodcut", "cyanotype", "lattice"}
    for d in rev["designs"]:
        v = d["activeVersion"]
        assert v["status"] == "ready" and v["provider"] == "procedural" and not v["aiGenerated"]
        assert v["seed"] is not None and v["requestId"] and v["modelVersion"].startswith("streetprint-procedural/")
        assert gen_project["project"]["theme"] in v["promptSummary"] and v["generatedAt"]
        assert v["master"]["sha256"] and v["masterW"] >= 2906
        assert v["sourceCodes"], "each version must be linked to a source record"
    assert len({d["activeVersion"]["master"]["sha256"] for d in rev["designs"]}) == 3


def test_duplicate_generation_idempotency_cancel_retry(app_client, designer):
    p = H.create_project(app_client, designer, "重复提交测试")
    url = f"/api/v1/projects/{p['id']}/generations"
    r1 = app_client.post(url, json={"provider": "procedural"}, headers={**designer, "Idempotency-Key": "idem-key-1"})
    assert r1.status_code == 202
    job_id = r1.json()["job"]["id"]
    r2 = app_client.post(url, json={"provider": "procedural"}, headers={**designer, "Idempotency-Key": "idem-key-1"})
    assert r2.status_code == 202 and r2.json()["job"]["id"] == job_id and r2.json()["revision"]["id"] == r1.json()["revision"]["id"]
    err = assert_error(app_client.post(url, json={"provider": "procedural"}, headers=designer), 409, "DUPLICATE_SUBMISSION")
    assert err["details"]["jobId"] == job_id
    assert_error(app_client.post(f"/api/v1/jobs/{job_id}/retry", headers=designer), 409, "CONFLICT")
    c = app_client.post(f"/api/v1/jobs/{job_id}/cancel", headers=designer)
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    rev = app_client.get(f"/api/v1/revisions/{r1.json()['revision']['id']}", headers=designer).json()
    assert {d["activeVersion"]["status"] for d in rev["designs"]} == {"cancelled"}
    rt = app_client.post(f"/api/v1/jobs/{job_id}/retry", headers=designer)
    assert rt.status_code == 200 and rt.json()["status"] == "queued" and rt.json()["attempts"] == 0
    assert H.drive(job_id) == "succeeded"
    rev = app_client.get(f"/api/v1/revisions/{r1.json()['revision']['id']}", headers=designer).json()
    assert [d["versionCount"] for d in rev["designs"]] == [1, 1, 1], "retry must not duplicate versions"
    assert len(app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=designer).json()) == 9


def test_provider_validation(app_client, designer):
    p = H.create_project(app_client, designer, "生成服务测试")
    url = f"/api/v1/projects/{p['id']}/generations"
    err = assert_error(app_client.post(url, json={"provider": "saig"}, headers=designer), 409, "PROVIDER_NOT_CONFIGURED")
    assert set(err["details"]["env"]) == {"SAIG_BASE_URL", "SAIG_API_KEY", "SAIG_IMAGE_MODEL", "SAIG_MODEL"}
    assert_error(app_client.post(url, json={"provider": "midjourney"}, headers=designer), 422, "VALIDATION_ERROR")
    assert_error(app_client.post(url, json={"simulate": "meteor_strike"}, headers=designer), 422, "VALIDATION_ERROR")
    assert_error(app_client.post(url, json={"referenceSourceIds": ["src_not_mine"]}, headers=designer), 422, "VALIDATION_ERROR")
    # nothing was queued by the rejected calls
    assert app_client.get(f"/api/v1/projects/{p['id']}/revisions", headers=designer).json() == []


def test_lock_regenerate_switch_and_reopen(app_client, designer):
    p = H.create_project(app_client, designer, "锁定与历史", ["红砖"])
    rev, _ = H.generate(app_client, designer, p["id"])
    a = next(d for d in rev["designs"] if d["slot"] == "A")
    b = next(d for d in rev["designs"] if d["slot"] == "B")
    v1 = a["activeVersionId"]
    # lock A -> single-slot retry refused
    assert app_client.patch(f"/api/v1/designs/{a['id']}", json={"locked": True}, headers=designer).json()["locked"] is True
    assert_error(app_client.post(f"/api/v1/designs/{a['id']}/versions", json={}, headers=designer), 409, "LOCKED")
    # retry B alone -> v2, A untouched
    r = app_client.post(f"/api/v1/designs/{b['id']}/versions", json={}, headers=designer)
    assert r.status_code == 202
    assert r.json()["version"]["number"] == 2
    assert H.drive(r.json()["job"]["id"]) == "succeeded"
    vs = app_client.get(f"/api/v1/designs/{b['id']}/versions", headers=designer).json()
    assert [v["number"] for v in vs] == [2, 1] and vs[0]["seed"] != vs[1]["seed"]
    assert vs[0]["master"]["sha256"] != vs[1]["master"]["sha256"]
    bd = app_client.get(f"/api/v1/designs/{b['id']}", headers=designer).json()
    assert bd["activeVersionId"] == vs[0]["id"]
    # switch B back to v1 (history), placements follow the active version
    sw = app_client.patch(f"/api/v1/designs/{b['id']}", json={"activeVersionId": vs[1]["id"]}, headers=designer)
    assert sw.status_code == 200 and sw.json()["activeVersionId"] == vs[1]["id"]
    pls = app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=designer).json()
    assert len(pls) == 9 and {x["designVersionId"] for x in pls if x["slot"] == "B"} == {vs[1]["id"]}
    assert_error(app_client.patch(f"/api/v1/designs/{b['id']}", json={"activeVersionId": v1}, headers=designer), 422, "VALIDATION_ERROR")
    # re-open: a new revision keeps the locked A and regenerates B and C
    rev2, job2 = H.generate(app_client, designer, p["id"])
    assert job2["status"] == "succeeded" and rev2["number"] == 2
    a2 = next(d for d in rev2["designs"] if d["slot"] == "A")
    assert a2["locked"] and a2["activeVersion"]["master"]["sha256"] == a["activeVersion"]["master"]["sha256"]
    b2 = next(d for d in rev2["designs"] if d["slot"] == "B")
    assert b2["activeVersion"]["master"]["sha256"] not in {v["master"]["sha256"] for v in vs}
    revs = app_client.get(f"/api/v1/projects/{p['id']}/revisions", headers=designer).json()
    assert [x["number"] for x in revs] == [2, 1] and revs[0]["isActive"]
    # activate the old revision again
    act = app_client.post(f"/api/v1/revisions/{rev['id']}/activate", headers=designer)
    assert act.status_code == 200 and act.json()["isActive"] is True
    pls = app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=designer).json()
    assert len(pls) == 9 and {x["designId"] for x in pls} == {d["id"] for d in rev["designs"]}


def test_simulated_timeout_once_retries_inline(app_client, designer):
    p = H.create_project(app_client, designer, "超时演练")
    rev, job = H.generate(app_client, designer, p["id"], simulate="upstream_timeout_once")
    assert job["status"] == "succeeded" and job["attempts"] == 2
    events = [e["event"] for e in job["log"]]
    assert "simulated_fault" in events and "retry_scheduled" in events and events[-1] == "succeeded"
    retry = next(e for e in job["log"] if e["event"] == "retry_scheduled")
    assert retry["simulated"] is True and retry["delay_s"] == pytest.approx(2.0)
    assert [d["versionCount"] for d in rev["designs"]] == [1, 1, 1]


# ------------------------------------------------------------------ placements

def test_placements_nine_unique_and_transform_ops(app_client, owner_a, gen_project):
    pid = gen_project["project"]["id"]
    pls = app_client.get(f"/api/v1/projects/{pid}/placements", headers=owner_a).json()
    assert len(pls) == 9 and len({(x["slot"], x["product"]) for x in pls}) == 9
    pl = next(x for x in pls if x["slot"] == "A" and x["product"] == "postcard")
    assert pl["geometry"]["covers_bleed"] and not pl["canUndo"]
    url = f"/api/v1/placements/{pl['id']}"
    r = app_client.patch(url, json={"scaleX": 1.2, "version": pl["version"]}, headers=owner_a)
    assert r.status_code == 200
    x = r.json()
    assert x["scaleX"] == 1.2 and x["scaleY"] == 1.2 and x["lockRatio"] and x["canUndo"]
    spec = G.validate_spec({"product": "postcard", "label": "明信片", "width_mm": 148, "height_mm": 100, "bleed_mm": 3, "safe_inset_mm": 5, "dpi": 300})
    exp = G.place(spec, x["masterW"], x["masterH"], G.Transform(1.2, 1.2, 0, 0)).as_dict()
    assert x["geometry"] == pytest.approx(exp)
    x = app_client.patch(url, json={"offsetXMm": 4.5, "offsetYMm": -2, "version": x["version"]}, headers=owner_a).json()
    assert (x["offsetXMm"], x["offsetYMm"]) == (4.5, -2)
    x = app_client.patch(url, json={"center": True, "version": x["version"]}, headers=owner_a).json()
    assert (x["offsetXMm"], x["offsetYMm"]) == (0, 0)
    x = app_client.patch(url, json={"lockRatio": False, "scaleY": 1.0, "version": x["version"]}, headers=owner_a).json()
    assert (x["scaleX"], x["scaleY"], x["lockRatio"]) == (1.2, 1.0, False)
    x = app_client.post(f"{url}/undo", headers=owner_a).json()
    assert (x["scaleX"], x["scaleY"], x["lockRatio"]) == (1.2, 1.2, True)
    assert_error(app_client.patch(url, json={"scaleX": 10, "version": x["version"]}, headers=owner_a), 422, "INVALID_TRANSFORM")
    assert_error(app_client.patch(url, json={"scaleX": 1.1, "version": 1}, headers=owner_a), 409, "CONFLICT")
    x = app_client.post(f"{url}/reset", headers=owner_a).json()
    assert (x["scaleX"], x["scaleY"], x["offsetXMm"], x["offsetYMm"], x["lockRatio"]) == (1, 1, 0, 0, True)
    # persisted
    again = app_client.get(url, headers=owner_a).json()
    assert again["version"] == x["version"] and again["scaleX"] == 1


def test_nothing_to_undo(app_client, owner_a, gen_project):
    pls = app_client.get(f"/api/v1/projects/{gen_project['project']['id']}/placements", headers=owner_a).json()
    pl = next(x for x in pls if x["slot"] == "C" and x["product"] == "magnet")
    assert_error(app_client.post(f"/api/v1/placements/{pl['id']}/undo", headers=owner_a), 409, "NOTHING_TO_UNDO")


def test_single_item_proof_pdf(app_client, owner_a, gen_project):
    pls = app_client.get(f"/api/v1/projects/{gen_project['project']['id']}/placements", headers=owner_a).json()
    pl = next(x for x in pls if x["slot"] == "B" and x["product"] == "magnet")
    r = app_client.get(f"/api/v1/placements/{pl['id']}/proof", headers=owner_a)
    assert r.status_code == 200
    data, hdr = H.download(app_client, r.json()["url"])
    assert hdr["content-type"] == "application/pdf" and hdr["x-content-sha256"] == H.sha256(data)
    f = H.pdf_facts(data)
    assert f["trim_size"] == pytest.approx((60, 60), abs=0.1) and f["bleed_size"] == pytest.approx((66, 66), abs=0.1)
    assert "校验稿" in f["text"]


# ------------------------------------------------------------------ preflight / exports

def test_preflight_lists_nine_items_with_all_checks(app_client, owner_a, gen_project):
    pf = app_client.post(f"/api/v1/projects/{gen_project['project']['id']}/preflight", headers=owner_a).json()
    assert pf["total"] == 9 and pf["status"] == "blocked" and pf["readyCount"] == 0
    for it in pf["items"]:
        ids = [c["id"] for c in it["checks"]]
        assert ids == ["spec", "bleed", "design", "resolution", "bleed_fill", "safe_zone", "ratio", "sources", "ai_label", "architecture", "color"], ids
        arch = next(c for c in it["checks"] if c["id"] == "architecture")
        assert arch["status"] == "fail" and arch["blocking"]


def test_production_export_blocked_until_reviews(app_client, designer):
    p = H.create_project(app_client, designer, "出稿阻止测试")
    assert_error(app_client.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "production"}, headers=designer), 409, "INCOMPLETE_SET")
    H.generate(app_client, designer, p["id"])
    err = assert_error(app_client.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "production"}, headers=designer), 409, "EXPORT_BLOCKED")
    assert len(err["details"]["blocked"]) == 9
    assert all(any(pr["id"] == "architecture" for pr in b["problems"]) for b in err["details"]["blocked"])
    exports = app_client.get(f"/api/v1/projects/{p['id']}/exports", headers=designer).json()
    assert exports[0]["status"] == "blocked" and exports[0]["file"] is None
    assert_error(app_client.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "final"}, headers=designer), 422, "VALIDATION_ERROR")
    H.approve_reviews(app_client, designer, p["id"])
    pf = app_client.get(f"/api/v1/projects/{p['id']}/preflight", headers=designer).json()
    assert pf["status"] == "ready" and pf["readyCount"] == 9
    ex = H.export(app_client, designer, p["id"], "production", include_proof=False)
    assert ex["status"] == "ready" and len(ex["items"]) == 9 and ex["file"]["mime"] == "application/zip"


def test_review_input_validation(app_client, owner_a, gen_project):
    vid = gen_project["revision"]["designs"][0]["activeVersionId"]
    url = f"/api/v1/versions/{vid}/reviews"
    assert_error(app_client.post(url, json={"status": "approved", "reviewer": "x", "basis": "照片对照"}, headers=owner_a), 422)
    assert_error(app_client.post(url, json={"status": "approved", "reviewer": "复核人", "basis": "短"}, headers=owner_a), 422)
    assert_error(app_client.post(url, json={"status": "auto", "reviewer": "复核人", "basis": "照片对照立面"}, headers=owner_a), 422)


def test_export_duplicate_and_idempotency(app_client, designer):
    p = H.create_project(app_client, designer, "导出幂等")
    H.generate(app_client, designer, p["id"])
    url = f"/api/v1/projects/{p['id']}/exports"
    r1 = app_client.post(url, json={"mode": "proof", "includeProof": False}, headers={**designer, "Idempotency-Key": "exp-1"})
    r2 = app_client.post(url, json={"mode": "proof", "includeProof": False}, headers={**designer, "Idempotency-Key": "exp-1"})
    assert r1.status_code == r2.status_code == 202 and r1.json()["job"]["id"] == r2.json()["job"]["id"]
    assert_error(app_client.post(url, json={"mode": "proof"}, headers=designer), 409, "DUPLICATE_SUBMISSION")
    assert H.drive(r1.json()["job"]["id"]) == "succeeded"
    assert len(app_client.get(url, headers=designer).json()) == 1


def test_prompt_preview_and_custom_prompts_reach_generation(app_client, designer):
    """Prompts are editable: the preview shows the exact text the server would send; edited slots are stored with the
    revision, used by the AI provider (test stub records the prompt) and reused by single-slot regeneration."""
    from tests import helpers as H
    pv = app_client.post("/api/v1/prompt-preview", json={"theme": "江汉路", "motifs": ["钟楼"], "requirements": "",
                                                         "preserveArchitecture": True, "architectureConstraints": ""}, headers=designer)
    assert pv.status_code == 200, pv.text
    slots = pv.json()["slots"]
    assert set(slots) == {"A", "B", "C"} and all("江汉路" in s["body"] and "钟楼" in s["body"] for s in slots.values())
    assert "画面无文字" in slots["A"]["tail"] and slots["A"]["name"] and pv.json()["maxBody"] == 600
    H.assert_error(app_client.post("/api/v1/prompt-preview", json={"theme": "江汉路"}), 401)

    proj = H.create_project(app_client, designer, "江汉路", ["红砖"])
    pid = proj["id"]
    custom = "江汉关大楼，钟楼与花岗岩立柱，街角透视，朱砂木刻"
    H.assert_error(app_client.post(f"/api/v1/projects/{pid}/generations", json={"provider": "procedural", "prompts": {"A": custom}}, headers=designer), 422, "VALIDATION_ERROR")
    H.assert_error(app_client.post(f"/api/v1/projects/{pid}/generations", json={"provider": "test-stub", "prompts": {"A": "x" * 601}}, headers=designer), 422, "VALIDATION_ERROR")
    H.assert_error(app_client.post(f"/api/v1/projects/{pid}/generations", json={"provider": "test-stub", "prompts": {"D": custom}}, headers=designer), 422, "VALIDATION_ERROR")
    r = app_client.post(f"/api/v1/projects/{pid}/generations", json={"provider": "test-stub", "prompts": {"A": custom}}, headers=designer)
    assert r.status_code == 202, r.text
    H.drive(r.json()["job"]["id"])
    rev = app_client.get(f"/api/v1/revisions/{r.json()['revision']['id']}", headers=designer).json()
    assert rev["params"]["prompts"] == {"A": custom}
    by = {d["slot"]: d for d in rev["designs"]}
    assert by["A"]["activeVersion"]["promptSummary"].startswith(custom + "；") and "红砖" not in by["A"]["activeVersion"]["promptSummary"]
    assert "元素：红砖" in by["B"]["activeVersion"]["promptSummary"]
    rg = app_client.post(f"/api/v1/designs/{by['A']['id']}/versions", json={"provider": "test-stub"}, headers=designer)
    assert rg.status_code == 202, rg.text
    H.drive(rg.json()["job"]["id"])
    vs = app_client.get(f"/api/v1/designs/{by['A']['id']}/versions", headers=designer).json()
    assert vs[0]["number"] == 2 and vs[0]["promptSummary"].startswith(custom + "；")
