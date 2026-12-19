"""Test helpers: API shortcuts, inline job driving and *independent* PDF inspection (pypdf / pypdfium2, never ReportLab)."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "docs" / "fixtures"
PT_PER_MM = 72.0 / 25.4
TERMINAL = ("succeeded", "failed", "cancelled")

PRODUCT_LABEL = {"postcard": "明信片", "tote-print": "帆布袋印花区", "magnet": "冰箱贴"}


# ------------------------------------------------------------------ fixtures from the hand-off package

def print_spec() -> Dict[str, Dict]:
    return {s["id"]: s for s in json.loads((FIXTURES / "print-spec.json").read_text(encoding="utf-8"))}


def briefs() -> List[Dict]:
    return json.loads((FIXTURES / "briefs.json").read_text(encoding="utf-8"))


def cases() -> List[Dict]:
    return json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))


def read_csv_text(text: str) -> List[List[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def sources_template_header() -> List[str]:
    return read_csv_text((FIXTURES / "sources-template.csv").read_text(encoding="utf-8"))[0]


def expected_manifest() -> List[Dict[str, str]]:
    rows = read_csv_text((FIXTURES / "expected-manifest.csv").read_text(encoding="utf-8"))
    return [dict(zip(rows[0], r)) for r in rows[1:] if r]


# ------------------------------------------------------------------ API shortcuts

def auth(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def new_designer(client, label: str = "pytest") -> Dict[str, str]:
    r = client.post("/api/v1/sessions", json={"label": label})
    assert r.status_code == 201, r.text
    return auth(r.json()["token"])


def new_demo(client) -> Tuple[Dict[str, str], Dict]:
    r = client.post("/api/v1/demo-sessions")
    assert r.status_code == 201, r.text
    body = r.json()
    return auth(body["token"]), body


def create_project(client, h, theme: str, motifs: Optional[List[str]] = None, preserve: bool = True, **extra) -> Dict:
    body = {"theme": theme, "location": "武汉 · 江岸区", "motifs": motifs or [], "preserveArchitecture": preserve, **extra}
    r = client.post("/api/v1/projects", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def drive(job_id: str, timeout: float = 180.0) -> str:
    """Run one queued job inline with the real worker code path until it reaches a terminal state.

    Retries scheduled with backoff are honoured (we wait until next_run_at is due, then claim again)."""
    from app.db import SessionLocal
    from app.models import Job
    from app.services import jobs as J
    from app.worker import handlers, run_one

    table = handlers()
    t0 = time.time()
    with SessionLocal() as db:
        while True:
            db.expire_all()
            j = db.get(Job, job_id)
            assert j is not None, job_id
            if j.status in TERMINAL:
                return j.status
            if time.time() - t0 > timeout:
                raise AssertionError(f"job {job_id} still {j.status} after {timeout}s")
            if j.status == "queued":
                got = J.claim_specific(db, job_id, "pytest-inline")
                if got is not None:
                    run_one(db, got, table)
                    continue
            time.sleep(0.2)


def get_job(client, h, job_id: str) -> Dict:
    r = client.get(f"/api/v1/jobs/{job_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def generate(client, h, pid: str, provider: str = "procedural", simulate: Optional[str] = None, run: bool = True) -> Tuple[Dict, Dict]:
    body = {"provider": provider}
    if simulate:
        body["simulate"] = simulate
    r = client.post(f"/api/v1/projects/{pid}/generations", json=body, headers=h)
    assert r.status_code == 202, r.text
    gen = r.json()
    if not run:
        return gen["revision"], gen["job"]
    drive(gen["job"]["id"])
    rev = client.get(f"/api/v1/revisions/{gen['revision']['id']}", headers=h)
    assert rev.status_code == 200, rev.text
    return rev.json(), get_job(client, h, gen["job"]["id"])


def approve_reviews(client, h, pid: str, reviewer: str = "测试复核人") -> List[str]:
    """Record a human architecture review for each active version of the current revision (what a reviewer does in the UI)."""
    proj = client.get(f"/api/v1/projects/{pid}", headers=h).json()
    rev = client.get(f"/api/v1/revisions/{proj['activeRevisionId']}", headers=h).json()
    done = []
    for d in rev["designs"]:
        vid = d["activeVersionId"]
        r = client.post(f"/api/v1/versions/{vid}/reviews", headers=h,
                        json={"status": "approved", "reviewer": reviewer, "basis": "自拍现场照片 OWN-TEST 对照立面、开间与阳台形制", "notes": "pytest"})
        assert r.status_code == 201, r.text
        done.append(vid)
    return done


def export(client, h, pid: str, mode: str = "production", include_proof: bool = True) -> Dict:
    r = client.post(f"/api/v1/projects/{pid}/exports", json={"mode": mode, "includeProof": include_proof}, headers=h)
    assert r.status_code == 202, r.text
    body = r.json()
    status = drive(body["job"]["id"])
    assert status == "succeeded", get_job(client, h, body["job"]["id"])
    ex = client.get(f"/api/v1/exports/{body['export']['id']}", headers=h)
    assert ex.status_code == 200, ex.text
    return ex.json()


def download(client, url: str, h: Optional[Dict] = None) -> Tuple[bytes, Dict[str, str]]:
    r = client.get(url, headers=h or {})
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    return r.content, {k.lower(): v for k, v in r.headers.items()}


# ------------------------------------------------------------------ independent PDF inspection

def box_mm(box) -> Tuple[float, float, float, float]:
    x0, y0, x1, y1 = [float(v) for v in box]
    return (x0 / PT_PER_MM, y0 / PT_PER_MM, x1 / PT_PER_MM, y1 / PT_PER_MM)


def pdf_facts(data: bytes) -> Dict:
    """Read boxes, image sizes and text with pypdf (the generator uses ReportLab)."""
    import pypdf

    rd = pypdf.PdfReader(io.BytesIO(data))
    pg = rd.pages[0]
    media, trim, bleed = box_mm(pg.mediabox), box_mm(pg.trimbox), box_mm(pg.bleedbox)
    imgs = []
    for im in pg.images:
        imgs.append(tuple(im.image.size))
    return {
        "pages": len(rd.pages),
        "media": media,
        "trim": trim,
        "bleed": bleed,
        "trim_size": (trim[2] - trim[0], trim[3] - trim[1]),
        "bleed_size": (bleed[2] - bleed[0], bleed[3] - bleed[1]),
        "images": imgs,
        "text": pg.extract_text() or "",
        "keywords": str((rd.metadata or {}).get("/Keywords", "")),
    }


def render(data: bytes, px_per_mm: float = 6.0):
    """Render page 1 with pdfium. Returns (PIL RGB image, px_per_mm, page height in mm)."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(data)
    page = doc[0]
    scale = px_per_mm / PT_PER_MM
    img = page.render(scale=scale).to_pil().convert("RGB")
    h_mm = page.get_height() / PT_PER_MM
    page.close()
    doc.close()
    return img, px_per_mm, h_mm


