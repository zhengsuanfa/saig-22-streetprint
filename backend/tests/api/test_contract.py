"""API contract: OpenAPI paths, real responses validated against component schemas, uniform error envelope."""
from __future__ import annotations

import pytest

from tests import helpers as H
from tests.helpers import assert_error

REQUIRED_PATHS = {
    "/api/v1/projects": {"get", "post"},
    "/api/v1/projects/{project_id}/generations": {"post"},
    "/api/v1/jobs/{job_id}": {"get"},
    "/api/v1/designs/{design_id}/versions": {"get", "post"},
    "/api/v1/projects/{project_id}/placements": {"get"},
    "/api/v1/projects/{project_id}/sources": {"get", "post"},
    "/api/v1/projects/{project_id}/preflight": {"get", "post"},
    "/api/v1/projects/{project_id}/exports": {"get", "post"},
    "/api/v1/files/{file_id}": {"get"},
    "/api/v1/health": {"get"},
    "/api/v1/ready": {"get"},
}


def test_openapi_has_required_paths(openapi):
    paths = openapi["paths"]
    missing = {p: m for p, m in REQUIRED_PATHS.items() if p not in paths or not m <= set(paths[p])}
    assert not missing, missing
    assert all(p.startswith("/api/v1/") for p in paths), [p for p in paths if not p.startswith("/api/v1/")]
    for name in ("ErrorBody", "ProjectOut", "JobOut", "PlacementOut", "SourceOut", "PreflightOut", "ExportOut", "FileOut"):
        assert name in openapi["components"]["schemas"], name


def test_openapi_documents_error_responses(openapi):
    post = openapi["paths"]["/api/v1/projects/{project_id}/exports"]["post"]
    for code in ("401", "404", "409", "422", "429"):
        assert code in post["responses"], code


def test_health_and_ready(app_client):
    r = app_client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["env"] == "test"
    assert r.headers.get("x-request-id")
    r = app_client.get("/api/v1/ready")
    body = r.json()
    assert r.status_code in (200, 503)
    assert (r.status_code == 200) == (body["status"] == "ready")
    assert {"database", "files", "font", "worker"} <= set(body["checks"])
    assert body["checks"]["database"]["ok"] and body["checks"]["files"]["ok"] and body["checks"]["font"]["ok"]
    assert body["providers"]["procedural"]["state"] == "ready"
    assert body["providers"]["saig"]["state"] == "unconfigured"
    assert "SAIG_API_KEY" not in str(body.get("providers", {}).get("saig", {}).get("model", ""))


def test_request_id_is_echoed(app_client, owner_a):
    r = app_client.get("/api/v1/projects/prj_doesnotexist", headers={**owner_a, "X-Request-ID": "pytest-rid-42"})
    err = assert_error(r, 404, "NOT_FOUND")
    assert err["requestId"] == "pytest-rid-42"
    # hostile ids are sanitised
    r = app_client.get("/api/v1/health", headers={"X-Request-ID": "<script>x</script>"})
    assert "<" not in r.headers["x-request-id"]


def test_real_responses_match_schemas(app_client, owner_a, gen_project, schema_check):
    pid = gen_project["project"]["id"]
    r = app_client.post("/api/v1/sessions", json={"label": "schema"})
    schema_check("SessionOut", r.json())
    schema_check("MeOut", app_client.get("/api/v1/me", headers=owner_a).json())
    schema_check("ProjectOut", app_client.get(f"/api/v1/projects/{pid}", headers=owner_a).json())
    schema_check("ProjectOut", app_client.get("/api/v1/projects", headers=owner_a).json(), many=True)
    schema_check("RevisionOut", gen_project["revision"])
    schema_check("JobOut", gen_project["job"])
    d = gen_project["revision"]["designs"][0]
    schema_check("DesignOut", app_client.get(f"/api/v1/designs/{d['id']}", headers=owner_a).json())
    schema_check("VersionOut", app_client.get(f"/api/v1/designs/{d['id']}/versions", headers=owner_a).json(), many=True)
    schema_check("PlacementOut", app_client.get(f"/api/v1/projects/{pid}/placements", headers=owner_a).json(), many=True)
    schema_check("SourceOut", app_client.get(f"/api/v1/projects/{pid}/sources", headers=owner_a).json(), many=True)
    schema_check("SpecOut", app_client.get(f"/api/v1/projects/{pid}/specs", headers=owner_a).json(), many=True)
    schema_check("PreflightOut", app_client.post(f"/api/v1/projects/{pid}/preflight", headers=owner_a).json())
    schema_check("PreflightOut", app_client.get(f"/api/v1/projects/{pid}/preflight", headers=owner_a).json())
    r = app_client.post(f"/api/v1/projects/{pid}/exports", json={"mode": "proof", "includeProof": False}, headers=owner_a)
    assert r.status_code == 202, r.text
    schema_check("ExportStartOut", r.json())
    H.drive(r.json()["job"]["id"])
    ex = app_client.get(f"/api/v1/exports/{r.json()['export']['id']}", headers=owner_a).json()
    schema_check("ExportOut", ex)
    schema_check("FileOut", ex["file"])
    schema_check("ExportOut", app_client.get(f"/api/v1/projects/{pid}/exports", headers=owner_a).json(), many=True)


@pytest.mark.parametrize(
    "method,path,body,status",
    [
        ("GET", "/api/v1/projects", None, 401),
        ("POST", "/api/v1/projects", {"theme": "  "}, 422),
        ("GET", "/api/v1/projects/nope", None, 404),
        ("GET", "/api/v1/jobs/nope", None, 404),
        ("GET", "/api/v1/files/nope", None, 404),
        ("GET", "/api/v1/no-such-route", None, 404),
        ("DELETE", "/api/v1/health", None, 405),
    ],
)
def test_every_error_has_envelope(app_client, owner_a, schema_check, method, path, body, status):
    h = {} if status == 401 else owner_a
    r = app_client.request(method, path, json=body, headers=h)
    assert_error(r, status)
    schema_check("ErrorBody", r.json())


def test_validation_error_details_name_the_field(app_client, owner_a):
    r = app_client.post("/api/v1/projects", json={"theme": "  "}, headers=owner_a)
    err = assert_error(r, 422, "VALIDATION_ERROR")
    assert any(d["field"] == "theme" for d in err["details"]), err
    assert "主题" in err["message"]
