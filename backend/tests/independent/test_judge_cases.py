"""All 8 judge cases (docs/fixtures/cases.json) executed through POST /api/v1/judge/runs in an isolated demo session.

Expected verdicts are written here from the case texts, independently of the app's scorer:
22-01 needs a human look at architecture → 'manual'; 22-02..22-07 fully automatable → 'pass';
22-08 is 'blocked' until the architecture reviews are recorded, then 'pass'.
"""
from __future__ import annotations

import csv
import io
import json

import pytest

from tests import helpers as H

pytestmark = pytest.mark.slow

EXPECTED = {"22-01": "manual", "22-02": "pass", "22-03": "pass", "22-04": "pass", "22-05": "pass", "22-06": "pass", "22-07": "pass", "22-08": "blocked"}


def _run(client, h, case_id: str) -> dict:
    r = client.post("/api/v1/judge/runs", json={"caseId": case_id}, headers=h)
    assert r.status_code == 202, r.text
    run = r.json()
    assert run["status"] == "queued" and run["job"]["kind"] == "judge_run"
    assert H.drive(run["job"]["id"], timeout=300) == "succeeded"
    out = client.get(f"/api/v1/judge/runs/{run['id']}", headers=h)
    assert out.status_code == 200
    return out.json()


def _failed_checks(run: dict):
    return [c for c in (run.get("actual") or {}).get("_checks", []) if not c["ok"]] or (run.get("actual") or {}).get("error")


@pytest.fixture(scope="module")
def demo(app_client):
    h, d = H.new_demo(app_client)
    return {"h": h, **d}


@pytest.fixture(scope="module")
def runs(app_client, demo):
    return {cid: _run(app_client, demo["h"], cid) for cid in sorted(EXPECTED)}


def test_all_eight_cases_verdicts(runs):
    got = {cid: r["verdict"] for cid, r in runs.items()}
    mismatched = {cid: {"expected": EXPECTED[cid], "got": got[cid], "basis": runs[cid]["basis"], "failed": _failed_checks(runs[cid])}
                  for cid in EXPECTED if got[cid] != EXPECTED[cid]}
    assert not mismatched, json.dumps(mismatched, ensure_ascii=False, default=str, indent=1)[:4000]


def test_runs_record_raw_facts_steps_and_timing(runs):
    for cid, r in runs.items():
        assert r["status"] == "done" and r["finishedAt"] and r["durationMs"] >= 0, cid
        assert r["input"] and r["expected"], cid
        assert r["steps"], f"{cid}: no recorded API steps"
        for s in r["steps"]:
            assert s["requestId"] and s["status"] and "ms" in s, s
            assert "sig=" not in s["path"] or "sig=***" in s["path"], "signatures must be redacted"
        assert r["environment"]["env"] == "test"
        blob = json.dumps(r, ensure_ascii=False)
        assert "Bearer " not in blob


def test_size_cases_use_independent_parser_and_fixture_sizes(runs):
    for cid, product in (("22-03", "postcard"), ("22-04", "tote-print"), ("22-05", "magnet")):
        a = runs[cid]["actual"]
        assert a.get("parser", "").startswith("pypdf"), a
        fx = H.print_spec()[product]
        assert len(a["pdfs"]) == 3
        for p in a["pdfs"]:
            assert p["bleedMm"] == pytest.approx(fx["bleedSizeMm"], abs=0.1)
            assert p["imagesPx"][0][0] >= fx["bleedRasterPx"][0] and p["imagesPx"][0][1] >= fx["bleedRasterPx"][1]
        assert runs[cid]["artifacts"], cid


def test_package_case_passes_after_reviews(app_client, demo, runs):
    h = demo["h"]
    blocked = runs["22-08"]
    assert blocked["verdict"] == "blocked"
    probs = {p["id"] for b in blocked["actual"]["blockedItems"] for p in b["problems"]}
    assert "architecture" in probs
    cur = app_client.get("/api/v1/demo-sessions/current", headers=h).json()
    H.approve_reviews(app_client, h, cur["primaryProjectId"], reviewer="评委复核")
    again = _run(app_client, h, "22-08")
    assert again["verdict"] == "pass", (again["basis"], _failed_checks(again))
    a = again["actual"]
    assert a["printCount"] == 9 and a["uniqueHashes"] == 9 and not a["checksumMismatches"] and a["headerSha256"] == a["zipSha256"]


def test_manual_verdict_report_and_exports(app_client, demo, runs):
    h = demo["h"]
    rid = runs["22-01"]["id"]
    from tests.helpers import assert_error

    assert_error(app_client.post(f"/api/v1/judge/runs/{rid}/manual", json={"verdict": "pass", "reviewer": "x"}, headers=h), 422)
    r = app_client.post(f"/api/v1/judge/runs/{rid}/manual", json={"verdict": "pass", "reviewer": "评委甲", "note": "对照自拍照片，阳台与红砖未改变"}, headers=h)
    assert r.status_code == 200 and r.json()["manual"]["verdict"] == "pass" and r.json()["verdict"] == "manual", "auto verdict must stay separate"
    rep = app_client.get("/api/v1/judge/report?format=json", headers=h)
    assert rep.status_code == 200
    body = rep.json()
    assert "不是老师打分" in body["report"]["notice"]
    rows = {x["caseId"]: x for x in body["rows"]}
    assert set(EXPECTED) <= set(rows)
    assert rows["22-01"]["autoVerdict"] == "待人工复核" and rows["22-01"]["finalVerdict"] == "通过" and rows["22-01"]["reviewer"] == "评委甲"
    for cid in EXPECTED:
        assert rows[cid]["runId"] and rows[cid]["env"] == "test" and rows[cid]["realOrSandbox"]
    c = app_client.get("/api/v1/judge/report?format=csv", headers=h)
    assert c.status_code == 200 and "attachment" in c.headers["content-disposition"]
    lines = list(csv.reader(io.StringIO(c.content.decode("utf-8-sig"))))
    assert "不是老师打分" in lines[0][0] and lines[1][0] == "caseId" and len(lines) >= 2 + 8
    ht = app_client.get("/api/v1/judge/report?format=html", headers=h)
    assert ht.status_code == 200 and "text/html" in ht.headers["content-type"] and "22-08" in ht.text
    assert_error(app_client.get("/api/v1/judge/report?format=xml", headers=h), 422)