def mm_rect_to_px(rect_mm, px_per_mm: float, page_h_mm: float) -> Tuple[int, int, int, int]:
    """PDF mm rect (origin bottom-left) -> image px rect (origin top-left), (left, top, right, bottom)."""
    x0, y0, x1, y1 = rect_mm
    return (int(round(x0 * px_per_mm)), int(round((page_h_mm - y1) * px_per_mm)), int(round(x1 * px_per_mm)), int(round((page_h_mm - y0) * px_per_mm)))


def is_white(p, thr: int = 248) -> bool:
    return p[0] >= thr and p[1] >= thr and p[2] >= thr


def white_fraction(img, rect_px) -> float:
    l, t, r, b = rect_px
    if r <= l or b <= t:
        return 1.0
    crop = img.crop((l, t, r, b))
    data = list(crop.getdata())
    return sum(1 for p in data if is_white(p)) / max(1, len(data))


def bleed_strips_mm(trim, bleed, inset: float = 0.4) -> Dict[str, Tuple[float, float, float, float]]:
    """The four strips between BleedBox and TrimBox (mm, PDF coords), shrunk by `inset` to avoid anti-aliased edges."""
    tx0, ty0, tx1, ty1 = trim
    bx0, by0, bx1, by1 = bleed
    i = inset
    return {
        "left": (bx0 + i, by0 + i, tx0 - i, by1 - i),
        "right": (tx1 + i, by0 + i, bx1 - i, by1 - i),
        "bottom": (tx0, by0 + i, tx1, ty0 - i),
        "top": (tx0, ty1 + i, tx1, by1 - i),
    }


def outside_bleed_nonwhite_fraction(img, bleed_mm, px_per_mm: float, page_h_mm: float, margin_mm: float = 0.5) -> float:
    """Fraction of non-white pixels in the page area outside the BleedBox (marks + slug only expected)."""
    l, t, r, b = mm_rect_to_px((bleed_mm[0] - margin_mm, bleed_mm[1] - margin_mm, bleed_mm[2] + margin_mm, bleed_mm[3] + margin_mm), px_per_mm, page_h_mm)
    W, H = img.size
    px = img.load()
    total = nonwhite = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            if l <= x < r and t <= y < b:
                continue
            total += 1
            if not is_white(px[x, y]):
                nonwhite += 1
    return nonwhite / max(1, total)


def min_px(mm: float, dpi: int = 300) -> int:
    return int(math.ceil(round(mm * dpi / 25.4, 9)))


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def open_zip(data: bytes) -> Tuple[zipfile.ZipFile, str]:
    z = zipfile.ZipFile(io.BytesIO(data))
    root = z.namelist()[0].split("/")[0]
    return z, root


# ------------------------------------------------------------------ error envelope
def assert_error(r, status: int, code: Optional[str] = None):
    assert r.status_code == status, (r.status_code, r.text[:400])
    body = r.json()
    assert set(body) == {"error"}, body
    err = body["error"]
    assert {"code", "message", "details", "requestId"} <= set(err), err
    assert err["message"], err
    rid = r.headers.get("x-request-id")
    assert rid and rid == err["requestId"], (rid, err["requestId"])
    if code:
        assert err["code"] == code, err
    return err
