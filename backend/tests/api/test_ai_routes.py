"""API: /api/v1/ai/* — the browser's only route to SAIG. Fake transport injected; the real gateway is never called here."""
from __future__ import annotations

import httpx
import pytest

from app.config import settings
from app.services import saig
from tests import helpers as H

KEY = "sk-api-fake-key-0123456789abcdef"


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "saig_base_url", "http://127.0.0.1:7227/v1")
    monkeypatch.setattr(settings, "saig_api_key", KEY)
    monkeypatch.setattr(settings, "saig_rate_per_min", 100)
    monkeypatch.setattr(saig, "_status_path", lambda: tmp_path / "saig_status.json")
    monkeypatch.setattr(saig.time, "sleep", lambda s: None)
    saig.gate.reset()
    replies = []

    def transport(method, url, body, timeout):
        step = replies.pop(0)
        if isinstance(step, Exception):
            raise step
        return httpx.Response(step[0], json=step[1], headers={"x-request-id": "gw-abc, up-def"}, request=httpx.Request(method, url))

    saig.set_transport(transport)
    yield replies
    saig.set_transport(None)
    saig.gate.reset()


def chat(text):
    return (200, {"id": "resp_1", "model": "qwen4-max", "choices": [{"message": {"content": text}}]})


def test_status_public_without_secrets(app_client, fake):
    r = app_client.get("/api/v1/ai/status")
    assert r.status_code == 200
    b = r.json()
    assert b["state"] == "configured" and b["label"] == "已配置（尚未实测）" and b["frontendHoldsKey"] is False
    assert KEY not in r.text and "SAIG_API_KEY" in b["env"]


def test_status_unconfigured(app_client):
    b = app_client.get("/api/v1/ai/status").json()
    assert b["state"] == "unconfigured" and b["label"] == "未配置"


def test_ping_roundtrip_and_status_becomes_available(app_client, fake, designer):
    fake.append(chat("SAIG OK"))
    r = app_client.post("/api/v1/ai/ping", headers=designer)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] is True and b["reply"] == "SAIG OK" and b["prompt"] == "只回复 SAIG OK"
    assert b["upstreamRequestId"].startswith("gw-abc") and b["requestId"] == r.headers["X-Request-ID"]
    assert app_client.get("/api/v1/ai/status").json()["state"] == "available"
    calls = app_client.get("/api/v1/ai/status").json()["calls"]
    assert calls["byKind"]["chat"]["ok"] >= 1


def test_ping_wrong_reply_is_not_ok(app_client, fake, designer):
    fake.append(chat("好的"))
    b = app_client.post("/api/v1/ai/ping", headers=designer).json()
    assert b["ok"] is False and b["reply"] == "好的"


@pytest.mark.parametrize("reply,status,code", [((401, {"error": "x"}), 502, "UPSTREAM_AUTH"), ((403, {"error": "x"}), 502, "UPSTREAM_FORBIDDEN"),
                                                (httpx.ReadTimeout("t"), 504, "UPSTREAM_TIMEOUT")])
def test_ping_upstream_errors_are_readable(app_client, fake, designer, reply, status, code):
    fake.extend([reply] * 3)
    err = H.assert_error(app_client.post("/api/v1/ai/ping", headers=designer), status, code)
    assert err["details"]["kind"] and KEY not in err["message"]


def test_ping_requires_session_and_is_rate_limited(app_client, fake, designer):
    H.assert_error(app_client.post("/api/v1/ai/ping"), 401, "UNAUTHENTICATED")
    fake.extend([chat("SAIG OK")] * 3)
    for _ in range(3):
        assert app_client.post("/api/v1/ai/ping", headers=designer).status_code == 200
    r = app_client.post("/api/v1/ai/ping", headers=designer)
    H.assert_error(r, 429, "RATE_LIMITED")
    assert r.headers.get("Retry-After")


def test_chat_multiturn_designer_only(app_client, fake, designer):
    fake.append(chat("第二答"))
    body = {"system": "你是助手", "messages": [{"role": "user", "content": "一"}, {"role": "assistant", "content": "一答"}, {"role": "user", "content": "二"}]}
    r = app_client.post("/api/v1/ai/chat", json=body, headers=designer)
    assert r.status_code == 200 and r.json()["text"] == "第二答" and r.json()["turns"] == 3
    H.assert_error(app_client.post("/api/v1/ai/chat", json={"messages": [{"role": "assistant", "content": "x"}]}, headers=designer), 422, "VALIDATION_ERROR")
    jh, _ = H.new_demo(app_client)
    H.assert_error(app_client.post("/api/v1/ai/chat", json=body, headers=jh), 403, "FORBIDDEN")


