"""DB-backed recoverable job queue. A separate worker process claims jobs with a lease; expired leases are reclaimed
after a crash/restart. Retryable failures back off exponentially; cancellation is cooperative."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import Job, new_id, now

import os as _os

LEASE_SECONDS = int(_os.environ.get("STREETPRINT_LEASE_SECONDS", "45"))
BACKOFF_BASE = 1.5
BACKOFF_CAP = 30.0
ACTIVE = ("queued", "running")


class RetryableError(Exception):
    """Upstream timeout / 429 / 5xx: the job will be retried with backoff."""

    def __init__(self, code: str, message: str, simulated: bool = False, delay_s: Optional[float] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.simulated = simulated
        self.delay_s = delay_s  # minimum wait before the next attempt (e.g. upstream rate limit / Retry-After)


class FatalError(Exception):
    def __init__(self, code: str, message: str, details: Optional[Any] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class Cancelled(Exception):
    pass


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def log(job: Job, event: str, **data: Any) -> None:
    entries = list(job.log or [])
    entries.append({"t": now().isoformat(), "event": event, **data})
    job.log = entries[-200:]


def enqueue(
    db: Session,
    *,
    owner_id: str,
    kind: str,
    payload: Dict[str, Any],
    project_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    dedupe_key: Optional[str] = None,
    max_attempts: int = 3,
) -> Job:
    job = Job(
        id=new_id("job"),
        owner_id=owner_id,
        project_id=project_id,
        kind=kind,
        payload=payload,
        idempotency_key=idempotency_key,
        dedupe_key=dedupe_key,
        max_attempts=max_attempts,
        status="queued",
        next_run_at=now(),
        log=[],
    )
    log(job, "queued", kind=kind)
    db.add(job)
    db.flush()
    return job


def find_idempotent(db: Session, owner_id: str, key: Optional[str]) -> Optional[Job]:
    if not key:
        return None
    return db.query(Job).filter(Job.owner_id == owner_id, Job.idempotency_key == key).first()


def find_active_duplicate(db: Session, owner_id: str, dedupe_key: str) -> Optional[Job]:
    return (
        db.query(Job)
        .filter(Job.owner_id == owner_id, Job.dedupe_key == dedupe_key, Job.status.in_(ACTIVE))
        .order_by(Job.created_at.desc())
        .first()
    )


def claim(db: Session, worker_id: str) -> Optional[Job]:
    t = now()
    candidates: List[Job] = (
        db.query(Job)
        .filter(
            or_(
                (Job.status == "queued") & (Job.next_run_at <= t),
                (Job.status == "running") & (Job.lease_until < t),
            )
        )
        .order_by(Job.created_at.asc())
        .limit(5)
        .all()
    )
    for job in candidates:
        prev_status, prev_lease = job.status, job.lease_until
        q = db.query(Job).filter(Job.id == job.id, Job.status == prev_status)
        if prev_status == "running":
            q = q.filter(Job.lease_until == prev_lease)
        n = q.update(
            {
                Job.status: "running",
                Job.lease_until: t + timedelta(seconds=LEASE_SECONDS),
                Job.worker_id: worker_id,
                Job.attempts: Job.attempts + 1,
                Job.started_at: job.started_at or t,
            },
            synchronize_session=False,
        )
        db.commit()
        if n == 1:
            db.refresh(job)
            if prev_status == "running":
                log(job, "recovered", note="上一个 worker 租约过期，任务被重新领取", previous_worker=job.worker_id)
            if job.cancel_requested:
                job.status = "cancelled"
                job.finished_at = now()
                log(job, "cancelled")
                db.commit()
                continue
            if job.attempts > job.max_attempts:
                job.status = "failed"
                job.finished_at = now()
                job.error = job.error or {"code": "MAX_ATTEMPTS", "message": "超过最大重试次数"}
                log(job, "failed", reason="max_attempts")
                db.commit()
                continue
            log(job, "started", attempt=job.attempts, worker=worker_id)
            db.commit()
            return job
    return None


def claim_specific(db: Session, job_id: str, worker_id: str) -> Optional[Job]:
    """Claim one particular queued+due job (used by the judge runner to drive the sub-jobs it created)."""
    t = now()
    n = (
        db.query(Job)
        .filter(Job.id == job_id, Job.status == "queued", Job.next_run_at <= t)
        .update({Job.status: "running", Job.lease_until: t + timedelta(seconds=LEASE_SECONDS), Job.worker_id: worker_id, Job.attempts: Job.attempts + 1}, synchronize_session=False)
    )
    db.commit()
    if n != 1:
        return None
    job = db.get(Job, job_id)
    db.refresh(job)
    if job.started_at is None:
        job.started_at = t
    log(job, "started", attempt=job.attempts, worker=worker_id)
    db.commit()
    return job


def heartbeat(db: Session, job: Job, progress: Optional[float] = None) -> None:
    db.refresh(job)
    if job.cancel_requested:
        raise Cancelled()
    job.lease_until = now() + timedelta(seconds=LEASE_SECONDS)
    if progress is not None:
        job.progress = progress
    db.commit()


def succeed(db: Session, job: Job, result: Dict[str, Any]) -> None:
    job.status = "succeeded"
    job.result = result
    job.progress = 1.0
    job.error = None
    job.finished_at = now()
    job.lease_until = None
    log(job, "succeeded")
    db.commit()


def backoff_seconds(attempt: int) -> float:
    return min(BACKOFF_CAP, BACKOFF_BASE ** max(0, attempt - 1) * 2.0)


def retry_or_fail(db: Session, job: Job, err: RetryableError) -> None:
    job.error = {"code": err.code, "message": err.message, "simulated": err.simulated, "attempt": job.attempts}
    if job.attempts < job.max_attempts:
        delay = max(backoff_seconds(job.attempts), float(getattr(err, "delay_s", None) or 0))
        job.status = "queued"
        job.next_run_at = now() + timedelta(seconds=delay)
        job.lease_until = None
        log(job, "retry_scheduled", code=err.code, message=err.message, delay_s=round(delay, 2), simulated=err.simulated)
    else:
        job.status = "failed"
        job.finished_at = now()
        job.lease_until = None
        log(job, "failed", code=err.code, message=err.message)
    db.commit()


def fail(db: Session, job: Job, code: str, message: str, details: Any = None) -> None:
    job.status = "failed"
    job.error = {"code": code, "message": message, "details": details}
    job.finished_at = now()
    job.lease_until = None
    log(job, "failed", code=code, message=message)
    db.commit()


def mark_cancelled(db: Session, job: Job) -> None:
    job.status = "cancelled"
    job.finished_at = now()
    job.lease_until = None
    log(job, "cancelled")
    db.commit()


def request_cancel(db: Session, job: Job) -> Job:
    if job.status in ("succeeded", "failed", "cancelled"):
        return job
    job.cancel_requested = True
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = now()
        log(job, "cancelled", by="user")
    else:
        log(job, "cancel_requested")
    db.commit()
    return job


def manual_retry(db: Session, job: Job) -> Job:
    """Re-queue a failed/cancelled job (user-triggered). Already-finished sub-results are skipped by the handler."""
    job.status = "queued"
    job.cancel_requested = False
    job.attempts = 0
    job.next_run_at = now()
    job.finished_at = None
    log(job, "manual_retry")
    db.commit()
    return job
