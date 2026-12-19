"""Public judge mode (STREETPRINT_PUBLIC_JUDGE=1): only judge demo sessions, admin token never accepted, per-IP and total limits."""
from __future__ import annotations

import pytest

from app.api.deps import limiter
from app.config import settings
from tests import helpers as H


@pytest.fixture()
def public(monkeypatch):
    limiter.reset()
    monkeypatch.setattr(settings, "public_judge", True)
    monkeypatch.setattr(settings, "client_ip_header", "X-Test-Client")
    yield
    limiter.reset()


def test_designer_sessions_and_free_chat_are_closed(app_client, public):
    H.assert_error(app_client.post("/api/v1/sessions", json={"label": "x"}), 403, "PUBLIC_JUDGE_ONLY")
    H.assert_error(app_client.post("/api/v1/ai/chat", json={"message": "hi"}), 403, "PUBLIC_JUDGE_ONLY")
    h, d = H.new_demo(app_client)  # the judge path still works and sees only its own demo copy
    projs = app_client.get("/api/v1/projects", headers=h)
    assert projs.status_code == 200 and [p["id"] for p in projs.json()] == [d["projectId"]]
    ready = app_client.get("/api/v1/ready").json()
    assert ready["mode"]["publicJudge"] is True and ready["mode"]["limits"]["costlyPerHour"] == settings.public_costly_per_hour


def test_admin_token_and_designer_tokens_are_refused(app_client, monkeypatch):
    limiter.reset()
    designer = H.new_designer(app_client)  # made before the mode is on, as on a machine that was used locally
    monkeypatch.setattr(settings, "admin_token", "adm-test-token-0123456789abcdef")
    assert app_client.get("/api/v1/me", headers=H.auth("adm-test-token-0123456789abcdef")).json()["role"] == "admin"
    monkeypatch.setattr(settings, "public_judge", True)
    H.assert_error(app_client.get("/api/v1/me", headers=H.auth("adm-test-token-0123456789abcdef")), 401, "UNAUTHENTICATED")
    H.assert_error(app_client.get("/api/v1/projects", headers=designer), 403, "PUBLIC_JUDGE_ONLY")
    limiter.reset()


def test_costly_actions_are_limited_per_ip_and_in_total(app_client, public, monkeypatch):
    monkeypatch.setattr(settings, "public_costly_per_ip_hour", 2)
    monkeypatch.setattr(settings, "public_costly_per_hour", 3)
    h, _ = H.new_demo(app_client)
    a = {**h, "X-Test-Client": "198.51.100.7"}
    b = {**h, "X-Test-Client": "203.0.113.9"}
    # counted at the door, before the handler: a missing project still costs one
    assert app_client.post("/api/v1/projects/prj_missing/generations", json={}, headers=a).status_code == 404
    H.assert_error(app_client.post("/api/v1/judge/runs/batch", json={}, headers=a), 429, "RATE_LIMITED")  # a batch weighs 8
    assert app_client.post("/api/v1/projects/prj_missing/generations", json={}, headers=a).status_code == 404
    r = app_client.post("/api/v1/projects/prj_missing/generations", json={}, headers=a)
    H.assert_error(r, 429, "RATE_LIMITED")
    assert int(r.headers["Retry-After"]) > 0 and r.headers.get("X-Request-ID")
    assert app_client.post("/api/v1/projects/prj_missing/generations", json={}, headers=b).status_code == 404  # another visitor
    H.assert_error(app_client.post("/api/v1/projects/prj_missing/generations", json={}, headers=b), 429, "RATE_LIMITED")  # total cap 3


def test_requests_per_minute_and_new_demos_per_ip(app_client, public, monkeypatch):
    monkeypatch.setattr(settings, "public_rpm_per_ip", 10)
    monkeypatch.setattr(settings, "public_demos_per_ip_hour", 1)
    a = {"X-Test-Client": "198.51.100.8"}
    assert app_client.post("/api/v1/demo-sessions", headers=a).status_code == 201
    H.assert_error(app_client.post("/api/v1/demo-sessions", headers=a), 429, "RATE_LIMITED")
    for _ in range(8):
        assert app_client.get("/api/v1/health", headers=a).status_code == 200
    H.assert_error(app_client.get("/api/v1/health", headers=a), 429, "RATE_LIMITED")
    assert app_client.get("/api/v1/health", headers={"X-Test-Client": "198.51.100.9"}).status_code == 200


def test_mode_off_changes_nothing(app_client):
    limiter.reset()
    assert settings.public_judge is False
    assert app_client.post("/api/v1/sessions", json={"label": "x"}).status_code == 201
    assert app_client.get("/api/v1/ready").json()["mode"] == {"publicJudge": False, "limits": None}
