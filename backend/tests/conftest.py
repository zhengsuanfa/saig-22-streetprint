"""Shared pytest setup for 街印 StreetPrint backend tests.

Isolation: env vars are set BEFORE the app is imported, so `app.config.settings` points at a test-only data dir
(SQLite DB, files, secret key). Nothing here touches var/dev or another project's backend.
"""
from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"

os.environ["STREETPRINT_ENV"] = "test"
os.environ["STREETPRINT_IGNORE_DOTENV"] = "1"
# a configured AI gateway must never leak into the test env from the developer's shell
for _k in ("SAIG_BASE_URL", "SAIG_API_KEY", "VOLC_ARK_API_KEY", "STREETPRINT_ADMIN_TOKEN", "STREETPRINT_ALLOW_JUDGE_AI"):
    os.environ.pop(_k, None)
if not os.environ.get("STREETPRINT_DATA_DIR"):
    os.environ["STREETPRINT_DATA_DIR"] = str(REPO_ROOT / "var" / "test-pytest" / f"run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}")
Path(os.environ["STREETPRINT_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest  # noqa: E402

from app.config import settings  # noqa: E402

assert settings.env == "test" and "test" in str(settings.data_dir), settings.data_dir

from app import seed  # noqa: E402

seed.migrate()

from app.db import SessionLocal  # noqa: E402
from app.services.demo import ensure_samples  # noqa: E402

with SessionLocal() as _db:
    ensure_samples(_db, settings.master_px)


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return settings.data_dir


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture(scope="session")
def app_client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="http://streetprint.test") as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    from app.api.deps import limiter

    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture()
def designer(app_client):
    """A fresh designer session: returns Authorization headers."""
    from tests.helpers import new_designer

    return new_designer(app_client, label=f"pytest-{uuid.uuid4().hex[:6]}")
