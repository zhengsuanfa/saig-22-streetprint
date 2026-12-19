"""Job worker process: `python -m app.worker`. Claims jobs with a lease, writes heartbeats, purges expired temp files."""
from __future__ import annotations

import logging
import os
import signal
import socket
import time
import traceback

from .config import settings
from .db import SessionLocal
from .models import WorkerHeartbeat, now
from .services import jobs as J
from .services.storage import purge_expired

log = logging.getLogger("streetprint.worker")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
_stop = False


def _handle_stop(*_):
    global _stop
    _stop = True


def handlers():
    from .services.exporter import execute_export_job
    from .services.generation import execute_generate_job
    from .services.judge import execute_judge_job

    return {"generate": execute_generate_job, "export": execute_export_job, "judge_run": execute_judge_job}


def run_one(db, job, table) -> None:
    fn = table.get(job.kind)
    if fn is None:
        J.fail(db, job, "UNKNOWN_KIND", f"未知任务类型 {job.kind}")
        return
    try:
        result = fn(db, job)
        db.refresh(job)
        if job.status == "running":
            J.succeed(db, job, result or {})
    except J.Cancelled:
        db.rollback()
        db.refresh(job)
        J.mark_cancelled(db, job)
        _cancel_followups(db, job)
    except J.RetryableError as e:
        db.rollback()
        db.refresh(job)
        J.retry_or_fail(db, job, e)
        if job.status == "failed":
            _fail_followups(db, job, e.code, e.message)
    except J.FatalError as e:
        db.rollback()
        db.refresh(job)
        J.fail(db, job, e.code, e.message, e.details)
        _fail_followups(db, job, e.code, e.message)
    except Exception as e:  # unexpected: fail fast with a sanitized message
        db.rollback()
        db.refresh(job)
        log.error("job %s crashed: %s", job.id, traceback.format_exc(limit=3))
        J.fail(db, job, "INTERNAL", f"任务内部错误：{type(e).__name__}")
        _fail_followups(db, job, "INTERNAL", type(e).__name__)


def _fail_followups(db, job, code, message) -> None:
    from .models import DesignVersion, Export, Revision

    if job.kind == "generate":
        for vid in (job.payload or {}).get("version_ids", []):
            v = db.get(DesignVersion, vid)
            if v and v.status == "pending":
                v.status = "failed"
                v.error = {"code": code, "message": message}
        rev = db.get(Revision, (job.payload or {}).get("revision_id"))
        if rev and rev.status in ("queued", "running"):
            rev.status = "failed"
    elif job.kind == "export":
        ex = db.get(Export, (job.payload or {}).get("export_id"))
        if ex and ex.status in ("queued", "running"):
            ex.status = "failed"
    db.commit()


def _cancel_followups(db, job) -> None:
    from .models import DesignVersion, Export

    if job.kind == "generate":
        for vid in (job.payload or {}).get("version_ids", []):
            v = db.get(DesignVersion, vid)
            if v and v.status == "pending":
                v.status = "cancelled"
    elif job.kind == "export":
        ex = db.get(Export, (job.payload or {}).get("export_id"))
        if ex and ex.status in ("queued", "running"):
            ex.status = "cancelled"
    db.commit()


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    table = handlers()
    log.info("worker %s started env=%s data=%s", worker_id, settings.env, settings.data_dir)
    last_hb = 0.0
    last_purge = 0.0
    while not _stop:
        db = SessionLocal()
        try:
            t = time.time()
            if t - last_hb > 3:
                hb = db.get(WorkerHeartbeat, worker_id) or WorkerHeartbeat(worker_id=worker_id, env=settings.env, pid=os.getpid())
                hb.seen_at = now()
                db.merge(hb)
                db.commit()
                last_hb = t
            if t - last_purge > 600:
                n = purge_expired(db)
                db.commit()
                if n:
                    log.info("purged %d expired temp files", n)
                last_purge = t
            job = J.claim(db, worker_id)
            if job is None:
                db.close()
                time.sleep(0.4)
                continue
            log.info("job %s kind=%s attempt=%d", job.id, job.kind, job.attempts)
            run_one(db, job, table)
        except Exception:
            log.error("worker loop error: %s", traceback.format_exc(limit=3))
            time.sleep(1)
        finally:
            db.close()
    with SessionLocal() as db:
        hb = db.get(WorkerHeartbeat, worker_id)
        if hb:
            db.delete(hb)
            db.commit()
    log.info("worker %s stopped", worker_id)


if __name__ == "__main__":
    main()
