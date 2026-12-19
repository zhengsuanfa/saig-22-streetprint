"""Integration: real uvicorn API + real worker process + real SQLite DB.

Covers: generation through the queue, SIGKILL of the worker mid-job with lease recovery (exactly-once results),
simulated upstream timeouts with backoff/retry, manual retry after max attempts, and persistence across a restart.
"""
from __future__ import annotations

import hashlib
import sqlite3
import time

import pytest

from tests import helpers as H

pytestmark = pytest.mark.slow


def _session(c) -> dict:
    r = c.post("/api/v1/sessions", json={"label": "integration"})
    assert r.status_code == 201, r.text
    return H.auth(r.json()["token"])


def _project(c, h, theme: str) -> dict:
    r = c.post("/api/v1/projects", json={"theme": theme, "motifs": ["红砖", "阳台"], "preserveArchitecture": True}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _wait(c, h, job_id: str, statuses=H.TERMINAL, timeout: float = 90, poll: float = 0.2, cond=None) -> dict:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        r = c.get(f"/api/v1/jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in statuses and (cond is None or cond(last)):
            return last
        time.sleep(poll)
    raise AssertionError(f"job {job_id} not in {statuses} after {timeout}s: {last and (last['status'], last['attempts'], last['log'][-3:])}")


def _db(stack) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{stack.data_dir / 'streetprint.db'}?mode=ro", uri=True, timeout=30)


def test_generation_completes_through_real_worker(stack):
    stack.start_worker()
    try:
        with stack.client() as c:
            h = _session(c)
            p = _project(c, h, "集成生成测试")
            r = c.post(f"/api/v1/projects/{p['id']}/generations", json={"provider": "procedural"}, headers=h)
            assert r.status_code == 202, r.text
            job = _wait(c, h, r.json()["job"]["id"])
            assert job["status"] == "succeeded", job
            assert job["attempts"] == 1
            rev = c.get(f"/api/v1/revisions/{r.json()['revision']['id']}", headers=h).json()
            assert rev["status"] == "ready" and [d["activeVersion"]["status"] for d in rev["designs"]] == ["ready"] * 3
            assert len(c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()) == 9
            t0 = time.time()
            while time.time() - t0 < 10:
                rd = c.get("/api/v1/ready")
                if rd.status_code == 200:
                    break
                time.sleep(0.5)
            assert rd.status_code == 200 and rd.json()["checks"]["worker"]["ok"], rd.text
    finally:
        stack.kill_worker()


def test_sigkill_mid_generation_recovers_exactly_once(stack):
    w = stack.start_worker()
    with stack.client() as c:
        h = _session(c)
        p = _project(c, h, "集成崩溃生成")
        r = c.post(f"/api/v1/projects/{p['id']}/generations", json={"provider": "procedural"}, headers=h)
        assert r.status_code == 202
        job_id, rev_id = r.json()["job"]["id"], r.json()["revision"]["id"]
        _wait(c, h, job_id, statuses=("running", "succeeded"), poll=0.02, timeout=30)
        stack.kill_worker()  # SIGKILL: no cleanup, lease stays held by a dead process
        assert w.returncode == -9
        at_kill = c.get(f"/api/v1/jobs/{job_id}", headers=h).json()
        if at_kill["status"] == "succeeded":
            pytest.fail("generation finished before SIGKILL could land; crash path not exercised")
        assert at_kill["status"] == "running" and at_kill["attempts"] == 1
        rev = c.get(f"/api/v1/revisions/{rev_id}", headers=h).json()
        ready_at_kill = sum(1 for d in rev["designs"] if d["activeVersion"]["status"] == "ready")

        stack.start_worker()
        try:
            job = _wait(c, h, job_id, timeout=60)
        finally:
            stack.kill_worker()
        assert job["status"] == "succeeded", job
        events = [e["event"] for e in job["log"]]
        assert "recovered" in events, events
        assert job["attempts"] == 2
        rev = c.get(f"/api/v1/revisions/{rev_id}", headers=h).json()
        assert rev["status"] == "ready"
        assert [d["versionCount"] for d in rev["designs"]] == [1, 1, 1], f"duplicate versions after recovery (ready at kill: {ready_at_kill})"
        assert all(d["activeVersion"]["status"] == "ready" for d in rev["designs"])
        pls = c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()
        assert len(pls) == 9 and len({(x["slot"], x["product"]) for x in pls}) == 9
        srcs = c.get(f"/api/v1/projects/{p['id']}/sources?scope=all", headers=h).json()
        assert sorted(s["code"] for s in srcs) == ["GEN-001", "GEN-002", "GEN-003"], [s["code"] for s in srcs]
    with _db(stack) as con:
        n_pl = con.execute("select count(*) from placements where project_id=?", (p["id"],)).fetchone()[0]
        n_master = con.execute("select count(*) from files where project_id=? and kind='master'", (p["id"],)).fetchone()[0]
    assert n_pl == 9 and n_master == 3


def test_sigkill_mid_export_recovers_exactly_once(stack):
    stack.start_worker()
    with stack.client() as c:
        h = _session(c)
        p = _project(c, h, "集成崩溃导出")
        r = c.post(f"/api/v1/projects/{p['id']}/generations", json={}, headers=h)
        assert _wait(c, h, r.json()["job"]["id"])["status"] == "succeeded"
        H.approve_reviews(c, h, p["id"])
        r = c.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "production", "includeProof": True}, headers=h)
        assert r.status_code == 202, r.text
        job_id, ex_id = r.json()["job"]["id"], r.json()["export"]["id"]
        _wait(c, h, job_id, statuses=("running", "succeeded"), poll=0.02, timeout=30, cond=lambda j: j["status"] == "succeeded" or j["progress"] > 0)
        stack.kill_worker()
        at_kill = c.get(f"/api/v1/jobs/{job_id}", headers=h).json()
        if at_kill["status"] == "succeeded":
            pytest.fail("export finished before SIGKILL could land; crash path not exercised")
        assert at_kill["status"] == "running"
        stack.start_worker()
        try:
            job = _wait(c, h, job_id, timeout=90)
        finally:
            stack.kill_worker()
        assert job["status"] == "succeeded", job
        assert "recovered" in [e["event"] for e in job["log"]] and job["attempts"] == 2
        exports = c.get(f"/api/v1/projects/{p['id']}/exports", headers=h).json()
        assert [e["id"] for e in exports] == [ex_id] and exports[0]["status"] == "ready"
        ex = exports[0]
        assert len(ex["items"]) == 9 and len({i["itemId"] for i in ex["items"]}) == 9
        data, hdr = H.download(c, ex["file"]["url"])
        assert hashlib.sha256(data).hexdigest() == ex["file"]["sha256"] == hdr["x-content-sha256"]
        z, root = H.open_zip(data)
        prints = [n for n in z.namelist() if "/print/" in n and n.endswith(".pdf")]
        assert len(prints) == 9
    with _db(stack) as con:
        n_zip = con.execute("select count(*) from files where project_id=? and kind='export'", (p["id"],)).fetchone()[0]
        n_pdf = con.execute("select count(*) from files where project_id=? and kind='print_pdf'", (p["id"],)).fetchone()[0]
    assert (n_zip, n_pdf) == (1, 9), "recovered export must not register duplicate files"


