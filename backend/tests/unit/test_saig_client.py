"""Unit: the unified SAIG client (services/saig.py) with an injected fake transport — never the real paid gateway.

Covers: error classes (401/403/429/5xx/timeout/network/400), bounded retries + no retry on 401/403/400, upstream ids,
audit rows, structured output with schema validation and a capped repair loop, vision content parts, local rate
limit, status (真实可用 / 上游故障), test-env network guard, and secret scrubbing."""
from __future__ import annotations

import json

import httpx
import pytest

from app.config import settings
from app.db import SessionLocal
from app.models import AiCall
from app.services import saig

KEY = "sk-unit-fake-key-abcdefghijklmnop"


class FakeGw:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, method, url, body, timeout):
        self.calls.append({"method": method, "url": url, "body": body, "timeout": timeout})
        step = self.script.pop(0) if self.script else self.script_last
        self.script_last = step
        if isinstance(step, Exception):
            raise step
        status, data = step[0], step[1]
        headers = step[2] if len(step) > 2 else {"x-request-id": f"gw-{len(self.calls)}, up-{len(self.calls)}"}
        req = httpx.Request(method, url)
        if isinstance(data, (dict, list)):
            return httpx.Response(status, json=data, headers=headers, request=req)
        return httpx.Response(status, content=str(data).encode(), headers=headers, request=req)


def chat_ok(text):
    return (200, {"id": "resp_x", "model": "qwen4-max", "choices": [{"message": {"role": "assistant", "content": text}}], "usage": {"total_tokens": 9}})


@pytest.fixture()
def gw(monkeypatch, tmp_path):
    # local URL + injected transport: nothing leaves the machine (the fake transport answers every call)
    monkeypatch.setattr(settings, "saig_base_url", "http://127.0.0.1:7228/v1")
    monkeypatch.setattr(settings, "saig_api_key", KEY)
    monkeypatch.setattr(settings, "saig_model", "qwen4-max")
    monkeypatch.setattr(settings, "saig_vision_model", "qwen4-max")
    monkeypatch.setattr(settings, "saig_max_retries", 2)
    monkeypatch.setattr(settings, "saig_rate_per_min", 100)
    monkeypatch.setattr(saig, "_status_path", lambda: tmp_path / "saig_status.json")
    monkeypatch.setattr(saig.time, "sleep", lambda s: None)
    saig.gate.reset()
    holder = {}

    def install(script):
        f = FakeGw(script)
        saig.set_transport(f)
        holder["f"] = f
        return f

    yield install
    saig.set_transport(None)
    saig.gate.reset()


def ctx(purpose="unit"):
    return saig.CallCtx(purpose=purpose)


def test_test_env_never_reaches_real_network_without_opt_in(monkeypatch):
    monkeypatch.setattr(settings, "saig_base_url", "https://gateway.example.invalid/v1")
    monkeypatch.setattr(settings, "saig_api_key", KEY)
    monkeypatch.delenv("STREETPRINT_REAL_SAIG", raising=False)
    saig.set_transport(None)
    assert saig.configured_state() == "disabled_in_test"
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "hi"}], ctx=ctx())
    assert ei.value.kind == "disabled" and ei.value.code == "PROVIDER_DISABLED"


def test_unconfigured_is_explicit(monkeypatch):
    monkeypatch.setattr(settings, "saig_api_key", "")
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "hi"}], ctx=ctx())
    assert ei.value.code == "PROVIDER_NOT_CONFIGURED" and ei.value.status == 409


def test_chat_system_prompt_multiturn_and_ids(gw):
    f = gw([chat_ok("第二轮回答")])
    c = saig.CallCtx(purpose="unit-chat")
    res = saig.chat([{"role": "user", "content": "第一问"}, {"role": "assistant", "content": "第一答"}, {"role": "user", "content": "第二问"}],
                    ctx=c, system="你是助手")
    body = f.calls[0]["body"]
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    assert body["model"] == "qwen4-max" and f.calls[0]["url"].endswith("/chat/completions")
    assert res.text == "第二轮回答" and res.upstream_id.startswith("gw-1, up-1") and "resp_x" in res.upstream_id
    with SessionLocal() as db:
        row = db.query(AiCall).filter(AiCall.request_id == c.request_id).one()
        assert row.status == "ok" and row.kind == "chat" and row.attempts == 1 and row.upstream_request_id.startswith("gw-1")
        assert KEY not in json.dumps({k: str(getattr(row, k)) for k in ("purpose", "model", "upstream_request_id", "usage")})


@pytest.mark.parametrize("status,kind,code", [(401, "auth", "UPSTREAM_AUTH"), (403, "forbidden", "UPSTREAM_FORBIDDEN"), (400, "bad_request", "UPSTREAM_REJECTED")])
def test_non_retryable_errors_are_not_retried(gw, status, kind, code):
    f = gw([(status, {"error": {"message": f"denied {KEY}"}})] * 5)
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "x"}], ctx=ctx())
    e = ei.value
    assert e.kind == kind and e.code == code and e.attempts == 1 and len(f.calls) == 1
    assert KEY not in e.message and "HTTP %d" % status in e.message


