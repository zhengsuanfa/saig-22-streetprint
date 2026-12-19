"""Real-service session (scripts/sp test-real). Isolated data dir (var/test-real/run-*), STREETPRINT_ENV=test with the
explicit STREETPRINT_REAL_SAIG=1 opt-in, SAIG_* read from the gitignored .env. Writes a redacted evidence summary
(call counts, ids, latencies — never keys or prompts) to evidence/saig/."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("STREETPRINT_ENV", "test")
os.environ.setdefault("STREETPRINT_REAL_SAIG", "1")
os.environ.setdefault("STREETPRINT_DATA_DIR", str(REPO_ROOT / "var" / "test-real" / f"run-{time.strftime('%Y%m%d-%H%M%S')}"))
os.environ.pop("STREETPRINT_IGNORE_DOTENV", None)
Path(os.environ["STREETPRINT_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO_ROOT / "backend"))

import pytest  # noqa: E402

from app.config import settings  # noqa: E402

assert settings.env == "test" and "test-real" in str(settings.data_dir), settings.data_dir

from app import seed  # noqa: E402

seed.migrate()

RESULTS = {}


@pytest.fixture(scope="session")
def app_client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="http://streetprint.test") as c:
        yield c


@pytest.fixture(scope="session")
def record():
    def put(name, value):
        RESULTS[name] = value

    return put


def pytest_sessionfinish(session, exitstatus):
    if not settings.saig_configured:
        return
    from app.db import SessionLocal
    from app.models import AiCall
    from app.services.saig import scrub

    with SessionLocal() as db:
        rows = db.query(AiCall).order_by(AiCall.created_at).all()
        calls = [{"kind": r.kind, "purpose": r.purpose, "model": r.model, "status": r.status, "httpStatus": r.http_status, "errorKind": r.error_kind,
                  "attempts": r.attempts, "latencyMs": r.latency_ms, "saigRequestId": r.request_id, "upstreamRequestId": r.upstream_request_id,
                  "usage": r.usage, "at": r.created_at.isoformat()} for r in rows]
    out_dir = Path(os.environ.get("SAIG_EVIDENCE_DIR") or (REPO_ROOT / "evidence" / "saig"))
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "what": "scripts/sp test-real 后端真实联调（TestClient → 本后端 → SAIG）",
        "env": settings.env, "dataDir": str(settings.data_dir.relative_to(REPO_ROOT)), "exitStatus": int(exitstatus),
        "models": {"text": settings.saig_model, "vision": settings.saig_vision_model, "image": settings.saig_image_model, "imageSize": settings.saig_image_size},
        "requestsTotal": len(calls), "requestsOk": sum(1 for c in calls if c["status"] == "ok"),
        "byKind": {k: sum(1 for c in calls if c["kind"] == k) for k in sorted({c["kind"] for c in calls})},
        "note": "requests = 发往 SAIG 的 HTTP 请求（含 1 次故意用错误密钥的 401 分类验证、1 次免费 /models 列表）；表内无密钥、无提示词全文",
        "results": RESULTS, "calls": calls,
    }
    text = scrub(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    (out_dir / "test-real-backend.json").write_text(text, "utf-8")