def test_brief_structured_output_validated(app_client, fake, designer):
    proj = H.create_project(app_client, designer, "黎黄陂路", ["红砖"])
    good = '{"motifs":["红砖","拱窗","梧桐"],"styleNotes":{"A":"街角透视木刻","B":"正立面蓝晒线稿","C":"拱窗砖纹四方连续"},"cautions":["门窗形制需核对"]}'
    fake.extend([chat('{"motifs": "坏"}'), chat(good)])
    r = app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", headers=designer)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["repairs"] == 1 and b["suggestion"]["motifs"][1] == "拱窗" and b["aiGenerated"] is True
    fake.extend([chat("x"), chat("y")])
    H.assert_error(app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", headers=designer), 502, "UPSTREAM_SCHEMA_INVALID")
    other = H.new_designer(app_client, "brief-other")
    H.assert_error(app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", headers=other), 404, "NOT_FOUND")


def test_brief_uses_draft_theme_and_judge_switch(app_client, fake, designer, monkeypatch):
    """The element brief reads the theme being edited (not only the last saved one), its format example carries no
    subject matter, and judge demo sessions follow STREETPRINT_ALLOW_JUDGE_AI like generation does."""
    proj = H.create_project(app_client, designer, "巴公房子", ["红砖", "阳台", "梧桐"])
    good = '{"motifs":["钟楼","骑楼","街灯"],"styleNotes":{"A":"街角透视木刻","B":"正立面蓝晒线稿","C":"窗格四方连续"},"cautions":[]}'
    seen = []

    def transport(method, url, body, timeout):
        seen.append(body)
        return httpx.Response(200, json={"id": "r1", "model": "qwen4-max", "choices": [{"message": {"content": good}}]},
                              headers={"x-request-id": "gw-1"}, request=httpx.Request(method, url))

    saig.set_transport(transport)
    r = app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", json={"theme": "江汉路", "motifs": []}, headers=designer)
    assert r.status_code == 200, r.text
    system, user = seen[-1]["messages"][0]["content"], seen[-1]["messages"][-1]["content"]
    assert "主题：江汉路" in user and "巴公房子" not in user and "红砖" not in user
    for w in ("红砖", "梧桐", "拱窗", "塔楼"):
        assert w not in system, w
    # without a body the saved project is used, as before
    app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", headers=designer)
    assert "主题：巴公房子" in seen[-1]["messages"][-1]["content"]
    H.assert_error(app_client.post(f"/api/v1/ai/projects/{proj['id']}/brief", json={"theme": "x" * 61}, headers=designer), 422, "VALIDATION_ERROR")

    jh, demo = H.new_demo(app_client)
    monkeypatch.setattr(settings, "allow_judge_ai", False)
    H.assert_error(app_client.post(f"/api/v1/ai/projects/{demo['projectId']}/brief", headers=jh), 403, "FORBIDDEN")
    monkeypatch.setattr(settings, "allow_judge_ai", True)
    r = app_client.post(f"/api/v1/ai/projects/{demo['projectId']}/brief", json={"theme": "江汉路", "motifs": []}, headers=jh)
    assert r.status_code == 200, r.text


def test_brief_for_an_unsaved_theme_and_ai_by_default(app_client, fake, designer, monkeypatch):
    """A new theme can be split into elements before the project exists (POST /ai/brief); the model name returned is the
    gateway's. Generation with no provider uses SAIG when it is configured and the session may spend on it, and falls back
    to the procedural generator with the reason on the revision otherwise (judge session with the switch off)."""
    good = '{"motifs":["钟楼","花岗岩立柱","街灯"],"styleNotes":{"A":"街角透视木刻","B":"正立面蓝晒线稿","C":"窗格四方连续"},"cautions":[]}'
    seen = []

    def transport(method, url, body, timeout):
        seen.append((url, body))
        if url.endswith("/chat/completions"):
            return httpx.Response(200, json={"id": "r1", "model": "qwen4-max-2026", "choices": [{"message": {"content": good}}]},
                                  headers={"x-request-id": "gw-1"}, request=httpx.Request(method, url))
        return httpx.Response(429, json={"error": {"message": "busy"}}, request=httpx.Request(method, url))

    saig.set_transport(transport)
    r = app_client.post("/api/v1/ai/brief", json={"theme": "江汉路", "location": "武汉 · 江汉区"}, headers=designer)
    assert r.status_code == 200, r.text
    assert r.json()["suggestion"]["motifs"][0] == "钟楼" and r.json()["model"] == "qwen4-max-2026"
    assert "主题：江汉路；地点：武汉 · 江汉区" in seen[-1][1]["messages"][-1]["content"]
    H.assert_error(app_client.post("/api/v1/ai/brief", json={"theme": ""}, headers=designer), 422, "VALIDATION_ERROR")
    H.assert_error(app_client.post("/api/v1/ai/brief", json={"theme": "江汉路"}), 401)

    # no provider given + SAIG configured -> the job is an AI job (it reaches the image endpoint)
    proj = H.create_project(app_client, designer, "江汉路", ["钟楼"])
    g = app_client.post(f"/api/v1/projects/{proj['id']}/generations", json={}, headers=designer)
    assert g.status_code == 202, g.text
    assert g.json()["revision"]["provider"] == "saig" and "providerNote" not in g.json()["revision"]["params"]
    c = app_client.post(f"/api/v1/jobs/{g.json()['job']['id']}/cancel", headers=designer)  # leave no queued job behind
    assert c.status_code == 200 and c.json()["status"] == "cancelled", c.text

    # judge session with the switch off -> procedural, and the revision says why
    jh, demo = H.new_demo(app_client)
    monkeypatch.setattr(settings, "allow_judge_ai", False)
    H.assert_error(app_client.post("/api/v1/ai/brief", json={"theme": "江汉路"}, headers=jh), 403, "FORBIDDEN")
    g2 = app_client.post(f"/api/v1/projects/{demo['projectId']}/generations", json={}, headers=jh)
    assert g2.status_code == 202, g2.text
    rev = g2.json()["revision"]
    assert rev["provider"] == "procedural" and "STREETPRINT_ALLOW_JUDGE_AI=0" in rev["params"]["providerNote"]
    assert H.drive(g2.json()["job"]["id"]) == "succeeded"
    assert app_client.get("/api/v1/ready").json()["providers"]["saig"]["judgeAllowed"] is False
