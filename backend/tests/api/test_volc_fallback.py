"""SAIG -> Volcano Ark image fallback. Both gateways are fake transports injected here; nothing real is called.

SAIG answers every image request with 429 (what the user hit on 2026-12-19). With the Ark key configured, the same
prompt goes to Ark once per slot. The version must say so (provider volc, Seedream model, Ark request ID, the SAIG
reason, no seed), the source record must name Ark, and neither key may show up anywhere.
"""
from __future__ import annotations

import base64
import io
import json

import httpx
import pytest
from PIL import Image

from app.config import settings
from app.db import SessionLocal
from app.models import AiCall
from app.services import jobs as J
from app.services import providers, saig, volc
from tests import helpers as H

SAIG_KEY = "sk-api-fake-saig-0123456789abcdef"
VOLC_KEY = "ark-fake-volc-key-0123456789abcdef-xyz"
VOLC_MODEL = "doubao-seedream-fake-1"


def _png() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (640, 640), (40, 90, 140)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


@pytest.fixture()
def gw(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "saig_base_url", "http://127.0.0.1:7227/v1")
    monkeypatch.setattr(settings, "saig_api_key", SAIG_KEY)
    monkeypatch.setattr(settings, "saig_image_model", "fake-image-1")
    monkeypatch.setattr(settings, "saig_rate_per_min", 100)
    monkeypatch.setattr(saig, "_status_path", lambda: tmp_path / "saig_status.json")
    monkeypatch.setattr(saig.time, "sleep", lambda s: None)
    saig.gate.reset()
    state = {"saig": [], "volc": [], "saig_status": 429, "volc_status": 200, "volc_on": True}

    def saig_t(method, url, body, timeout):
        state["saig"].append({"url": url, "body": body})
        return httpx.Response(state["saig_status"], json={"error": {"message": "Too Many Requests"}}, headers={"x-request-id": "gw-429"},
                              request=httpx.Request(method, url))

    def volc_t(method, url, body, timeout):
        state["volc"].append({"url": url, "body": body})
        if state["volc_status"] != 200:  # an upstream error that echoes the key must still never leak it
            return httpx.Response(state["volc_status"], json={"error": {"message": f"bad key {VOLC_KEY}; Your account 2100000001 has not activated the model"}},
                                  request=httpx.Request(method, url))
        return httpx.Response(200, json={"model": VOLC_MODEL, "data": [{"b64_json": _png()}], "usage": {"generated_images": 1}},
                              headers={"x-request-id": "ark-req-77"}, request=httpx.Request(method, url))

    saig.set_transport(saig_t)
    volc.set_transport(volc_t)
    monkeypatch.setattr(settings, "volc_api_key", VOLC_KEY)
    monkeypatch.setattr(settings, "volc_image_model", VOLC_MODEL)
    yield state
    saig.set_transport(None)
    volc.set_transport(None)


def test_saig_rate_limit_falls_back_to_volc_once(gw):
    res = providers.run_saig("A", "江汉路 钟楼；画面无文字", 42, saig.CallCtx(purpose="generate:A", request_id="rq-fb-1"))
    assert res.provider == "volc" and res.model_version == VOLC_MODEL and res.ai_generated
    assert res.seed is None and res.request_id == "ark-req-77"
    meta = res.meta["ai_meta"]
    assert meta["fallback"]["reason"] == "rate_limited" and meta["fallback"]["httpStatus"] == 429
    assert meta["raw"]["service"] == "volc" and meta["raw"]["px"] == [640, 640]
    assert meta["visionCheck"]["status"] == "off" and "火山方舟" in meta["visionCheck"]["note"]
    assert len(gw["saig"]) == 1 and len(gw["volc"]) == 1  # no SAIG vision call after SAIG just failed
    sent = gw["volc"][0]
    assert sent["url"].endswith("/images/generations") and sent["body"]["prompt"] == "江汉路 钟楼；画面无文字"
    assert sent["body"]["model"] == VOLC_MODEL and sent["body"]["watermark"] is False and "seed" not in sent["body"]
    with SessionLocal() as db:
        calls = db.query(AiCall).filter(AiCall.request_id.in_(["rq-fb-1", "rq-fb-1-volc"])).all()
    by = {c.request_id: c for c in calls}
    assert by["rq-fb-1"].status == "error" and by["rq-fb-1"].http_status == 429
    assert by["rq-fb-1-volc"].status == "ok" and by["rq-fb-1-volc"].model == VOLC_MODEL


def test_without_volc_key_rate_limit_waits_longer_before_retry(gw, monkeypatch):
    monkeypatch.setattr(settings, "volc_api_key", "")
    with pytest.raises(J.RetryableError) as ei:
        providers.run_saig("A", "p", 1)
    assert ei.value.code == "UPSTREAM_RATE_LIMITED" and ei.value.delay_s >= 10
    assert gw["volc"] == []


def test_both_failing_names_both_and_never_leaks_keys(gw):
    gw["volc_status"] = 401
    with pytest.raises(J.RetryableError) as ei:  # SAIG's rate limit may clear: the job retries later
        providers.run_saig("B", "p", 1)
    msg = ei.value.message
    assert "SAIG 限流" in msg and "火山方舟" in msg and "也失败" in msg
    assert VOLC_KEY not in msg and SAIG_KEY not in msg and "2100000001" not in msg and "account ***" in msg


def test_rejected_prompt_is_not_sent_elsewhere(gw):
    gw["saig_status"] = 400
    with pytest.raises(J.FatalError) as ei:
        providers.run_saig("C", "p", 1)
    assert ei.value.code == "UPSTREAM_REJECTED" and gw["volc"] == []


