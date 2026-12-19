"""Admin CLI: `python -m app.admin reset-demos` — remove every judge demo workspace (demo owners only) in this env."""
from __future__ import annotations

import sys

from .config import settings
from .db import SessionLocal
from .models import Owner
from .services.demo import wipe_owner_data


def reset_demos() -> int:
    n = 0
    with SessionLocal() as db:
        for o in db.query(Owner).filter(Owner.is_demo.is_(True)).all():
            wipe_owner_data(db, o)
            db.delete(o)
            n += 1
        db.commit()
    print(f"[{settings.env}] 已清除 {n} 个评委演示会话（不影响设计师项目与样本库）")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "reset-demos":
        raise SystemExit(reset_demos())
    print("用法: python -m app.admin reset-demos")
    raise SystemExit(1)
