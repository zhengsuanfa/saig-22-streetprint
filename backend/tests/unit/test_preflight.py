"""Unit: preflight rules on real generated data (each rule toggled in an uncommitted session, then rolled back)."""
from __future__ import annotations

import pytest

from app.db import SessionLocal
from app.models import ArchitectureReview, Project, Source, new_id, now
from app.services.generation import current_items
from app.services.preflight import evaluate
from app.services.sources import sources_for_version
from tests import helpers as H


@pytest.fixture(scope="module")
def projects(app_client):
    h = H.new_designer(app_client, "preflight-unit")
    proc = H.create_project(app_client, h, "预检单元老街", ["红砖", "阳台"])
    H.generate(app_client, h, proc["id"])
    stub = H.create_project(app_client, h, "预检单元AI", ["梧桐"])
    H.generate(app_client, h, stub["id"], provider="test-stub")
    return {"procedural": proc["id"], "stub": stub["id"]}


def _item(db, pid, slot, product):
    proj = db.get(Project, pid)
    it = next(i for i in current_items(db, proj) if i["design"].slot == slot and i["spec"].product == product)
    return proj, it


def _check(db, proj, it, cid):
    status, checks, _, _ = evaluate(db, proj, it["placement"], it["spec"], it["version"], it["design"])
    c = next(c for c in checks if c["id"] == cid)
    return status, c, checks


def test_default_all_geometry_checks_pass(projects):
    with SessionLocal() as db:
        proj = db.get(Project, projects["procedural"])
        items = current_items(db, proj)
        assert len(items) == 9
        for it in items:
            status, checks, _, _ = evaluate(db, proj, it["placement"], it["spec"], it["version"], it["design"])
            by = {c["id"]: c for c in checks}
            for cid in ("spec", "bleed", "design", "resolution", "bleed_fill", "safe_zone", "ratio", "sources"):
                assert by[cid]["status"] == "pass", (it["design"].slot, it["spec"].product, by[cid])
            assert by["ai_label"]["status"] == "na"
            assert by["architecture"]["status"] == "fail", "fresh generation must wait for human review"
            assert status == "blocked"
            assert by["color"]["status"] == "warn" and not by["color"]["blocking"]


def test_resolution_fails_when_upscaled(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "tote-print")
        it["placement"].scale_x = it["placement"].scale_y = 1.3
        _, c, _ = _check(db, proj, it, "resolution")
        assert c["status"] == "fail" and c["blocking"] and c["value"] < 300
        db.rollback()


def test_bleed_fill_fails_at_scale_08(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "B", "postcard")
        it["placement"].scale_x = it["placement"].scale_y = 0.8
        status, c, _ = _check(db, proj, it, "bleed_fill")
        assert c["status"] == "fail" and c["blocking"] and status == "blocked"
        db.rollback()


def test_safe_zone_fails_with_large_offset(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "postcard")
        it["placement"].offset_x_mm = 60.0
        _, c, _ = _check(db, proj, it, "safe_zone")
        assert c["status"] == "fail" and c["blocking"], c
        db.rollback()


def test_ratio_fails_when_stretched_with_preserve_architecture(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "magnet")
        assert proj.preserve_architecture
        it["placement"].scale_x, it["placement"].scale_y = 1.2, 1.0
        _, c, _ = _check(db, proj, it, "ratio")
        assert c["status"] == "fail" and c["blocking"]
        proj.preserve_architecture = False
        _, c2, _ = _check(db, proj, it, "ratio")
        assert c2["status"] == "warn" and not c2["blocking"]
        db.rollback()


def test_sources_fail_after_clearing_evidence(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "C", "postcard")
        src = sources_for_version(db, it["version"].id)[0]
        src.evidence = ""
        db.flush()
        _, c, _ = _check(db, proj, it, "sources")
        assert c["status"] == "fail" and c["blocking"] and src.code in c["detail"]
        db.rollback()


def test_sources_fail_when_hash_does_not_match_file(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "C", "magnet")
        src = sources_for_version(db, it["version"].id)[0]
        src.sha256 = "0" * 64
        db.flush()
        _, c, _ = _check(db, proj, it, "sources")
        assert c["status"] == "fail" and "哈希" in c["detail"]
        db.rollback()


def test_architecture_pending_then_approved(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "B", "magnet")
        _, c, _ = _check(db, proj, it, "architecture")
        assert c["status"] == "fail" and c["blocking"]
        db.add(ArchitectureReview(id=new_id("rv"), design_version_id=it["version"].id, status="approved", reviewer="单元复核", basis="自拍照片对照", notes="", reviewed_at=now(), created_at=now()))
        db.flush()
        status, c2, checks = _check(db, proj, it, "architecture")
        assert c2["status"] == "pass", c2
        assert status == "ready", [x for x in checks if x["blocking"]]
        db.rollback()


def test_architecture_rejected_blocks(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "postcard")
        db.add(ArchitectureReview(id=new_id("rv"), design_version_id=it["version"].id, status="rejected", reviewer="单元复核", basis="对照档案照片", notes="阳台形制不符", reviewed_at=now(), created_at=now()))
        db.flush()
        _, c, _ = _check(db, proj, it, "architecture")
        assert c["status"] == "fail" and "不符" in c["detail"]
        db.rollback()


def test_ai_label_na_for_procedural_pass_for_ai(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "postcard")
        _, c, _ = _check(db, proj, it, "ai_label")
        assert c["status"] == "na" and not c["blocking"]
        proj2, it2 = _item(db, projects["stub"], "A", "postcard")
        assert it2["version"].ai_generated
        _, c2, _ = _check(db, proj2, it2, "ai_label")
        assert c2["status"] == "pass" and "AI 生成" in c2["detail"]
        # removing the AI label text from the evidence blocks it
        src = next(s for s in sources_for_version(db, it2["version"].id) if s.kind == "ai_generated")
        src.ai_label = ""
        db.flush()
        _, c3, _ = _check(db, proj2, it2, "ai_label")
        assert c3["status"] == "fail" and c3["blocking"]
        db.rollback()


def test_zero_bleed_spec_blocks(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "magnet")
        it["spec"].bleed_mm = 0
        status, c, _ = _check(db, proj, it, "bleed")
        assert c["status"] == "fail" and status == "blocked"
        db.rollback()


def test_invalid_stored_spec_blocks_before_geometry(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "A", "magnet")
        it["spec"].width_mm = 0
        status, c, checks = _check(db, proj, it, "spec")
        assert c["status"] == "fail" and status == "blocked" and len(checks) == 1
        db.rollback()


def test_source_kind_outside_whitelist_blocks(projects):
    with SessionLocal() as db:
        proj, it = _item(db, projects["procedural"], "B", "tote-print")
        src = sources_for_version(db, it["version"].id)[0]
        src.kind = "web_found"
        db.flush()
        _, c, _ = _check(db, proj, it, "sources")
        assert c["status"] == "fail"
        db.rollback()
