"""Judge case runner. Each case is executed through the real HTTP API (in-process ASGI client, same routes, auth and
validation as the browser) inside the caller's isolated demo workspace. Execution records raw facts first; scoring is
a separate pass that compares those facts with the case's written expectation. Nothing here feeds business logic.

Independent checks use pypdf (the generator uses ReportLab) to read TrimBox/BleedBox and image sizes.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import time
import zipfile
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..config import APP_VERSION, FIXTURES_DIR, settings
from ..models import Job, JudgeRun, Owner, Project, now
from . import jobs as J

TERMINAL = ("succeeded", "failed", "cancelled")
REDACT_KEYS = {"token", "sig", "authorization"}

CASE_META = {
    "22-01": {"automation": "partial", "note": "三套独立 ID 与构图差异自动核验；建筑关键构造需人工对照"},
    "22-02": {"automation": "auto", "note": "新任务/新版本/旧版本可回退自动核验"},
    "22-03": {"automation": "auto", "note": "pypdf 独立读取 TrimBox/BleedBox"},
    "22-04": {"automation": "auto", "note": "pypdf 独立读取 TrimBox/BleedBox"},
    "22-05": {"automation": "auto", "note": "pypdf 独立读取 TrimBox/BleedBox"},
    "22-06": {"automation": "auto", "note": "清空一条来源证据后申请正式导出，期望被阻止，随后恢复"},
    "22-07": {"automation": "auto", "note": "非法规格应 422，且旧版不被覆盖、不产生文件"},
    "22-08": {"automation": "auto", "note": "正式包解压核对 9 份 PDF、清单、来源表、校验和；原貌未复核时为阻塞"},
}


def load_cases() -> List[Dict]:
    return json.loads((FIXTURES_DIR / "cases.json").read_text(encoding="utf-8"))


def _red(obj: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "…"
    if isinstance(obj, dict):
        return {k: ("***" if k.lower() in REDACT_KEYS else _red(v, depth + 1)) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        out = [_red(x, depth + 1) for x in obj[:12]]
        if len(obj) > 12:
            out.append(f"…（共 {len(obj)} 项）")
        return out
    if isinstance(obj, str):
        s = re.sub(r"sig=[0-9a-f]+", "sig=***", obj)
        s = re.sub(r"sp_[A-Za-z0-9_\-]{6,}", "sp_***", s)
        return s if len(s) < 400 else s[:400] + "…"
    return obj


class Runner:
    def __init__(self, db: Session, owner: Owner, token: str, run: JudgeRun, job: Job, worker_id: str):
        from fastapi.testclient import TestClient

        from ..main import app

        self.db = db
        self.owner = owner
        self.run = run
        self.job = job
        self.worker_id = worker_id
        self.client = TestClient(app, base_url="http://streetprint.local")
        self.headers = {"Authorization": f"Bearer {token}"}
        self.steps: List[Dict] = []
        self.artifacts: List[Dict] = []

    def call(self, method: str, path: str, note: str = "", raw: bool = False, **kw) -> Tuple[int, Any, Dict]:
        t0 = time.time()
        at = datetime.now(timezone.utc).isoformat()
        headers = dict(self.headers)
        headers.update(kw.pop("headers", {}) or {})
        r = self.client.request(method, path, headers=headers, **kw)
        ms = int((time.time() - t0) * 1000)
        body: Any
        if raw:
            body = r.content
            shown = {"bytes": len(r.content), "contentType": r.headers.get("content-type"), "sha256": hashlib.sha256(r.content).hexdigest()}
        else:
            try:
                body = r.json()
            except ValueError:
                body = r.text
            shown = _red(body)
        self.steps.append({"at": at, "method": method, "path": re.sub(r"sig=[0-9a-f]+", "sig=***", path), "status": r.status_code, "ms": ms,
                           "requestId": r.headers.get("x-request-id", ""), "note": note, "response": shown})
        J.heartbeat(self.db, self.job)
        return r.status_code, body, dict(r.headers)

    def drive(self, job_id: str, timeout: float = 180) -> Dict:
        """Wait for a sub-job; if it is due and nobody holds it, run it inline (the worker is busy running us)."""
        from ..worker import handlers, run_one

        table = handlers()
        t0 = time.time()
        while time.time() - t0 < timeout:
            self.db.expire_all()
            j = self.db.get(Job, job_id)
            if j.status in TERMINAL:
                break
            if j.status == "queued":
                got = J.claim_specific(self.db, job_id, self.worker_id + "/judge")
                if got is not None:
                    run_one(self.db, got, table)
                    continue
            J.heartbeat(self.db, self.job)
            time.sleep(0.3)
        code, body, _ = self.call("GET", f"/api/v1/jobs/{job_id}", note="查询任务状态")
        return body


# ------------------------------------------------------------------ helpers

def judge_generation_mode() -> Dict:
    """What a judge run will actually use. Real AI when SAIG is configured and the server lets judge sessions spend on it;
    otherwise the procedural generator, and the run says why (never presented as AI)."""
    from .providers import provider_status

    from .providers import AI_ORDER

    st = provider_status()
    ai = [k for k in AI_ORDER if st[k]["state"] == "configured"]
    if not ai:
        return {"provider": "procedural", "ai": False, "reason": "AI 图像服务未配置：程序生成（非 AI）"}
    if not settings.allow_judge_ai:
        return {"provider": "procedural", "ai": False, "reason": "评委演示会话未开放收费 AI（STREETPRINT_ALLOW_JUDGE_AI=0）：程序生成（非 AI）"}
    name = {"volc": "火山方舟", "saig": "SAIG"}[ai[0]]
    brief = "元素由 SAIG 文本模型拆解" if st["saig"]["state"] == "configured" else "SAIG 未配置，元素用规则拆分"
    return {"provider": ai[0], "ai": True, "reason": f"{name} {st[ai[0]].get('model') or ''} 真实生成（失败时改用另一家）；{brief}"}


def _ai_motifs(r: Runner, theme: str, location: str, requirements: str) -> Tuple[Optional[List[str]], str]:
    """Elements from the text model (same endpoint the product uses). None + reason when it cannot be used."""
    code, out, _ = r.call("POST", "/api/v1/ai/brief", json={"theme": theme, "location": location, "requirements": requirements[:100]},
                          note="AI 拆解主题元素（SAIG 文本模型，约 1 次调用）")
    if code == 200 and isinstance(out, dict) and (out.get("suggestion") or {}).get("motifs"):
        return [str(m)[:20] for m in out["suggestion"]["motifs"]][:8], f"AI 拆解（{out.get('model') or 'SAIG'}）"
    msg = ((out or {}).get("error") or {}).get("message") if isinstance(out, dict) else ""
    return None, f"AI 拆解不可用（HTTP {code}{'：' + str(msg)[:60] if msg else ''}），改用规则拆分"


def _generate(r: Runner, pid: str, note: str) -> Tuple[int, Any, Dict, Optional[str]]:
    """Submit a generation with no provider (the server picks real AI when allowed). If the AI job fails, run it once more
    with the procedural generator so the case can still be checked, and return why: the run and the case result say
    「AI 失败，已降级为程序生成」; a degraded result is never presented as AI."""
    code, gen, _ = r.call("POST", f"/api/v1/projects/{pid}/generations", json={}, note=note)
    if code != 202:
        return code, gen, {}, None
    job = r.drive(gen["job"]["id"])
    if job.get("status") == "succeeded" or (gen.get("revision") or {}).get("provider") == "procedural":
        return code, gen, job, None
    reason = str(((job.get("error") or {}).get("message")) or job.get("status") or "未知原因")[:160]
    code2, gen2, _ = r.call("POST", f"/api/v1/projects/{pid}/generations", json={"provider": "procedural"},
                            note=f"AI 生成失败（{reason}），降级为程序生成重跑一次（非 AI，结果标注降级）")
    if code2 != 202:
        return code, gen, job, None
    return code2, gen2, r.drive(gen2["job"]["id"]), f"AI 生成失败，已降级为程序生成（非 AI）：{reason}"


def _parse_theme_input(text: str) -> Dict:
    """Rule split of a case input「主题｜要求」. Used for the theme and requirements always; for the elements only when the
    AI split is unavailable, and the run records which one was used."""
    theme, _, rest = text.partition("｜")
    rest = rest.strip()
    preserve = "保留" in rest or "原貌" in rest
    body = re.sub(r"^(保留|突出|强调)", "", rest)
    motifs = [m.strip() for m in re.split(r"[、，,与和及]", body) if m.strip()]
    return {"theme": theme.strip(), "motifs": motifs[:8], "requirements": rest[:100], "preserveArchitecture": preserve, "architectureConstraints": rest[:200]}


def _primary_project(r: Runner) -> Optional[str]:
    pid = (r.run.manual or {}).get("projectId") or (r.owner.meta or {}).get("primaryProjectId")
    if pid and r.db.get(Project, pid):
        return pid
    p = r.db.query(Project).filter(Project.owner_id == r.owner.id).order_by(Project.updated_at.desc()).first()
    return p.id if p else None


def _signature(img_bytes: bytes) -> List[int]:
    from PIL import Image

    from .procedural import structural_signature

    return structural_signature(Image.open(io.BytesIO(img_bytes)))


def _pdf_facts(data: bytes) -> Dict:
    import pypdf

    rd = pypdf.PdfReader(io.BytesIO(data))
    pg = rd.pages[0]

    def mm(box):
        x0, y0, x1, y1 = [float(v) for v in box]
        return [round((x1 - x0) * 25.4 / 72, 3), round((y1 - y0) * 25.4 / 72, 3)]

    imgs = []
    for im in pg.images:
        try:
            imgs.append(list(im.image.size))
        except Exception:
            pass
    return {"pages": len(rd.pages), "trimMm": mm(pg.trimbox), "bleedMm": mm(pg.bleedbox), "mediaMm": mm(pg.mediabox), "imagesPx": imgs,
            "keywords": (rd.metadata or {}).get("/Keywords", "")}


def _ensure_nine(r: Runner, pid: str) -> List[Dict]:
    code, items, _ = r.call("GET", f"/api/v1/projects/{pid}/placements", note="读取当前 9 件套用配置")
    return items if code == 200 else []


def _export(r: Runner, pid: str, mode: str) -> Tuple[int, Dict]:
    code, body, _ = r.call("POST", f"/api/v1/projects/{pid}/exports", json={"mode": mode, "includeProof": True}, note=f"申请导出（{mode}）")
    if code != 202:
        return code, body
    job = r.drive(body["job"]["id"])
    code2, ex, _ = r.call("GET", f"/api/v1/exports/{body['export']['id']}", note="读取导出结果")
    return (200 if job.get("status") == "succeeded" else 500), {"export": ex, "job": job}


# ------------------------------------------------------------------ case executors (facts only)

def exec_theme(r: Runner, text: str) -> Dict:
    fields = _parse_theme_input(text)
    location = "武汉 · 江岸区"  # the brief's district (题面：江岸主题)
    mode = judge_generation_mode()
    motifs_from = "规则拆分（" + mode["reason"].split("：")[0] + "）"
    if mode["ai"]:
        ai, motifs_from = _ai_motifs(r, fields["theme"], location, fields["requirements"])
        if ai:
            fields["motifs"] = ai
    code, proj, _ = r.call("POST", "/api/v1/projects", json={**fields, "location": location}, note=f"按题面输入创建项目（元素：{motifs_from}）")
    if code != 201:
        return {"error": f"创建项目失败 HTTP {code}", "response": _red(proj)}
    code, gen, job, degraded = _generate(r, proj["id"], "提交生成任务（不指定 provider，由服务端决定：" + mode["reason"] + "）")
    if code != 202:
        return {"error": f"生成任务提交失败 HTTP {code}", "response": _red(gen)}
    code, rev, _ = r.call("GET", f"/api/v1/revisions/{gen['revision']['id']}", note="读取三套方案")
    designs = rev.get("designs", []) if code == 200 else []
    sigs, facts = {}, []
    for d in designs:
        v = d.get("activeVersion") or {}
        thumb = (v.get("thumb") or {}).get("url")
        if thumb:
            c, b, _ = r.call("GET", thumb, raw=True, note=f"下载 {d['slot']} 缩略图做结构比对")
            if c == 200:
                sigs[d["slot"]] = _signature(b)
        facts.append({"designId": d["id"], "slot": d["slot"], "styleKey": d["styleKey"], "name": d["name"], "versionId": v.get("id"), "provider": v.get("provider"),
                      "seed": v.get("seed"), "requestId": v.get("requestId"), "aiGenerated": v.get("aiGenerated"), "palette": v.get("palette"), "promptSummary": (v.get("promptSummary") or "")[:160],
                      "thumbUrl": thumb})
    from .procedural import hamming

    dist = {a + b: round(hamming(sigs[a], sigs[b]), 3) for a, b in (("A", "B"), ("A", "C"), ("B", "C")) if a in sigs and b in sigs}
    return {"projectId": proj["id"], "revisionId": gen["revision"]["id"], "jobId": gen["job"]["id"], "jobStatus": job.get("status"), "designs": facts,
            "structuralDistance": dist, "generation": {"provider": gen["revision"].get("provider"), "note": (gen["revision"].get("params") or {}).get("providerNote"),
                                                        "motifs": fields["motifs"], "motifsFrom": motifs_from, "degraded": degraded}}


def exec_switch_theme(r: Runner, text: str) -> Dict:
    m = re.search(r"[“\"「](.+?)[”\"」]", text)
    new_theme = m.group(1) if m else text.strip()
    pid = _primary_project(r)
    if not pid:
        return {"error": "没有演示项目，请先加载演示"}
    code, proj, _ = r.call("GET", f"/api/v1/projects/{pid}", note="读取演示项目")
    old_theme, old_rev = proj["theme"], proj["activeRevisionId"]
    code, old_detail, _ = r.call("GET", f"/api/v1/revisions/{old_rev}", note="记录旧版本")
    old_ids = [d["id"] for d in old_detail.get("designs", [])]
    old_hashes = [((d.get("activeVersion") or {}).get("master") or {}).get("sha256") for d in old_detail.get("designs", [])]
    code, proj2, _ = r.call("PATCH", f"/api/v1/projects/{pid}", json={"theme": new_theme, "version": proj["version"]}, note=f"主题改为 {new_theme}")
    code, gen, job, degraded = _generate(r, pid, "重新生成（不指定 provider，由服务端决定：" + judge_generation_mode()["reason"] + "）")
    if code != 202:
        return {"error": f"生成提交失败 HTTP {code}", "response": _red(gen)}
    code, newrev, _ = r.call("GET", f"/api/v1/revisions/{gen['revision']['id']}", note="读取新版本")
    code, revs, _ = r.call("GET", f"/api/v1/projects/{pid}/revisions", note="列出历史版本")
    code_back, back, _ = r.call("POST", f"/api/v1/revisions/{old_rev}/activate", note="切回旧版本")
    code, old_again, _ = r.call("GET", f"/api/v1/revisions/{old_rev}", note="核对旧版本未被覆盖")
    # leave the shared demo project as the judge had it: old revision active, old theme restored
    code_p, cur, _ = r.call("GET", f"/api/v1/projects/{pid}", note="读取当前项目版本号")
    if isinstance(cur, dict) and cur.get("theme") != old_theme:
        r.call("PATCH", f"/api/v1/projects/{pid}", json={"theme": old_theme, "version": cur["version"]}, note=f"恢复演示项目主题 {old_theme}（新版本保留在历史中）")
    return {
        "projectId": pid, "oldTheme": old_theme, "newTheme": new_theme, "oldRevisionId": old_rev, "newRevisionId": gen["revision"]["id"],
        "oldJobId": old_detail.get("jobId"), "newJobId": gen["job"]["id"], "jobStatus": job.get("status"),
        "generation": {"provider": (gen.get("revision") or {}).get("provider"), "degraded": degraded},
        "newParamsTheme": (newrev.get("params") or {}).get("theme"),
        "newDesigns": [{"slot": d["slot"], "id": d["id"], "promptSummary": ((d.get("activeVersion") or {}).get("promptSummary") or "")[:120]} for d in newrev.get("designs", [])],
        "revisionCount": len(revs) if isinstance(revs, list) else 0,
        "switchBackStatus": code_back, "switchBackActive": back.get("isActive") if isinstance(back, dict) else None,
        "oldDesignIdsUnchanged": [d["id"] for d in old_again.get("designs", [])] == old_ids,
        "oldMasterHashesUnchanged": [((d.get("activeVersion") or {}).get("master") or {}).get("sha256") for d in old_again.get("designs", [])] == old_hashes,
    }


PRODUCT_OF_CASE = {"22-03": "postcard", "22-04": "tote-print", "22-05": "magnet"}


def exec_size(r: Runner, product: str) -> Dict:
    pid = _primary_project(r)
    if not pid:
        return {"error": "没有演示项目"}
    code, specs, _ = r.call("GET", f"/api/v1/projects/{pid}/specs", note="读取当前规格")
    spec = next((s for s in specs if s["product"] == product), None)
    code, res = _export(r, pid, "proof")
    if code != 200:
        return {"error": f"导出失败 HTTP {code}", "response": _red(res), "spec": spec}
    items = [i for i in res["export"]["items"] if i["product"] == product]
    facts = []
    for it in items:
        c, data, hdr = r.call("GET", it["fileUrl"], raw=True, note=f"下载 {it['slot']} {it['productLabel']} 生产 PDF")
        if c != 200:
            facts.append({"itemId": it["itemId"], "error": f"HTTP {c}"})
            continue
        f = _pdf_facts(data)
        f.update({"itemId": it["itemId"], "file": it["file"], "sha256Header": hdr.get("x-content-sha256"), "sha256Actual": hashlib.sha256(data).hexdigest(),
                  "fileUrl": it["fileUrl"]})
        facts.append(f)
        r.artifacts.append({"label": f"{it['slot']} {it['productLabel']} PDF", "fileId": it.get("fileId"), "sha256": f["sha256Actual"]})
    return {"projectId": pid, "exportId": res["export"]["id"], "spec": spec, "pdfs": facts, "parser": "pypdf（独立于生成器 ReportLab）"}


def exec_redline(r: Runner) -> Dict:
    pid = _primary_project(r)
    if not pid:
        return {"error": "没有演示项目"}
    code, srcs, _ = r.call("GET", f"/api/v1/projects/{pid}/sources", note="列出当前来源")
    target = next((s for s in srcs if s["kind"] in ("procedural", "ai_generated") and s["linkedVersionIds"]), None)
    if not target:
        return {"error": "没有可测试的生成来源"}
    original = {"evidence": target["evidence"], "evidencePath": target["evidencePath"]}
    code, patched, _ = r.call("PATCH", f"/api/v1/sources/{target['id']}", json={"evidence": "", "evidencePath": "", "version": target["version"]}, note=f"清空 {target['code']} 的生成凭证（拔掉来源证明）")
    code_ex, ex, _ = r.call("POST", f"/api/v1/projects/{pid}/exports", json={"mode": "production"}, note="申请正式导出")
    code_pf, pf, _ = r.call("GET", f"/api/v1/projects/{pid}/preflight", note="查看预检")
    src_fail = [i for i in (pf.get("items") or []) if any(c["id"] == "sources" and c["status"] == "fail" for c in i["checks"])]
    arch_checks = [c for i in (pf.get("items") or []) for c in i["checks"] if c["id"] == "architecture"]
    code_r, restored, _ = r.call("PATCH", f"/api/v1/sources/{target['id']}", json={**original, "version": patched.get("version", target["version"] + 1)}, note="恢复来源证明")
    return {
        "projectId": pid, "sourceCode": target["code"], "sourceKind": target["kind"], "exportStatus": code_ex,
        "exportErrorCode": (ex.get("error") or {}).get("code") if isinstance(ex, dict) else None,
        "exportMessage": (ex.get("error") or {}).get("message") if isinstance(ex, dict) else None,
        "blockedItems": len(((ex.get("error") or {}).get("details") or {}).get("blocked", [])) if isinstance(ex, dict) else 0,
        "itemsWithSourceFail": len(src_fail), "missingDetail": (src_fail[0]["checks"] if src_fail else []),
        "architectureStatuses": sorted({c["status"] for c in arch_checks}), "restoredComplete": restored.get("complete") if isinstance(restored, dict) else None,
        "preflightOverall": pf.get("status"),
    }


def exec_invalid_spec(r: Runner) -> Dict:
    pid = _primary_project(r)
    if not pid:
        return {"error": "没有演示项目"}
    code, specs, _ = r.call("GET", f"/api/v1/projects/{pid}/specs", note="读取规格（修改前）")
    before = next(s for s in specs if s["product"] == "postcard")
    files_before = r.db.query(__import__("app.models", fromlist=["File"]).File).filter_by(owner_id=r.owner.id).count()
    body = {"widthMm": 0, "heightMm": before["heightMm"], "bleedMm": before["bleedMm"], "safeInsetMm": before["safeInsetMm"], "dpi": before["dpi"]}
    c1, e1, _ = r.call("PUT", f"/api/v1/projects/{pid}/specs/postcard", json=body, note="宽度改为 0")
    body2 = {"widthMm": before["widthMm"], "heightMm": before["heightMm"], "bleedMm": -3, "safeInsetMm": before["safeInsetMm"], "dpi": before["dpi"]}
    c2, e2, _ = r.call("PUT", f"/api/v1/projects/{pid}/specs/postcard", json=body2, note="出血改为 -3")
    c3, e3, _ = r.call("POST", f"/api/v1/projects/{pid}/specs/import", json=[{"id": "magnet", "widthMm": -60, "heightMm": 60, "bleedMm": 3}], note="导入含负数的规格文件")
    code, specs2, _ = r.call("GET", f"/api/v1/projects/{pid}/specs", note="读取规格（修改后）")
    after = next(s for s in specs2 if s["product"] == "postcard")
    files_after = r.db.query(__import__("app.models", fromlist=["File"]).File).filter_by(owner_id=r.owner.id).count()
    return {
        "projectId": pid, "widthZero": {"status": c1, "code": (e1.get("error") or {}).get("code"), "message": (e1.get("error") or {}).get("message")},
        "negativeBleed": {"status": c2, "code": (e2.get("error") or {}).get("code"), "message": (e2.get("error") or {}).get("message")},
        "importNegative": {"status": c3, "code": (e3.get("error") or {}).get("code"), "message": (e3.get("error") or {}).get("message")},
        "specBefore": {k: before[k] for k in ("widthMm", "heightMm", "bleedMm", "version")}, "specAfter": {k: after[k] for k in ("widthMm", "heightMm", "bleedMm", "version")},
        "filesBefore": files_before, "filesAfter": files_after,
    }


def exec_package(r: Runner) -> Dict:
    pid = _primary_project(r)
    if not pid:
        return {"error": "没有演示项目"}
    code, res = _export(r, pid, "production")
    if code == 409:
        return {"projectId": pid, "blocked": True, "errorCode": (res.get("error") or {}).get("code"), "message": (res.get("error") or {}).get("message"),
                "blockedItems": ((res.get("error") or {}).get("details") or {}).get("blocked", [])}
    if code != 200:
        return {"error": f"导出失败 HTTP {code}", "response": _red(res)}
    f = res["export"]["file"]
    c, data, hdr = r.call("GET", f["url"], raw=True, note="下载打样包 ZIP")
    r.artifacts.append({"label": "九件打样包 ZIP", "fileId": f["id"], "sha256": hashlib.sha256(data).hexdigest()})
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    root = names[0].split("/")[0]
    prints = sorted(n for n in names if "/print/" in n and n.endswith(".pdf"))
    pdfs = []
    for n in prints:
        b = z.read(n)
        fct = _pdf_facts(b)
        fct.update({"name": n.split("/", 1)[1], "sha256": hashlib.sha256(b).hexdigest()})
        pdfs.append(fct)
    sums = {}
    for line in z.read(f"{root}/checksums.sha256").decode().splitlines():
        h, _, p = line.partition("  ")
        sums[p] = h
    bad_sums = [p for p, h in sums.items() if hashlib.sha256(z.read(f"{root}/{p}")).hexdigest() != h]
    spec_rows = list(csv.DictReader(io.StringIO(z.read(f"{root}/规格清单.csv").decode("utf-8-sig"))))
    src_rows = list(csv.DictReader(io.StringIO(z.read(f"{root}/素材来源表.csv").decode("utf-8-sig"))))
    manifest = json.loads(z.read(f"{root}/manifest.json"))
    return {
        "projectId": pid, "exportId": res["export"]["id"], "zipBytes": len(data), "zipSha256": hashlib.sha256(data).hexdigest(), "headerSha256": hdr.get("x-content-sha256"),
        "entries": len(names), "printPdfs": pdfs, "printCount": len(prints), "uniqueHashes": len({p["sha256"] for p in pdfs}),
        "specRows": len(spec_rows), "sourceRows": len(src_rows), "sourceColumns": list(src_rows[0].keys()) if src_rows else [],
        "checksumEntries": len(sums), "checksumMismatches": bad_sums, "manifestItems": manifest.get("itemCount"),
        "hasReadme": any(n.endswith("打样说明.md") for n in names), "hasProof": any("/proof/" in n for n in names), "hasMockups": any("/mockups/" in n for n in names),
    }


EXECUTORS: Dict[str, Callable[[Runner, Dict], Dict]] = {
    "22-01": lambda r, c: exec_theme(r, c["input"]),
    "22-02": lambda r, c: exec_switch_theme(r, c["input"]),
    "22-03": lambda r, c: exec_size(r, "postcard"),
    "22-04": lambda r, c: exec_size(r, "tote-print"),
    "22-05": lambda r, c: exec_size(r, "magnet"),
    "22-06": lambda r, c: exec_redline(r),
    "22-07": lambda r, c: exec_invalid_spec(r),
    "22-08": lambda r, c: exec_package(r),
}


# ------------------------------------------------------------------ scoring (separate pass over recorded facts)

def _nums(text: str) -> List[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


def score(case: Dict, actual: Dict) -> Tuple[str, str, List[Dict]]:
    cid = case["id"]
    checks: List[Dict] = []

    def ck(name: str, ok: bool, detail: str):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if actual.get("error"):
        return "fail", f"执行失败：{actual['error']}", checks
    if cid == "22-01" or case.get("kind") == "theme":
        ds = actual.get("designs", [])
        ck("三个独立图案 ID", len({d["designId"] for d in ds}) == 3, f"{len(ds)} 个方案")
        ck("三种视觉语言", len({d["styleKey"] for d in ds}) == 3, "、".join(d["styleKey"] for d in ds))
        dist = actual.get("structuralDistance", {})
        ck("不是单纯换色（结构差异 ≥ 0.25）", len(dist) == 3 and min(dist.values()) >= 0.25, f"亮度梯度哈希距离 {dist}（同构图换色约为 0）")
        ck("任务成功", actual.get("jobStatus") == "succeeded", str(actual.get("jobStatus")))
        g = actual.get("generation") or {}
        if g:  # informational: which generator produced what the checks above looked at
            checks.append({"name": "生成方式", "ok": True, "info": True,
                           "detail": g.get("degraded") or (f"AI 生成（{g.get('provider')}）；元素：{g.get('motifsFrom')}" if g.get("provider") != "procedural"
                                                           else f"程序生成（非 AI）：{g.get('note') or '服务端选择'}")})
        auto_ok = all(c["ok"] for c in checks)
        if not auto_ok:
            return "fail", "自动核验未通过", checks
        return "manual", ("自动部分通过；「套用不得改变建筑关键构造」需评委对照可靠依据人工判定"
                          + ("；AI 失败，本次已降级为程序生成（非 AI）" if g.get("degraded") else "")), checks
    if cid == "22-02":
        ck("新任务与旧任务分开", actual.get("newJobId") and actual.get("newJobId") != actual.get("oldJobId"), f"{actual.get('oldJobId')} → {actual.get('newJobId')}")
        ck("新版本与旧版本分开", actual.get("newRevisionId") != actual.get("oldRevisionId"), f"{actual.get('oldRevisionId')} → {actual.get('newRevisionId')}")
        ck("新参数为新主题", actual.get("newParamsTheme") == actual.get("newTheme"), str(actual.get("newParamsTheme")))
        resp = [d for d in actual.get("newDesigns", []) if actual.get("newTheme", "@@") in d.get("promptSummary", "")]
        ck("三套图案响应新主题", len(resp) == 3, f"{len(resp)}/3 套的生成摘要包含新主题")
        ck("能返回旧版本", actual.get("switchBackStatus") == 200 and actual.get("switchBackActive") is True, f"HTTP {actual.get('switchBackStatus')}")
        ck("旧版本未被覆盖", actual.get("oldDesignIdsUnchanged") and actual.get("oldMasterHashesUnchanged"), "方案 ID 与母图哈希一致")
        g = actual.get("generation") or {}
        if g:
            checks.append({"name": "生成方式", "ok": True, "info": True,
                           "detail": g.get("degraded") or (f"AI 生成（{g.get('provider')}）" if g.get("provider") != "procedural" else "程序生成（非 AI）")})
        ok = all(c["ok"] for c in checks)
        note = ("全部自动核验" if ok else "有核验项未通过") + ("；AI 失败，本次已降级为程序生成" if g.get("degraded") else "")
        return ("pass" if ok else "fail"), note, checks
    if cid in PRODUCT_OF_CASE:
        n = _nums(case["input"])  # 成品 w, h, 出血
        w, h, b = n[0], n[1], n[2]
        n2 = _nums(case["expected"])
        ew, eh = n2[0], n2[1]
        pdfs = actual.get("pdfs", [])
        ck("三套方案各一份", len(pdfs) == 3, f"{len(pdfs)} 份")
        for p in pdfs:
            tw, th = p.get("trimMm", [0, 0])
            bw, bh = p.get("bleedMm", [0, 0])
            ck(f"{p.get('itemId')} TrimBox {w:g}×{h:g}", abs(tw - w) <= 0.1 and abs(th - h) <= 0.1, f"{tw}×{th} mm")
            ck(f"{p.get('itemId')} BleedBox {ew:g}×{eh:g}", abs(bw - ew) <= 0.1 and abs(bh - eh) <= 0.1, f"{bw}×{bh} mm")
            need = [math.ceil(round(ew * 300 / 25.4, 9)), math.ceil(round(eh * 300 / 25.4, 9))]
            px = (p.get("imagesPx") or [[0, 0]])[0]
            ck(f"{p.get('itemId')} 像素 ≥ {need[0]}×{need[1]}", px[0] >= need[0] and px[1] >= need[1], f"{px[0]}×{px[1]} px")
            ck(f"{p.get('itemId')} 哈希一致", p.get("sha256Header") == p.get("sha256Actual"), (p.get("sha256Actual") or "")[:16])
        spec = actual.get("spec") or {}
        ck("安全区内缩 5 mm", abs(float(spec.get("safeInsetMm", -1)) - 5) <= 0.01, f"{spec.get('safeInsetMm')} mm")
        ok = all(c["ok"] for c in checks)
        return ("pass" if ok else "fail"), ("pypdf 独立读取，误差 ≤ 0.1 mm" if ok else "尺寸核验未通过（若刚改过规格，属预期差异）"), checks
    if cid == "22-06":
        ck("正式导出被拒绝", actual.get("exportStatus") == 409 and actual.get("exportErrorCode") == "EXPORT_BLOCKED", f"HTTP {actual.get('exportStatus')} {actual.get('exportErrorCode')}")
        ck("提示缺失项", actual.get("itemsWithSourceFail", 0) >= 1, f"{actual.get('itemsWithSourceFail')} 件来源检查失败")
        ck("原貌复核不可跳过", "pass" in actual.get("architectureStatuses", []) or "fail" in actual.get("architectureStatuses", []), f"原貌检查状态：{actual.get('architectureStatuses')}")
        ck("恢复后来源完整", actual.get("restoredComplete") is True, str(actual.get("restoredComplete")))
        return ("pass" if all(c["ok"] for c in checks) else "fail"), "缺证据阻止出稿", checks
    if cid == "22-07":
        for key, label in (("widthZero", "宽度 0"), ("negativeBleed", "出血负数"), ("importNegative", "导入负数")):
            e = actual.get(key, {})
            ck(f"{label} 明确报错", e.get("status") == 422 and bool(e.get("message")), f"HTTP {e.get('status')} {e.get('message')}")
        ck("不覆盖上一版", actual.get("specBefore") == actual.get("specAfter"), f"{actual.get('specBefore')} → {actual.get('specAfter')}")
        ck("不生成错误尺寸文件", actual.get("filesBefore") == actual.get("filesAfter"), f"文件数 {actual.get('filesBefore')} → {actual.get('filesAfter')}")
        return ("pass" if all(c["ok"] for c in checks) else "fail"), "非法规格被拒绝且旧版保留", checks
    if cid == "22-08":
        if actual.get("blocked"):
            probs = {p["label"] for b in actual.get("blockedItems", []) for p in b.get("problems", [])}
            return "blocked", f"正式出稿被预检阻止（{'、'.join(sorted(probs))}）。请在「素材来源」完成原貌人工复核等必需步骤后重测", checks
        ck("九份印刷 PDF", actual.get("printCount") == 9, str(actual.get("printCount")))
        ck("不重复", actual.get("uniqueHashes") == 9, f"{actual.get('uniqueHashes')} 个不同哈希")
        parsed = [p for p in actual.get("printPdfs", []) if p.get("pages") == 1 and p.get("trimMm") and p.get("bleedMm")]
        ck("全部可解析", len(parsed) == 9, f"{len(parsed)}/9 份 pypdf 可读出 TrimBox/BleedBox")
        ck("规格清单 9 行", actual.get("specRows") == 9, str(actual.get("specRows")))
        ck("来源表含模板列", actual.get("sourceRows", 0) >= 9 and "SHA256" in actual.get("sourceColumns", []), f"{actual.get('sourceRows')} 行")
        ck("校验和全部匹配", actual.get("checksumEntries", 0) > 0 and not actual.get("checksumMismatches"), f"{actual.get('checksumEntries')} 项，不符 {len(actual.get('checksumMismatches') or [])}")
        ck("附打样说明", actual.get("hasReadme"), "打样说明.md")
        ok = all(c["ok"] for c in checks)
        return ("pass" if ok else "fail"), "解压核对完成" if ok else "打样包核对未通过", checks
    return "untested", "没有自动执行器", checks


def execute_judge_job(db: Session, job: Job) -> Dict:
    run = db.get(JudgeRun, job.payload["run_id"])
    owner = db.get(Owner, run.owner_id)
    from datetime import timedelta

    from ..api.deps import new_token, token_hash
    from ..models import AccessToken

    tmp = new_token()
    db.add(AccessToken(token_hash=token_hash(tmp), owner_id=owner.id, purpose=f"judge-run:{run.id}", expires_at=now() + timedelta(minutes=15)))
    run.status = "running"
    run.started_at = now()
    mode = judge_generation_mode()
    run.environment = {"env": settings.env, "version": APP_VERSION, "dataDir": settings.data_dir.name, "provider": mode["provider"], "providerNote": mode["reason"],
                       "parser": "pypdf"}
    db.commit()
    case = _case_def(db, run)
    t0 = time.time()
    try:
        r = Runner(db, owner, tmp, run, job, job.worker_id or "worker")
        ex = EXECUTORS.get(case["id"]) if case.get("kind") != "theme" else (lambda rr, c: exec_theme(rr, c["input"]))
        if ex is None:
            actual = {"error": "该用例无法自动执行（需人工）"}
        else:
            try:
                actual = ex(r, case)
            except J.Cancelled:
                raise
            except Exception as e:  # recorded as a failed execution, not swallowed
                actual = {"error": f"执行异常：{type(e).__name__}: {str(e)[:200]}"}
        steps, artifacts = r.steps, r.artifacts
    finally:
        db.query(AccessToken).filter(AccessToken.token_hash == token_hash(tmp)).delete()
        db.commit()
    run.actual = actual
    run.steps = steps
    run.artifacts = artifacts
    run.duration_ms = int((time.time() - t0) * 1000)
    run.finished_at = now()
    db.commit()
    verdict, basis, checks = score(case, actual)  # scoring happens after execution is persisted
    run.verdict = verdict
    run.basis = basis
    run.actual = {**actual, "_checks": checks}
    run.status = "done"
    db.commit()
    return {"run_id": run.id, "verdict": verdict}


def _case_def(db: Session, run: JudgeRun) -> Dict:
    for c in load_cases():
        if c["id"] == run.case_id:
            return c
    try:
        return json.loads(run.case_input)
    except (TypeError, ValueError):
        return {"id": run.case_id, "input": run.case_input, "expected": run.expected}
