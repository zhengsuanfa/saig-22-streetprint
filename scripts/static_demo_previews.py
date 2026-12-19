#!/usr/bin/env python3
"""Display previews for print masters that are too large for the public static demo.

    .venv/bin/python scripts/static_demo_previews.py

Run after frontend/scripts/capture-static-demo.mjs. For every image FileRef in frontend/static-demo/demo/api/*.json whose
original was not copied (url points to /demo/missing/…), this writes a scaled-down JPEG (long edge 1600 px) from the
real file in the dev data directory and points only the display `url` at it. `downloadUrl` stays "missing", so the
static client says the original is available locally — the preview is never offered as the print original.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("STREETPRINT_ENV", "dev")
os.environ.setdefault("STREETPRINT_DATA_DIR", str(ROOT / "var/dev"))
DEMO = ROOT / "frontend/static-demo/demo"
MISSING = "/demo/missing/api/v1/files/"


def main() -> int:
    from PIL import Image
    from app.db import SessionLocal
    from app.models import File
    from app.services.storage import abs_path

    db = SessionLocal()
    made: dict[str, str] = {}

    def preview(fid: str) -> str | None:
        if fid in made:
            return made[fid]
        f = db.get(File, fid)
        if f is None or not f.mime.startswith("image/"):
            return None
        im = Image.open(abs_path(f)).convert("RGB")
        im.thumbnail((1600, 1600))
        out = DEMO / "files" / f"{fid}.preview.jpg"
        im.save(out, "JPEG", quality=84, optimize=True)
        made[fid] = f"/demo/files/{out.name}"
        return made[fid]

    def walk(x):
        if isinstance(x, dict):
            u = x.get("url")
            if isinstance(u, str) and u.startswith(MISSING) and str(x.get("mime", "")).startswith("image/"):
                p = preview(u[len(MISSING):])
                if p:
                    x["url"] = p
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for p in sorted((DEMO / "api").glob("*.json")):
        data = json.loads(p.read_text("utf-8"))
        walk(data)
        p.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    db.close()
    size = sum((DEMO / "files" / Path(v).name).stat().st_size for v in made.values())
    print(f"预览图 {len(made)} 张，{size / 1e6:.1f} MB（只替换显示地址；原图下载仍提示本地运行可得）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
