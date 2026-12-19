"""Real-service checks for SAIG (authorised use only). Run: scripts/sp test-real.

Call budget per run: 1 GET /models (free list), 1 ping chat, 1 multi-turn chat, 1-2 structured chats, 1 image + 1-2 vision,
1 deliberate wrong-key request (expected 401, never billed). Without configuration every test reports BLOCKED (skip)."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.config import settings

pytestmark = pytest.mark.real

BLOCKED = ("BLOCKED: SAIG 未配置。补测步骤：在仓库根 .env 填写 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL / SAIG_IMAGE_MODEL（获授权后），"
           "再运行 scripts/sp test-real")


@pytest.fixture(autouse=True)
def _need_config():
    if not settings.saig_configured:
        pytest.skip(BLOCKED)


def _designer(client):
    r = client.post("/api/v1/sessions", json={"label": "test-real"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_01_models_listed(app_client, record):
    b = app_client.get("/api/v1/ai/status", params={"probe": "true"}).json()
    assert b["probe"]["ok"] is True, b["probe"]
    assert b["probe"]["textModelListed"] and b["probe"]["imageModelListed"], b["probe"]
    record("models", {k: b["probe"][k] for k in ("modelCount", "textModelListed", "imageModelListed", "visionModelListed")})


def test_02_ping_saig_ok(app_client, record):
    r = app_client.post("/api/v1/ai/ping", headers=_designer(app_client))
    assert r.status_code == 200, r.text
    b = r.json()
    record("ping", {k: b[k] for k in ("ok", "reply", "model", "requestId", "saigRequestId", "upstreamRequestId", "latencyMs", "attempts")})
    assert b["reply"] == "SAIG OK" and b["ok"] is True
    assert app_client.get("/api/v1/ai/status").json()["state"] == "available"


def test_03_multiturn_with_system_prompt(app_client, record):
    body = {"system": "你是简洁的助手，只输出要求的内容。", "maxTokens": 8, "temperature": 0,
            "messages": [{"role": "user", "content": "请记住数字 7。只回复：好"}, {"role": "assistant", "content": "好"},
                         {"role": "user", "content": "我刚才让你记住的数字是几？只回复阿拉伯数字"}]}
    r = app_client.post("/api/v1/ai/chat", json=body, headers=_designer(app_client))
    assert r.status_code == 200, r.text
    record("multiturn", {"reply": r.json()["text"].strip(), "turns": r.json()["turns"], "upstreamRequestId": r.json()["upstreamRequestId"]})
    assert r.json()["text"].strip() == "7"


def test_04_structured_brief(app_client, record):
    h = _designer(app_client)
    p = app_client.post("/api/v1/projects", json={"theme": "黎黄陂路", "location": "武汉 · 江岸区", "motifs": ["红砖"], "preserveArchitecture": True}, headers=h).json()
    r = app_client.post(f"/api/v1/ai/projects/{p['id']}/brief", headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    record("brief", {"repairs": b["repairs"], "motifs": b["suggestion"]["motifs"], "calls": len(b["calls"])})
    assert 3 <= len(b["suggestion"]["motifs"]) <= 6 and set(b["suggestion"]["styleNotes"]) == {"A", "B", "C"}


def test_05_one_real_ai_design_is_print_ready_resolution(record):
    from app.services import geometry as G
    from app.services import providers, saig

    ctx = saig.CallCtx(purpose="test-real:image")
    res = providers.run_saig("A", providers.build_prompt("A", "巴公房子", ["红砖", "转角塔楼"], "", "", True), 12345, ctx)
    meta = res.meta["ai_meta"]
    raw = Image.open(io.BytesIO(res.meta["raw_png"]))
    assert res.ai_generated is True and res.provider == "saig" and res.request_id
    assert raw.size == tuple(meta["raw"]["px"]) and min(raw.size) >= 1024
    assert meta["compose"]["upscaled"] is False and meta["compose"]["aiScale"] == 1.0
    ppi = {}
    for d in G.DEFAULT_SPECS:
        spec = G.validate_spec(dict(d))
        placed = G.place(spec, res.image.size[0], res.image.size[1], G.Transform())
        ppi[spec.product] = round(placed.effective_ppi, 1)
    record("image", {"rawPx": meta["raw"]["px"], "masterPx": list(res.image.size), "model": res.model_version, "upstreamRequestId": res.request_id,
                     "effectivePpiAtDefault": ppi, "visionCheck": meta["visionCheck"]})
    # honest bound: master px / placed mm; AI pixels never upscaled, so this is the AI content's real resolution
    assert all(v >= 300 for v in ppi.values()), ppi


def test_06_wrong_key_is_classified_401_and_not_retried(record, monkeypatch):
    """Through our own client with a deliberately wrong key: the real gateway must answer 401/403, we must not retry."""
    from app.services import saig

    monkeypatch.setattr(settings, "saig_api_key", "sk-deliberately-wrong-key-000000")
    with pytest.raises(saig.SaigError) as ei:
        saig.chat([{"role": "user", "content": "x"}], ctx=saig.CallCtx(purpose="test-real:wrong-key"), max_tokens=1)
    e = ei.value
    record("wrongKey", {"httpStatus": e.http_status, "kind": e.kind, "code": e.code, "attempts": e.attempts, "message": e.message})
    assert e.kind in ("auth", "forbidden") and e.attempts == 1 and not e.retryable