def test_volc_never_called_for_real_in_test_env(gw):
    volc.set_transport(None)
    with pytest.raises(J.RetryableError) as ei:
        providers.run_saig("A", "p", 1)
    assert "测试环境默认不调用" in ei.value.message


def test_generation_records_fallback_end_to_end(app_client, designer, gw):
    proj = H.create_project(app_client, designer, "江汉路", ["钟楼", "花岗岩立柱"])
    r = app_client.post(f"/api/v1/projects/{proj['id']}/generations", json={"provider": "saig"}, headers=designer)
    assert r.status_code == 202, r.text
    H.drive(r.json()["job"]["id"])
    rev = app_client.get(f"/api/v1/revisions/{r.json()['revision']['id']}", headers=designer).json()
    assert rev["provider"] == "saig"  # what the designer asked for
    vs = [d["activeVersion"] for d in rev["designs"]]
    assert len(vs) == 3 and all(v["provider"] == "volc" and v["modelVersion"] == VOLC_MODEL and v["aiGenerated"] for v in vs)
    assert all(v["seed"] is None and v["aiMeta"]["fallback"]["reason"] == "rate_limited" and v["aiMeta"]["service"] == "volc" for v in vs)
    assert len(gw["volc"]) == 3
    srcs = app_client.get(f"/api/v1/projects/{proj['id']}/sources", headers=designer).json()
    srcs = srcs.get("items", srcs) if isinstance(srcs, dict) else srcs
    art = [s for s in srcs if s.get("purpose") == "artwork"]
    # per slot: the composed master and the untouched AI raw image; both must name Ark, not SAIG
    assert len(art) == 6 and all("火山方舟" in s["authorOrTool"] and "（SAIG" not in s["authorOrTool"] and "seed 未发送" in s["evidence"] for s in art)
    ready = app_client.get("/api/v1/ready").json()
    assert ready["providers"]["volc"]["state"] == "configured" and ready["providers"]["volc"]["model"] == VOLC_MODEL
    dump = json.dumps([rev, srcs, ready], ensure_ascii=False)
    assert VOLC_KEY not in dump and SAIG_KEY not in dump


def test_volc_is_an_added_option_saig_stays_default(app_client, designer, gw, monkeypatch):
    """火山方舟 can be chosen directly (provider volc): Ark draws, SAIG is not called, no SAIG vision check. If Ark cannot
    draw, the same prompt goes to SAIG once and the version names SAIG and why. With no provider, SAIG stays the default."""
    res = providers.run_saig("A", "江汉路 钟楼；画面无文字", 42, saig.CallCtx(purpose="generate:A", request_id="rq-vp-1"), primary="volc")
    assert res.provider == "volc" and res.meta["ai_meta"]["fallback"] is None and gw["saig"] == []
    assert res.meta["ai_meta"]["visionCheck"]["status"] == "off" and res.seed is None
    # Ark refuses -> SAIG draws (fake SAIG answers 200 with an image here)
    gw["volc_status"] = 429

    def saig_ok(method, url, body, timeout):
        gw["saig"].append({"url": url, "body": body})
        if url.endswith("/images/generations"):
            return httpx.Response(200, json={"model": "fake-image-1", "data": [{"b64_json": _png()}]}, headers={"x-request-id": "gw-ok"},
                                  request=httpx.Request(method, url))
        return httpx.Response(500, json={"error": "no chat here"}, request=httpx.Request(method, url))

    saig.set_transport(saig_ok)
    res2 = providers.run_saig("B", "p", 7, saig.CallCtx(purpose="generate:B", request_id="rq-vp-2"), primary="volc")
    assert res2.provider == "saig" and res2.seed == 7 and res2.meta["ai_meta"]["fallback"]["from"] == "volc"
    assert res2.meta["ai_meta"]["fallback"]["reason"] == "rate_limited"

    proj = H.create_project(app_client, designer, "江汉路", ["钟楼"])
    r = app_client.post(f"/api/v1/projects/{proj['id']}/generations", json={}, headers=designer)
    assert r.status_code == 202 and r.json()["revision"]["provider"] == "saig"  # the original stays the default
    app_client.post(f"/api/v1/jobs/{r.json()['job']['id']}/cancel", headers=designer)
    monkeypatch.setattr(settings, "volc_api_key", "")
    H.assert_error(app_client.post(f"/api/v1/projects/{proj['id']}/generations", json={"provider": "volc"}, headers=designer), 409, "PROVIDER_NOT_CONFIGURED")


def test_overdue_account_reads_as_overdue(gw, monkeypatch):
    """Ark's AccountOverdueError is shown as 账户欠费 with what to do, not as a generic 403."""
    def overdue(method, url, body, timeout):
        return httpx.Response(403, json={"error": {"code": "AccountOverdueError", "message": "The request failed because your account has an overdue balance."}},
                              request=httpx.Request(method, url))

    volc.set_transport(overdue)
    with pytest.raises(saig.SaigError) as ei:
        volc.image("p", ctx=saig.CallCtx(purpose="generate:A", request_id="rq-od"))
    assert ei.value.kind == "forbidden" and "账户欠费" in ei.value.message and "充值" in ei.value.message


def test_style_templates_do_not_decide_the_subject():
    """Regression (知音号, a steamboat, came out as a corner building): templates fix only the visual language."""
    for slot in "ABC":
        p = providers.build_prompt(slot, "知音号", [], "", "", True, location="武汉 · 江岸区")
        for w in ("街角透视", "一座主体建筑", "该主题建筑", "建筑立面正投影"):
            assert w not in p, (slot, w)
        assert "主题：知音号（武汉 江岸区）" in p and "必须尊重历史建筑原貌" in p
