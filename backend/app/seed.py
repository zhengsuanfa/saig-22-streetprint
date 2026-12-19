"""`python -m app.seed`: apply migrations, verify font, create the sample library (procedural, flagged as samples)."""
from __future__ import annotations

import sys

from alembic import command
from alembic.config import Config

from .config import BACKEND_ROOT, FONT_PATH, FONT_SHA256, settings
from .services.storage import sha256_path


def migrate() -> None:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    command.upgrade(cfg, "head")


def main() -> int:
    if not FONT_PATH.exists() or sha256_path(FONT_PATH) != FONT_SHA256:
        print("字体缺失或校验失败：", FONT_PATH, file=sys.stderr)
        return 2
    migrate()
    from .db import SessionLocal
    from .services.demo import ensure_samples

    with SessionLocal() as db:
        out = ensure_samples(db, settings.master_px)
    print(f"[{settings.env}] 数据库 {settings.db_path} 已迁移；样本库：{', '.join(out) or '无'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