def test_import_blind_brief_and_run_it(app_client, demo):
    h = demo["h"]
    r = app_client.post("/api/v1/judge/import", json={"kind": "briefs", "data": [{"theme": "  "}, {"theme": "球场街", "motifs": ["红砖", "里分"]}]}, headers=h)
    assert r.status_code == 200
    made = r.json()["cases"]
    assert made[0].get("skipped") is True
    cid = made[1]["id"]
    assert cid.startswith("X-")
    assert any(c["id"] == cid and c["custom"] for c in app_client.get("/api/v1/judge/cases", headers=h).json())
    run = _run(app_client, h, cid)
    assert run["verdict"] == "manual", (run["basis"], _failed_checks(run))
    assert all("球场街" in d["promptSummary"] for d in run["actual"]["designs"])
    from tests.helpers import assert_error

    assert_error(app_client.post("/api/v1/judge/import", json={"kind": "print-spec", "data": [{"id": "postcard", "widthMm": 0, "heightMm": 100, "bleedMm": 3}]}, headers=h), 422, "INVALID_SPEC")
    assert_error(app_client.post("/api/v1/judge/import", json={"kind": "nonsense", "data": [1]}, headers=h), 422)
    assert_error(app_client.post("/api/v1/judge/runs", json={"caseId": "99-99"}, headers=h), 404)


def test_batch_queues_once(app_client):
    h, d = H.new_demo(app_client)
    r = app_client.post("/api/v1/judge/runs/batch", headers=h)
    assert r.status_code == 202
    runs = r.json()
    assert sorted(x["caseId"] for x in runs) == sorted(EXPECTED)
    assert app_client.post("/api/v1/judge/runs/batch", headers=h).json() == [], "active runs must not be queued twice"
    from tests.helpers import assert_error

    assert_error(app_client.post("/api/v1/judge/runs", json={"caseId": "22-03"}, headers=h), 409, "DUPLICATE_SUBMISSION")
    for x in runs:
        assert app_client.post(f"/api/v1/jobs/{x['job']['id']}/cancel", headers=h).json()["status"] == "cancelled"


def test_ai_judge_run_uses_brief_and_degrades_with_a_label(app_client, monkeypatch, tmp_path):
    """Judge demo calls real AI by default: case 22-01 splits the theme with /ai/brief and generates with no provider (SAIG
    here, a local fake gateway). When the AI generation fails, the case is re-run once with the procedural generator and
    both the run and the verdict say so; it is never shown as an AI result."""
    import httpx

    from app.config import settings
    from app.services import saig

    monkeypatch.setattr(settings, "allow_judge_ai", True)
    monkeypatch.setattr(settings, "saig_base_url", "http://127.0.0.1:7227/v1")
    monkeypatch.setattr(settings, "saig_api_key", "sk-test-judge-fake-0123456789")
    monkeypatch.setattr(settings, "saig_rate_per_min", 100)
    monkeypatch.setattr(settings, "volc_api_key", "")
    monkeypatch.setattr(saig, "_status_path", lambda: tmp_path / "saig_status.json")
    saig.gate.reset()
    good = '{"motifs":["蒸汽客轮","汉口码头","民国招贴"],"styleNotes":{"A":"轮船侧影木刻","B":"侧舷蓝晒线稿","C":"舷窗四方连续"},"cautions":[]}'

    def transport(method, url, body, timeout):
        if url.endswith("/chat/completions"):
            return httpx.Response(200, json={"id": "c1", "model": "qwen4-max", "choices": [{"message": {"content": good}}]}, request=httpx.Request(method, url))
        return httpx.Response(401, json={"error": {"message": "bad key"}}, request=httpx.Request(method, url))  # image refused: no retry

    saig.set_transport(transport)
    try:
        h, _ = H.new_demo(app_client)
        run = _run(app_client, h, "22-01")
    finally:
        saig.set_transport(None)
    g = run["actual"]["generation"]
    assert g["motifs"] == ["蒸汽客轮", "汉口码头", "民国招贴"] and g["motifsFrom"].startswith("AI 拆解")
    assert g["degraded"] and "已降级为程序生成" in g["degraded"]
    assert all(d["provider"] == "procedural" and not d["aiGenerated"] for d in run["actual"]["designs"])
    assert run["verdict"] == "manual" and "已降级为程序生成" in run["basis"]
    assert any(c["name"] == "生成方式" and "降级" in c["detail"] for c in run["actual"]["_checks"])
    assert run["environment"]["provider"] == "saig"