def test_upstream_timeout_once_then_success(stack):
    stack.start_worker()
    try:
        with stack.client() as c:
            h = _session(c)
            p = _project(c, h, "集成超时一次")
            r = c.post(f"/api/v1/projects/{p['id']}/generations", json={"simulate": "upstream_timeout_once"}, headers=h)
            assert r.status_code == 202
            job = _wait(c, h, r.json()["job"]["id"], timeout=60)
            assert job["status"] == "succeeded" and job["attempts"] == 2, job
            events = [e["event"] for e in job["log"]]
            assert events.index("simulated_fault") < events.index("retry_scheduled") < events.index("succeeded")
            rs = next(e for e in job["log"] if e["event"] == "retry_scheduled")
            assert rs["code"] == "UPSTREAM_TIMEOUT" and rs["simulated"] is True and rs["delay_s"] == pytest.approx(2.0)
            rev = c.get(f"/api/v1/revisions/{r.json()['revision']['id']}", headers=h).json()
            assert [d["versionCount"] for d in rev["designs"]] == [1, 1, 1]
            assert len(c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()) == 9
    finally:
        stack.kill_worker()


def test_upstream_timeout_always_fails_then_manual_retry(stack):
    stack.start_worker()
    try:
        with stack.client() as c:
            h = _session(c)
            p = _project(c, h, "集成持续超时")
            r = c.post(f"/api/v1/projects/{p['id']}/generations", json={"simulate": "upstream_timeout_always"}, headers=h)
            job_id, rev_id = r.json()["job"]["id"], r.json()["revision"]["id"]
            job = _wait(c, h, job_id, timeout=60)
            assert job["status"] == "failed" and job["attempts"] == job["maxAttempts"] == 3, job
            assert [e["event"] for e in job["log"]].count("retry_scheduled") == 2
            assert job["error"]["code"] == "UPSTREAM_TIMEOUT"
            rev = c.get(f"/api/v1/revisions/{rev_id}", headers=h).json()
            assert rev["status"] == "failed"
            assert {d["activeVersion"]["status"] for d in rev["designs"]} == {"failed"}
            assert c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json() == []
            H.assert_error(c.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "proof"}, headers=h), 409, "INCOMPLETE_SET")
            rt = c.post(f"/api/v1/jobs/{job_id}/retry", headers=h)
            assert rt.status_code == 200 and rt.json()["status"] == "queued" and rt.json()["attempts"] == 0
            assert "manual_retry" in [e["event"] for e in rt.json()["log"]]
            rev = c.get(f"/api/v1/revisions/{rev_id}", headers=h).json()
            assert {d["activeVersion"]["status"] for d in rev["designs"]} <= {"pending", "failed"}
            # stop the drill: cancel the re-queued job (cooperative if the worker already picked it up)
            c.post(f"/api/v1/jobs/{job_id}/cancel", headers=h)
            job = _wait(c, h, job_id, timeout=30)
            assert job["status"] in ("cancelled", "failed")
    finally:
        stack.kill_worker()