@pytest.mark.parametrize("step,kind,code", [
    ((429, {"error": "slow down"}), "rate_limited", "UPSTREAM_RATE_LIMITED"),
    ((502, "bad gateway"), "upstream", "UPSTREAM_FAILED"),
    (httpx.ReadTimeout("t"), "timeout", "UPSTREAM_TIMEOUT"),
    (httpx.ConnectError("c"), "network", "UPSTREAM_UNAVAILABLE"),
])
def test_retryable_errors_are_bounded(gw, step, kind, code):
    f = gw([step] * 10)
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "x"}], ctx=ctx())
    assert ei.value.kind == kind and ei.value.code == code and ei.value.retryable
    assert len(f.calls) == settings.saig_max_retries + 1 == ei.value.attempts  # bounded: never infinite
    assert "共尝试 3 次" in ei.value.message


def test_retry_then_success(gw):
    f = gw([(503, "x"), chat_ok("SAIG OK")])
    res = saig.chat([{"role": "user", "content": "只回复 SAIG OK"}], ctx=ctx())
    assert res.text == "SAIG OK" and res.attempts == 2 and len(f.calls) == 2


def test_image_is_never_retried_inside_one_attempt(gw):
    f = gw([(503, "x"), (503, "x")])
    with pytest.raises(saig.SaigError) as ei:
        saig.image("p", ctx=ctx(), seed=1)
    assert len(f.calls) == 1 and ei.value.retryable  # the job queue owns image retries (max_attempts)
    assert f.calls[0]["body"]["size"] == settings.saig_image_size.lower().replace("*", "x")


SCHEMA = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}, "additionalProperties": False}


def test_structured_output_repairs_once_then_validates(gw):
    f = gw([chat_ok("不是 JSON"), chat_ok('```json\n{"a": 3}\n```')])
    out = saig.chat_json([{"role": "user", "content": "给 a"}], SCHEMA, ctx=ctx(), max_repairs=1)
    assert out["data"] == {"a": 3} and out["repairs"] == 1 and len(f.calls) == 2
    assert f.calls[0]["body"]["response_format"] == {"type": "json_object"}
    assert "上次输出不符合要求" in f.calls[1]["body"]["messages"][-1]["content"]


def test_structured_output_gives_up_after_cap(gw):
    f = gw([chat_ok('{"a": "x"}'), chat_ok('{"b": 1}'), chat_ok('{"a": 1}')])
    with pytest.raises(saig.SaigError) as ei:
        saig.chat_json([{"role": "user", "content": "给 a"}], SCHEMA, ctx=ctx(), max_repairs=1)
    assert ei.value.kind == "schema" and ei.value.code == "UPSTREAM_SCHEMA_INVALID" and len(f.calls) == 2
    assert len(ei.value.details["errors"]) == 2


def test_vision_sends_image_part(gw):
    f = gw([chat_ok('{"has_text": false, "subject_cropped": false, "note": "ok"}')])
    out = saig.vision_json("看图", b"\xff\xd8fakejpeg", {"type": "object"}, ctx=ctx())
    parts = f.calls[0]["body"]["messages"][-1]["content"]
    assert parts[0]["type"] == "text" and parts[1]["type"] == "image_url" and parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert out["data"]["note"] == "ok"


def test_local_rate_limit(gw, monkeypatch):
    monkeypatch.setattr(settings, "saig_rate_per_min", 2)
    gw([chat_ok("a"), chat_ok("b"), chat_ok("c")])
    saig.chat([{"role": "user", "content": "1"}], ctx=ctx())
    saig.chat([{"role": "user", "content": "2"}], ctx=ctx())
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "3"}], ctx=ctx())
    assert ei.value.kind == "rate_limited" and ei.value.details == {"localLimit": True}


def test_status_reflects_real_calls(gw):
    gw([chat_ok("ok")])
    assert saig.read_status()["state"] == "configured"
    saig.chat([{"role": "user", "content": "x"}], ctx=ctx())
    assert saig.read_status()["state"] == "available"
    gw([(400, {"error": "bad param"})])
    with pytest.raises(saig.SaigError):
        saig.chat([{"role": "user", "content": "x"}], ctx=ctx())
    assert saig.read_status()["state"] == "available"  # our bad request is not a gateway outage
    gw([(500, "x")] * 3)
    with pytest.raises(saig.SaigError):
        saig.chat([{"role": "user", "content": "x"}], ctx=ctx())
    st = saig.status_public()
    assert st["state"] == "upstream_error" and st["label"] == "上游故障" and st["lastError"]["code"] == "UPSTREAM_FAILED"
    assert KEY not in json.dumps(st, ensure_ascii=False, default=str)


def test_scrub_removes_key_and_signed_url_params(monkeypatch):
    monkeypatch.setattr(settings, "saig_api_key", KEY)
    s = saig.scrub(f"auth Bearer {KEY} url https://oss.example/x.png?Expires=1&OSSAccessKeyId=abc&Signature=zzz raw {KEY}")
    assert KEY not in s and "zzz" not in s and "abc" not in s and "Bearer ***" in s
