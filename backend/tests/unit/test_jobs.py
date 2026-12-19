"""Unit: DB-backed job queue — backoff, retry/fail, lease recovery, cancellation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import SessionLocal
from app.models import Job, Owner, new_id, now
from app.services import jobs as J
from app.worker import run_one

OLD = datetime(2000, 1, 1, tzinfo=timezone.utc)  # sorts before every real job, so claim() sees ours first


@pytest.fixture()
def owner_id():
    with SessionLocal() as db:
        o = Owner(id=new_id("own"), role="designer", token_hash=new_id("th"), label="jobs-unit")
        db.add(o)
        db.commit()
        return o.id


def _mk(db, owner_id, **kw) -> Job:
    j = J.enqueue(db, owner_id=owner_id, kind=kw.pop("kind", "noop-unit"), payload={}, max_attempts=kw.pop("max_attempts", 3))
    for k, v in kw.items():
        setattr(j, k, v)
    db.commit()
    return j


def _give_back(db, got, mine):
    """claim() may hand us an unrelated due job left by another test: return it to the queue untouched."""
    if got is not None and got.id != mine.id:
        got.status, got.attempts, got.lease_until, got.worker_id = "queued", got.attempts - 1, None, None
        db.commit()


def test_backoff_values():
    assert J.backoff_seconds(1) == pytest.approx(2.0)
    assert J.backoff_seconds(2) == pytest.approx(3.0)
    assert J.backoff_seconds(3) == pytest.approx(4.5)
    assert J.backoff_seconds(4) == pytest.approx(6.75)
    assert J.backoff_seconds(50) == pytest.approx(J.BACKOFF_CAP)
    assert all(J.backoff_seconds(a) <= J.backoff_seconds(a + 1) for a in range(1, 20))


def test_retry_then_fail_after_max_attempts(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, max_attempts=2, status="running", attempts=1)
        J.retry_or_fail(db, j, J.RetryableError("UPSTREAM_TIMEOUT", "t/o"))
        assert j.status == "queued"
        delay = (J._aware(j.next_run_at) - now()).total_seconds()
        assert 1.0 < delay <= 2.0
        assert j.log[-1]["event"] == "retry_scheduled" and j.error["code"] == "UPSTREAM_TIMEOUT"
        j.status, j.attempts = "running", 2
        db.commit()
        J.retry_or_fail(db, j, J.RetryableError("UPSTREAM_TIMEOUT", "t/o"))
        assert j.status == "failed" and j.finished_at is not None
        assert j.log[-1]["event"] == "failed"


def test_retry_honours_a_minimum_delay(owner_id):
    """A gateway rate limit asks for a longer wait than the 2 s first backoff."""
    with SessionLocal() as db:
        j = _mk(db, owner_id, max_attempts=3, status="running", attempts=1)
        J.retry_or_fail(db, j, J.RetryableError("UPSTREAM_RATE_LIMITED", "429", delay_s=12))
        delay = (J._aware(j.next_run_at) - now()).total_seconds()
        assert j.status == "queued" and 11.0 < delay <= 12.0


def test_claim_recovers_expired_lease(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, created_at=OLD, status="running", attempts=1, worker_id="dead-worker", lease_until=now() - timedelta(seconds=5))
        got = J.claim(db, "unit-worker")
        assert got is not None and got.id == j.id, "expired lease must be reclaimed"
        assert got.status == "running" and got.attempts == 2 and got.worker_id == "unit-worker"
        assert any(e["event"] == "recovered" for e in got.log)
        assert J._aware(got.lease_until) > now()
        J.fail(db, got, "UNIT", "cleanup")


def test_claim_does_not_steal_live_lease(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, created_at=OLD, status="running", attempts=1, worker_id="alive", lease_until=now() + timedelta(seconds=60))
        got = J.claim(db, "thief")
        assert got is None or got.id != j.id
        _give_back(db, got, j)
        db.refresh(j)
        assert j.worker_id == "alive" and j.attempts == 1
        J.fail(db, j, "UNIT", "cleanup")


def test_claim_skips_not_yet_due(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, created_at=OLD, next_run_at=now() + timedelta(seconds=60))
        got = J.claim(db, "unit")
        assert got is None or got.id != j.id
        _give_back(db, got, j)
        J.request_cancel(db, j)


def test_cancel_queued_job(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id)
        J.request_cancel(db, j)
        assert j.status == "cancelled" and j.cancel_requested and j.finished_at is not None
        # a finished job is left alone
        J.request_cancel(db, j)
        assert j.status == "cancelled"


def test_cancel_running_job_is_cooperative(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, status="running", attempts=1, lease_until=now() + timedelta(seconds=30))
        J.request_cancel(db, j)
        assert j.status == "running" and j.cancel_requested
        with pytest.raises(J.Cancelled):
            J.heartbeat(db, j)
        J.mark_cancelled(db, j)
        assert j.status == "cancelled"


def test_claim_cancels_job_flagged_while_lease_expired(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, created_at=OLD, status="running", attempts=1, cancel_requested=True, lease_until=now() - timedelta(seconds=1))
        got = J.claim(db, "unit")
        assert got is None or got.id != j.id
        _give_back(db, got, j)
        db.refresh(j)
        assert j.status == "cancelled"


def test_claim_fails_job_over_max_attempts(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, created_at=OLD, max_attempts=2, status="running", attempts=2, lease_until=now() - timedelta(seconds=1))
        got = J.claim(db, "unit")
        assert got is None or got.id != j.id
        _give_back(db, got, j)
        db.refresh(j)
        assert j.status == "failed" and j.error["code"] == "MAX_ATTEMPTS"


def test_manual_retry_resets_attempts(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, status="failed", attempts=3)
        J.manual_retry(db, j)
        assert j.status == "queued" and j.attempts == 0 and not j.cancel_requested
        J.request_cancel(db, j)


def test_unknown_kind_fails_cleanly(owner_id):
    with SessionLocal() as db:
        j = _mk(db, owner_id, kind="no-such-kind", status="running", attempts=1)
        run_one(db, j, {})
        assert j.status == "failed" and j.error["code"] == "UNKNOWN_KIND"


def test_retryable_handler_goes_through_backoff(owner_id):
    def boom(db, job):
        raise J.RetryableError("UPSTREAM_FAILED", "HTTP 503")

    with SessionLocal() as db:
        j = _mk(db, owner_id, kind="boom", status="running", attempts=1, max_attempts=2)
        run_one(db, j, {"boom": boom})
        assert j.status == "queued" and j.error["code"] == "UPSTREAM_FAILED"
        j.status, j.attempts = "running", 2
        db.commit()
        run_one(db, j, {"boom": boom})
        assert j.status == "failed"


def test_unexpected_exception_is_sanitised(owner_id):
    def crash(db, job):
        raise ValueError("secret-path /Users/x token sp_abcdefghijk")

    with SessionLocal() as db:
        j = _mk(db, owner_id, kind="crash", status="running", attempts=1)
        run_one(db, j, {"crash": crash})
        assert j.status == "failed" and j.error["code"] == "INTERNAL"
        assert "secret" not in j.error["message"] and "sp_" not in j.error["message"]