def test_data_and_files_survive_restart(stack):
    stack.start_worker()
    with stack.client() as c:
        h = _session(c)
        p = _project(c, h, "集成重启持久化")
        r = c.post(f"/api/v1/projects/{p['id']}/generations", json={}, headers=h)
        gen_job = _wait(c, h, r.json()["job"]["id"])
        assert gen_job["status"] == "succeeded"
        r = c.post(f"/api/v1/projects/{p['id']}/exports", json={"mode": "proof", "includeProof": False}, headers=h)
        exp_job = _wait(c, h, r.json()["job"]["id"])
        assert exp_job["status"] == "succeeded"
        ex = c.get(f"/api/v1/exports/{r.json()['export']['id']}", headers=h).json()
        zip_before, _ = H.download(c, ex["file"]["url"])
        signed_before = ex["file"]["url"]
        rev = c.get(f"/api/v1/revisions/{gen_job['result']['revision_id']}", headers=h).json()
        masters_before = {d["slot"]: d["activeVersion"]["master"]["sha256"] for d in rev["designs"]}
    stack.kill_worker()
    stack.stop_api()
    stack.start_api()
    with stack.client() as c:
        assert c.get(f"/api/v1/projects/{p['id']}", headers=h).status_code == 200, "session token must survive restart"
        assert c.get(f"/api/v1/jobs/{gen_job['id']}", headers=h).json()["status"] == "succeeded"
        ex2 = c.get(f"/api/v1/exports/{ex['id']}", headers=h).json()
        assert ex2["status"] == "ready" and ex2["file"]["sha256"] == ex["file"]["sha256"]
        zip_after, hdr = H.download(c, ex2["file"]["url"])
        assert zip_after == zip_before and hdr["x-content-sha256"] == hashlib.sha256(zip_before).hexdigest()
        again, _ = H.download(c, signed_before)  # links issued before the restart still verify
        assert again == zip_before
        rev = c.get(f"/api/v1/revisions/{gen_job['result']['revision_id']}", headers=h).json()
        for d in rev["designs"]:
            m, mh = H.download(c, d["activeVersion"]["master"]["url"])
            assert hashlib.sha256(m).hexdigest() == masters_before[d["slot"]] == mh["x-content-sha256"]
        assert len(c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()) == 9


