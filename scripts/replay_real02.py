#!/usr/bin/env python3
"""Replay the browser part of REAL-02 on the project it already generated with SAIG (no new gateway calls).

    .venv/bin/python scripts/replay_real02.py prj_xxxxxxxx

Needs the dev stack (scripts/sp start). REAL-02 ran in a throwaway browser session, so this script issues a
30-minute access token for that project's owner in the dev database (the same short-lived AccessToken mechanism the
judge runner uses), passes it to Playwright through the environment without printing it, and deletes it afterwards.
Only for the local dev database; refuses test/demo owners and any other environment.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("STREETPRINT_ENV", "dev")
os.environ.setdefault("STREETPRINT_DATA_DIR", str(ROOT / "var/dev"))


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("prj_"):
        print(__doc__)
        return 2
    pid = sys.argv[1]
    from app.config import settings
    from app.db import SessionLocal
    from app.api.deps import token_hash
    from app.models import AccessToken, Owner, Project, now

    if settings.env != "dev":
        sys.exit("只用于开发库（STREETPRINT_ENV=dev）")
    db = SessionLocal()
    proj = db.get(Project, pid)
    if proj is None:
        sys.exit(f"开发库里没有项目 {pid}")
    owner = db.get(Owner, proj.owner_id)
    if owner is None or owner.role != "designer" or owner.is_demo:
        sys.exit("该项目不属于设计师会话，拒绝复放")
    tok = secrets.token_urlsafe(32)
    th = token_hash(tok)
    db.add(AccessToken(token_hash=th, owner_id=owner.id, purpose="real02-replay", expires_at=now() + timedelta(minutes=30)))
    db.commit()
    env = {**os.environ, "SAIG_REAL_REPLAY_PROJECT": pid, "SAIG_REAL_REPLAY_TOKEN": tok, "PATH": f"{Path.home()}/.local/node/bin:{os.environ['PATH']}"}
    try:
        r = subprocess.run(["npx", "playwright", "test", "-c", "playwright.real.config.ts", "business-replay.spec.ts"], cwd=ROOT / "frontend", env=env)
        return r.returncode
    finally:
        tok = ""
        db.query(AccessToken).filter(AccessToken.token_hash == th).delete()
        db.commit()
        db.close()
        print("临时令牌已删除")


if __name__ == "__main__":
    raise SystemExit(main())
