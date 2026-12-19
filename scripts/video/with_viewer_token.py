#!/usr/bin/env python3
"""Run a command with a short-lived token that can open one existing AI project in the dev database.

    .venv/bin/python scripts/video/with_viewer_token.py prj_xxxxxxxx -- npx playwright test -c playwright.video.config.ts 01-02

Used by the 22-01 video so it can show a project SAIG already generated earlier today, instead of paying for a new
generation. That project was created in a throwaway browser session, so this issues a 30-minute AccessToken for its
owner (the same mechanism as scripts/replay_real02.py and the judge runner), passes it to the command as
VIDEO_AI_PROJECT / VIDEO_AI_TOKEN without printing it, and deletes it afterwards.
Only for the local dev database; refuses demo owners and any other environment.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("STREETPRINT_ENV", "dev")
os.environ.setdefault("STREETPRINT_DATA_DIR", str(ROOT / "var/dev"))


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 3 or not args[0].startswith("prj_") or args[1] != "--":
        print(__doc__)
        return 2
    pid, cmd = args[0], args[2:]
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
        sys.exit("该项目不属于设计师会话，拒绝")
    tok = secrets.token_urlsafe(32)
    th = token_hash(tok)
    db.add(AccessToken(token_hash=th, owner_id=owner.id, purpose="video-viewer", expires_at=now() + timedelta(minutes=30)))
    db.commit()
    env = {**os.environ, "VIDEO_AI_PROJECT": pid, "VIDEO_AI_TOKEN": tok, "PATH": f"{Path.home()}/.local/node/bin:{os.environ['PATH']}"}
    try:
        return subprocess.run(cmd, cwd=ROOT / "frontend", env=env).returncode
    finally:
        tok = ""
        db.query(AccessToken).filter(AccessToken.token_hash == th).delete()
        db.commit()
        db.close()
        print("临时令牌已删除")


if __name__ == "__main__":
    raise SystemExit(main())
