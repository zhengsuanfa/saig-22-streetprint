"""Content-addressed-ish file store under settings.files_dir. Every file row carries size + sha256 of the real bytes."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models import File, new_id, now


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def abs_path(f: File) -> Path:
    return settings.files_dir / f.rel_path


def save_bytes(
    db: Session,
    data: bytes,
    *,
    name: str,
    mime: str,
    kind: str,
    owner_id: Optional[str],
    project_id: Optional[str] = None,
    public: bool = False,
    ttl_hours: Optional[float] = None,
) -> File:
    fid = new_id("file")
    digest = sha256_bytes(data)
    rel = f"{fid[5:7]}/{fid}{Path(name).suffix.lower()}"
    path = settings.files_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    row = File(
        id=fid,
        owner_id=owner_id,
        project_id=project_id,
        kind=kind,
        name=name,
        mime=mime,
        size=len(data),
        sha256=digest,
        rel_path=rel,
        public=public,
        expires_at=(now() + timedelta(hours=ttl_hours)) if ttl_hours else None,
    )
    db.add(row)
    db.flush()
    return row


def save_path(db: Session, src: Path, **kw) -> File:
    return save_bytes(db, src.read_bytes(), **kw)


def purge_expired(db: Session) -> int:
    """Delete temporary files whose TTL passed (uploads awaiting confirmation, judge scratch)."""
    n = 0
    cutoff = datetime.now(timezone.utc)
    for f in db.query(File).filter(File.expires_at.isnot(None)).all():
        exp = f.expires_at if f.expires_at.tzinfo else f.expires_at.replace(tzinfo=timezone.utc)
        if exp < cutoff:
            p = abs_path(f)
            if p.exists():
                p.unlink()
            db.delete(f)
            n += 1
    for p in settings.tmp_dir.glob("*"):
        try:
            if p.is_file() and (datetime.now().timestamp() - p.stat().st_mtime) > 6 * 3600:
                p.unlink()
                n += 1
        except OSError:
            pass
    return n