# ------------------------------------------------------------------ concurrency against the real server (thread pool)

def _burst(stack, n: int, fn):
    import threading

    barrier = threading.Barrier(n)
    out = [None] * n

    def go(i):
        with stack.client() as c:
            barrier.wait()
            out[i] = fn(c)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    return out


def test_concurrent_duplicate_generation_only_one_accepted(stack):
    with stack.client() as c:
        h = _session(c)
        p = _project(c, h, "并发重复生成")
    res = _burst(stack, 6, lambda c: c.post(f"/api/v1/projects/{p['id']}/generations", json={}, headers=h))
    codes = sorted(r.status_code for r in res)
    assert 500 not in codes, [r.text for r in res if r.status_code == 500]
    assert codes.count(202) == 1, f"exactly one generation may be accepted, got {codes}"
    assert all(r.json()["error"]["code"] == "DUPLICATE_SUBMISSION" for r in res if r.status_code == 409)
    with stack.client() as c:
        revs = c.get(f"/api/v1/projects/{p['id']}/revisions", headers=h).json()
        assert len(revs) == 1, f"{len(revs)} revisions created by one burst"
        for r in res:
            if r.status_code == 202:
                c.post(f"/api/v1/jobs/{r.json()['job']['id']}/cancel", headers=h)


def test_concurrent_same_idempotency_key_single_job(stack):
    with stack.client() as c:
        h = _session(c)
        p = _project(c, h, "并发幂等键")
    res = _burst(stack, 6, lambda c: c.post(f"/api/v1/projects/{p['id']}/generations", json={}, headers={**h, "Idempotency-Key": "burst-key-1"}))
    codes = [r.status_code for r in res]
    assert 500 not in codes, [r.text[:200] for r in res if r.status_code == 500]
    job_ids = {r.json()["job"]["id"] for r in res if r.status_code == 202}
    assert len(job_ids) == 1, f"same Idempotency-Key produced {len(job_ids)} jobs; codes={codes}"
    with stack.client() as c:
        assert len(c.get(f"/api/v1/projects/{p['id']}/revisions", headers=h).json()) == 1
        c.post(f"/api/v1/jobs/{job_ids.pop()}/cancel", headers=h)


def test_concurrent_placement_patch_optimistic_lock(stack):
    stack.start_worker()
    try:
        with stack.client() as c:
            h = _session(c)
            p = _project(c, h, "并发乐观锁")
            r = c.post(f"/api/v1/projects/{p['id']}/generations", json={}, headers=h)
            assert _wait(c, h, r.json()["job"]["id"])["status"] == "succeeded"
            pl = c.get(f"/api/v1/projects/{p['id']}/placements", headers=h).json()[0]
    finally:
        stack.kill_worker()
    scales = iter([1.05, 1.1, 1.15, 1.2, 1.25, 1.3])
    import threading

    lock = threading.Lock()

    def patch(c):
        with lock:
            s = next(scales)
        return c.patch(f"/api/v1/placements/{pl['id']}", json={"scaleX": s, "version": pl["version"]}, headers=h)

    res = _burst(stack, 6, patch)
    codes = sorted(r.status_code for r in res)
    assert 500 not in codes
    assert codes.count(200) == 1, f"optimistic lock let {codes.count(200)} writers through with the same version: {codes}"
    with stack.client() as c:
        final = c.get(f"/api/v1/placements/{pl['id']}", headers=h).json()
    assert final["version"] == pl["version"] + 1
