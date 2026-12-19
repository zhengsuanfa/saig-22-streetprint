"""API: authentication, ownership isolation, roles, uploads, signed file URLs, rate limits, demo isolation."""
from __future__ import annotations

import hashlib
import io
import time

import pytest
from PIL import Image

from tests import helpers as H
from tests.helpers import assert_error


def _png(w=128, h=96, color=(180, 90, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _upload(client, h, pid, data: bytes, name="photo.png", kind="own_photo", **form):
    fields = {"kind": kind, "title": "自拍街角", "authorOrTool": "测试者本人", "license": "自有拍摄，本人授权", "evidence": "2026-11-02 现场自拍，原片 IMG_2212.HEIC", "purpose": "reference"}
    fields.update(form)
    return client.post(f"/api/v1/projects/{pid}/sources", data=fields, files={"file": (name, data, "image/png")}, headers=h)


# ------------------------------------------------------------------ authentication

def test_requires_token(app_client):
    assert_error(app_client.get("/api/v1/projects"), 401, "UNAUTHENTICATED")
    assert_error(app_client.post("/api/v1/projects", json={"theme": "老街"}), 401, "UNAUTHENTICATED")
    assert_error(app_client.get("/api/v1/projects", headers={"Authorization": "Bearer sp_forged_token_value"}), 401, "UNAUTHENTICATED")
    assert_error(app_client.get("/api/v1/projects", headers={"Authorization": "Basic abc"}), 401, "UNAUTHENTICATED")


def test_me_reports_role(app_client, designer):
    me = app_client.get("/api/v1/me", headers=designer).json()
    assert me["role"] == "designer" and me["isDemo"] is False


# ------------------------------------------------------------------ ownership isolation

@pytest.fixture(scope="module")
def a_world(app_client, owner_a):
    """Owner A's project with generation, an upload, and a finished proof export."""
    p = H.create_project(app_client, owner_a, "归属隔离测试", ["红砖"])
    rev, job = H.generate(app_client, owner_a, p["id"])
    up = _upload(app_client, owner_a, p["id"], _png())
    assert up.status_code == 201, up.text
    ex = H.export(app_client, owner_a, p["id"], "proof", include_proof=False)
    pls = app_client.get(f"/api/v1/projects/{p['id']}/placements", headers=owner_a).json()
    return {"project": p, "revision": rev, "job": job, "upload": up.json(), "export": ex, "placement": pls[0]}


def test_other_owner_gets_404_everywhere(app_client, owner_a, owner_b, a_world):
    p, rev, job, up, ex, pl = (a_world[k] for k in ("project", "revision", "job", "upload", "export", "placement"))
    d = rev["designs"][0]
    vid = d["activeVersionId"]
    pid = p["id"]
    reads = [
        f"/api/v1/projects/{pid}", f"/api/v1/projects/{pid}/placements", f"/api/v1/projects/{pid}/sources", f"/api/v1/projects/{pid}/sources.csv",
        f"/api/v1/projects/{pid}/preflight", f"/api/v1/projects/{pid}/exports", f"/api/v1/projects/{pid}/specs", f"/api/v1/projects/{pid}/revisions",
        f"/api/v1/revisions/{rev['id']}", f"/api/v1/designs/{d['id']}", f"/api/v1/designs/{d['id']}/versions", f"/api/v1/jobs/{job['id']}",
        f"/api/v1/placements/{pl['id']}", f"/api/v1/placements/{pl['id']}/proof", f"/api/v1/exports/{ex['id']}",
        f"/api/v1/files/{ex['file']['id']}", f"/api/v1/files/{up['file']['id']}",
    ]
    for url in reads:
        assert_error(app_client.get(url, headers=owner_b), 404, "NOT_FOUND")
    writes = [
        ("PATCH", f"/api/v1/projects/{pid}", {"theme": "被改了", "version": 1}),
        ("POST", f"/api/v1/projects/{pid}/generations", {"provider": "procedural"}),
        ("PUT", f"/api/v1/projects/{pid}/specs/postcard", {"widthMm": 150, "heightMm": 100, "bleedMm": 3}),
        ("POST", f"/api/v1/projects/{pid}/preflight", None),
        ("POST", f"/api/v1/projects/{pid}/exports", {"mode": "proof"}),
        ("PATCH", f"/api/v1/placements/{pl['id']}", {"scaleX": 1.1, "version": pl["version"]}),
        ("POST", f"/api/v1/placements/{pl['id']}/reset", None),
        ("PATCH", f"/api/v1/sources/{up['id']}", {"evidence": "", "version": up["version"]}),
        ("DELETE", f"/api/v1/sources/{up['id']}", None),
        ("PATCH", f"/api/v1/designs/{d['id']}", {"locked": True}),
        ("POST", f"/api/v1/designs/{d['id']}/versions", {}),
        ("POST", f"/api/v1/versions/{vid}/reviews", {"status": "approved", "reviewer": "冒名者", "basis": "伪造依据文字"}),
        ("POST", f"/api/v1/revisions/{rev['id']}/activate", None),
        ("POST", f"/api/v1/jobs/{job['id']}/cancel", None),
        ("POST", f"/api/v1/jobs/{job['id']}/retry", None),
    ]
    for method, url, body in writes:
        assert_error(app_client.request(method, url, json=body, headers=owner_b), 404, "NOT_FOUND")
    # B's multipart upload into A's project is refused too
    assert_error(_upload(app_client, owner_b, pid, _png()), 404, "NOT_FOUND")
    # nothing changed for A
    assert app_client.get(f"/api/v1/projects/{pid}", headers=owner_a).json()["version"] == p["version"]
    assert app_client.get(f"/api/v1/sources/{up['id']}", headers=owner_a).status_code in (404, 405)  # no GET by id route; resource still listed:
    srcs = app_client.get(f"/api/v1/projects/{pid}/sources", headers=owner_a).json()
    assert any(s["id"] == up["id"] and s["complete"] for s in srcs)
    assert pid not in {x["id"] for x in app_client.get("/api/v1/projects", headers=owner_b).json()}


def test_designer_cannot_use_judge_endpoints(app_client, designer):
    for method, url, body in [
        ("POST", "/api/v1/judge/runs", {"caseId": "22-03"}),
        ("GET", "/api/v1/judge/runs", None),
        ("POST", "/api/v1/judge/runs/batch", None),
        ("GET", "/api/v1/judge/report", None),
        ("POST", "/api/v1/judge/import", {"kind": "briefs", "data": [{"theme": "x"}]}),
        ("GET", "/api/v1/demo-sessions/current", None),
        ("POST", "/api/v1/demo-sessions/current/reset", {"confirm": "RESET"}),
    ]:
        assert_error(app_client.request(method, url, json=body, headers=designer), 403, "FORBIDDEN")
    assert_error(app_client.post("/api/v1/judge/runs", json={"caseId": "22-03"}), 401, "UNAUTHENTICATED")


def test_judge_public_material_without_login(app_client):
    ov = app_client.get("/api/v1/judge/overview")
    assert ov.status_code == 200
    body = ov.json()
    assert body["brief"]["no"] == "#22" and [r[1] for r in body["brief"]["rubric"]] == [35, 25, 20, 20]
    assert len(body["brief"]["redlines"]) == 3 and len(body["demoScript"]) == 5
    names = {f["name"] for f in app_client.get("/api/v1/judge/fixtures").json()}
    assert {"briefs.json", "print-spec.json", "expected-manifest.csv", "sources-template.csv", "cases.json", "size-check.pdf"} <= names
    r = app_client.get("/api/v1/judge/fixtures/print-spec.json")
    assert r.status_code == 200 and r.content == (H.FIXTURES / "print-spec.json").read_bytes()
    assert_error(app_client.get("/api/v1/judge/fixtures/..%2F..%2Fsecret.key"), 404)
    assert_error(app_client.get("/api/v1/judge/fixtures/streetprint.db"), 404, "NOT_FOUND")
    cs = app_client.get("/api/v1/judge/cases").json()
    assert [c["id"] for c in cs] == [f"22-0{i}" for i in range(1, 9)]
    samples = app_client.get("/api/v1/judge/samples").json()
    assert {s["theme"] for s in samples} == {"巴公房子", "黎黄陂路"}
    for s in samples:
        assert all("样本" in d["label"] and "不是本次生成" in d["label"] for d in s["designs"])


# ------------------------------------------------------------------ uploads

def test_upload_checks_real_type_size_and_kind(app_client, designer):
    p = H.create_project(app_client, designer, "上传校验")
    pid = p["id"]
    assert_error(_upload(app_client, designer, pid, b"just some text, not an image" * 10, name="fake.png"), 415, "UNSUPPORTED_MEDIA")
    assert_error(_upload(app_client, designer, pid, b"\x89PNG\r\n\x1a\n" + b"\x00" * 200, name="broken.png"), 415, "UNSUPPORTED_MEDIA")
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (15 * 1024 * 1024 + 10)
    assert_error(_upload(app_client, designer, pid, big, name="huge.png"), 413, "PAYLOAD_TOO_LARGE")
    assert_error(_upload(app_client, designer, pid, _png(), kind="web_found"), 422, "SOURCE_NOT_ALLOWED")
    assert_error(_upload(app_client, designer, pid, _png(), kind="ai_generated"), 422, "SOURCE_NOT_ALLOWED")
    assert_error(_upload(app_client, designer, pid, _png(), kind="public_domain", evidence=""), 422, "VALIDATION_ERROR")
    assert_error(_upload(app_client, designer, pid, _png(), authorOrTool="  "), 422, "VALIDATION_ERROR")
    assert_error(_upload(app_client, designer, pid, _png(), purpose="decoration"), 422, "VALIDATION_ERROR")
    assert_error(_upload(app_client, designer, pid, _png(32, 32)), 422, "VALIDATION_ERROR")
    assert_error(_upload(app_client, designer, pid, _png(), acquiredAt="yesterday"), 422, "VALIDATION_ERROR")
    assert app_client.get(f"/api/v1/projects/{pid}/sources?scope=all", headers=designer).json() == [], "rejected uploads must leave no record"

    data = _png(200, 150)
    r = _upload(app_client, designer, pid, data, name="街角.png", acquiredAt="2026-11-02T10:00:00+08:00")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["sha256"] == hashlib.sha256(data).hexdigest() == s["file"]["sha256"]
    assert s["kind"] == "own_photo" and s["code"].startswith("OWN-") and s["complete"] and s["missing"] == []
    body, hdr = H.download(app_client, s["file"]["url"])
    assert body == data and hdr["content-type"] == "image/png"
    jpg = io.BytesIO()
    Image.new("RGB", (100, 100), (10, 20, 30)).save(jpg, "JPEG")
    r2 = _upload(app_client, designer, pid, jpg.getvalue(), name="disguised.png", kind="public_domain", evidence="CC0 声明：https://example.org/cc0 作者卒于 1900 年")
    assert r2.status_code == 201 and r2.json()["file"]["mime"] == "image/jpeg", "type comes from content, not extension"
    assert app_client.delete(f"/api/v1/sources/{s['id']}", headers=designer).status_code == 204
    left = app_client.get(f"/api/v1/projects/{pid}/sources?scope=all", headers=designer).json()
    assert [x["id"] for x in left] == [r2.json()["id"]]


def test_own_photo_without_evidence_is_never_complete(app_client, designer):
    p = H.create_project(app_client, designer, "无凭证上传")
    r = _upload(app_client, designer, p["id"], _png(), evidence="")
    if r.status_code == 201:
        assert r.json()["complete"] is False and "生成任务或公有领域依据" in r.json()["missing"]
    else:
        assert_error(r, 422)


def test_generated_source_cannot_be_deleted(app_client, owner_a, a_world):
    srcs = app_client.get(f"/api/v1/projects/{a_world['project']['id']}/sources", headers=owner_a).json()
    gen = next(s for s in srcs if s["kind"] == "procedural")
    assert_error(app_client.delete(f"/api/v1/sources/{gen['id']}", headers=owner_a), 409, "CONFLICT")
    assert_error(app_client.patch(f"/api/v1/sources/{gen['id']}", json={"evidence": "x", "version": gen["version"] + 5}, headers=owner_a), 409, "CONFLICT")


# ------------------------------------------------------------------ files & signed URLs

def test_file_download_real_bytes_and_headers(app_client, owner_a, a_world):
    f = a_world["export"]["file"]
    data, hdr = H.download(app_client, f["url"])
    assert hashlib.sha256(data).hexdigest() == f["sha256"] == hdr["x-content-sha256"]
    assert hdr["content-type"] == "application/zip" and len(data) == f["size"]
    assert hdr["content-disposition"].startswith("inline; filename*=UTF-8''")
    data2, hdr2 = H.download(app_client, f["downloadUrl"])
    assert data2 == data and hdr2["content-disposition"].startswith("attachment;")
    # owner token without signature works; anonymous without signature does not
    data3, _ = H.download(app_client, f"/api/v1/files/{f['id']}", h=owner_a)
    assert data3 == data
    assert_error(app_client.get(f"/api/v1/files/{f['id']}"), 401, "UNAUTHENTICATED")


def test_tampered_or_expired_signature(app_client, a_world):
    f = a_world["export"]["file"]
    url = f["url"]
    base, q = url.split("?")
    params = dict(kv.split("=") for kv in q.split("&"))
    bad_sig = params["sig"][:-1] + ("0" if params["sig"][-1] != "0" else "1")
    assert_error(app_client.get(f"{base}?exp={params['exp']}&sig={bad_sig}"), 404, "NOT_FOUND")
    assert_error(app_client.get(f"{base}?exp={int(params['exp']) + 1}&sig={params['sig']}"), 404, "NOT_FOUND")
    from app.api.deps import secret
    import hmac

    past = int(time.time()) - 10
    good_but_expired = hmac.new(secret(), f"{f['id']}:{past}".encode(), hashlib.sha256).hexdigest()[:32]
    assert_error(app_client.get(f"{base}?exp={past}&sig={good_but_expired}"), 404, "NOT_FOUND")
    # a valid signature for file X does not open file Y
    other = a_world["upload"]["file"]["id"]
    assert_error(app_client.get(f"/api/v1/files/{other}?exp={params['exp']}&sig={params['sig']}"), 404, "NOT_FOUND")


# ------------------------------------------------------------------ rate limit

def test_rate_limit_429_with_retry_after(app_client):
    for i in range(30):
        assert app_client.post("/api/v1/sessions", json={"label": f"rl{i}"}).status_code == 201
    r = app_client.post("/api/v1/sessions", json={"label": "rl-over"})
    err = assert_error(r, 429, "RATE_LIMITED")
    assert int(r.headers["retry-after"]) >= 1 and err["details"]["limit"] == 30


def test_generation_rate_limit(app_client, designer):
    pids = [H.create_project(app_client, designer, f"限流项目{i}")["id"] for i in range(13)]
    jobs = []
    for pid in pids[:12]:
        r = app_client.post(f"/api/v1/projects/{pid}/generations", json={}, headers=designer)
        assert r.status_code == 202
        jobs.append(r.json()["job"]["id"])
    r = app_client.post(f"/api/v1/projects/{pids[12]}/generations", json={}, headers=designer)
    assert_error(r, 429, "RATE_LIMITED")
    assert r.headers.get("retry-after")
    for j in jobs:  # leave no queued work behind
        assert app_client.post(f"/api/v1/jobs/{j}/cancel", headers=designer).json()["status"] == "cancelled"


# ------------------------------------------------------------------ judge demo isolation

def test_demo_reset_needs_confirm_and_only_clears_that_demo(app_client, designer):
    h1, d1 = H.new_demo(app_client)
    h2, d2 = H.new_demo(app_client)
    assert d1["demoId"] != d2["demoId"] and d1["projectId"] != d2["projectId"]
    mine = H.create_project(app_client, designer, "设计师自己的项目")
    p1 = app_client.get(f"/api/v1/projects/{d1['projectId']}", headers=h1).json()
    assert p1["isSample"] is True and p1["theme"] == "巴公房子"
    # demo sessions cannot see each other or designer data
    assert_error(app_client.get(f"/api/v1/projects/{d2['projectId']}", headers=h1), 404)
    assert_error(app_client.get(f"/api/v1/projects/{mine['id']}", headers=h1), 404)
    extra = H.create_project(app_client, h1, "演示里新建的项目")
    pl2 = app_client.get(f"/api/v1/projects/{d2['projectId']}/placements", headers=h2).json()
    thumb_url = pl2[0]["thumb"]["url"]

    assert_error(app_client.post("/api/v1/demo-sessions/current/reset", json={}, headers=h1), 422, "VALIDATION_ERROR")
    assert_error(app_client.post("/api/v1/demo-sessions/current/reset", json={"confirm": "reset"}, headers=h1), 422, "CONFIRM_REQUIRED")
    assert app_client.get(f"/api/v1/projects/{extra['id']}", headers=h1).status_code == 200, "failed confirm must not delete anything"
    r = app_client.post("/api/v1/demo-sessions/current/reset", json={"confirm": "RESET"}, headers=h1)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["demoId"] == d1["demoId"] and out["projectId"] != d1["projectId"] and out["removedFiles"] > 0
    assert_error(app_client.get(f"/api/v1/projects/{d1['projectId']}", headers=h1), 404)
    assert_error(app_client.get(f"/api/v1/projects/{extra['id']}", headers=h1), 404)
    cur = app_client.get("/api/v1/demo-sessions/current", headers=h1).json()
    assert [p["id"] for p in cur["projects"]] == [out["projectId"]]
    # the other demo and the designer are untouched, including files on disk
    assert app_client.get(f"/api/v1/projects/{d2['projectId']}", headers=h2).status_code == 200
    assert len(app_client.get(f"/api/v1/projects/{d2['projectId']}/placements", headers=h2).json()) == 9
    H.download(app_client, thumb_url)
    assert app_client.get(f"/api/v1/projects/{mine['id']}", headers=designer).status_code == 200
    # the shared sample library is untouched
    assert len(app_client.get("/api/v1/judge/samples").json()) == 2


def test_judge_ai_is_not_called_from_demo(app_client):
    h, d = H.new_demo(app_client)
    assert_error(app_client.post(f"/api/v1/projects/{d['projectId']}/generations", json={"provider": "saig"}, headers=h), 409, "PROVIDER_NOT_CONFIGURED")


def test_secrets_not_exposed(app_client, designer):
    import re

    ready = app_client.get("/api/v1/ready").text
    ov = app_client.get("/api/v1/judge/overview").text
    for blob in (ready, ov):
        assert not re.search(r"sp_[A-Za-z0-9_\-]{20,}", blob), "session token leaked"
        assert "secret.key" not in blob


def test_samples_never_appear_in_a_user_project_list(app_client, designer):
    assert app_client.get("/api/v1/projects", headers=designer).json() == []
    h, d = H.new_demo(app_client)
    lst = app_client.get("/api/v1/projects", headers=h).json()
    assert [p["id"] for p in lst] == [d["projectId"]] and lst[0]["isSample"] is True
