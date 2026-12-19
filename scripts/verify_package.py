#!/usr/bin/env python3
"""Independent checker for one 街印 package ZIP (打样包 or 校验包). Reusable from the command line:

    .venv/bin/python scripts/verify_package.py <package.zip> [--json report.json]

Reads PDFs with pypdf / pypdfium2 (the generator writes them with ReportLab), so sizes are checked by a different
library. Checks per print PDF: TrimBox / BleedBox vs the manifest's spec within 0.1 mm, MediaBox beyond BleedBox,
embedded raster >= ceil(bleed mm x dpi / 25.4), bleed strips carry artwork, nothing printed outside the bleed but
marks, "AI 生成" text present iff the item is AI. Package level: 9 distinct print PDFs, checksums, manifest, source
table header and rows, AI originals present with matching hashes. Exit code 0 = all checks passed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from tests import helpers as H  # noqa: E402  (stdlib + pypdf/pypdfium2 only; does not import the app)

HEX64 = re.compile(r"^[0-9a-f]{64}$")


def check(zip_bytes: bytes) -> dict:
    fails: list = []
    rep: dict = {"items": []}

    def ok(cond, msg):
        if not cond:
            fails.append(msg)
        return cond

    z, root = H.open_zip(zip_bytes)
    names = z.namelist()
    rep["root"] = root
    manifest = json.loads(z.read(f"{root}/manifest.json"))
    rep["mode"] = manifest.get("mode")
    ok(root.endswith("_打样包" if manifest.get("mode") == "production" else "_校验包"), f"root folder {root} does not match mode {manifest.get('mode')}")
    prints = sorted(n for n in names if n.startswith(f"{root}/print/") and n.endswith(".pdf"))
    ok(len(prints) == 9, f"print PDFs: {len(prints)} != 9")
    ok(len([n for n in names if n.startswith(f"{root}/mockups/")]) == 9, "mockups != 9")
    for req in ("素材来源表.csv", "规格清单.csv", "manifest.json", "打样说明.md", "checksums.sha256"):
        ok(f"{root}/{req}" in names, f"missing {req}")
    sums = {}
    for line in z.read(f"{root}/checksums.sha256").decode("utf-8").splitlines():
        d, _, p = line.partition("  ")
        sums[p] = d
    ok(set(sums) == {n[len(root) + 1:] for n in names if not n.endswith("checksums.sha256")}, "checksums do not cover every file")
    bad = [p for p, d in sums.items() if H.sha256(z.read(f"{root}/{p}")) != d]
    ok(not bad, f"checksum mismatch: {bad[:3]}")
    by_file = {m["file"]: m for m in manifest["items"]}
    ok(len({(m["slot"], m["product"]) for m in manifest["items"]}) == 9, "3 designs x 3 products expected")
    hashes = set()
    for n in prints:
        b = z.read(n)
        rel = n[len(root) + 1:]
        m = by_file.get(rel)
        if not ok(m is not None, f"{rel} not in manifest"):
            continue
        sp = m["spec"]
        w, h, bleed, dpi = sp["width_mm"], sp["height_mm"], sp["bleed_mm"], sp["dpi"]
        f = H.pdf_facts(b)
        hashes.add(H.sha256(b))
        need = (H.min_px(w + 2 * bleed, dpi), H.min_px(h + 2 * bleed, dpi))
        img_px = f["images"][0] if f["images"] else (0, 0)
        trim_err = max(abs(f["trim_size"][0] - w), abs(f["trim_size"][1] - h))
        bleed_err = max(abs(f["bleed_size"][0] - (w + 2 * bleed)), abs(f["bleed_size"][1] - (h + 2 * bleed)))
        t, bl, me = f["trim"], f["bleed"], f["media"]
        img, ppm, page_h = H.render(b, px_per_mm=5.0)
        strips = {side: round(H.white_fraction(img, H.mm_rect_to_px(rect, ppm, page_h)), 3) for side, rect in H.bleed_strips_mm(t, bl).items()}
        outside = H.outside_bleed_nonwhite_fraction(img, bl, ppm, page_h)
        has_ai_text = "AI 生成" in f["text"]
        item = {"file": rel, "slot": m["slot"], "product": m["product"], "trimMm": [round(v, 3) for v in f["trim_size"]], "bleedMm": [round(v, 3) for v in f["bleed_size"]],
                "trimErrMm": round(trim_err, 4), "bleedErrMm": round(bleed_err, 4), "imagePx": list(img_px), "minPx": list(need),
                "bleedStripWhite": strips, "outsideBleedInk": round(outside, 4), "aiGenerated": m["aiGenerated"], "aiMarkInPdf": has_ai_text, "sha256": m["sha256"]}
        rep["items"].append(item)
        ok(m["sha256"] == H.sha256(b), f"{rel}: manifest hash")
        ok(f["pages"] == 1, f"{rel}: pages {f['pages']}")
        ok(trim_err <= 0.1, f"{rel}: TrimBox off by {trim_err:.3f} mm")
        ok(bleed_err <= 0.1, f"{rel}: BleedBox off by {bleed_err:.3f} mm")
        ok(me[0] < bl[0] and me[1] < bl[1] and me[2] > bl[2] and me[3] > bl[3], f"{rel}: MediaBox not beyond BleedBox")
        ok(len(f["images"]) == 1 and img_px[0] >= need[0] and img_px[1] >= need[1], f"{rel}: image {img_px} < {need}")
        ok(all(v < 0.5 for v in strips.values()), f"{rel}: blank bleed strip {strips}")
        ok(outside < 0.04, f"{rel}: ink outside bleed {outside:.3f}")
        ok(has_ai_text == bool(m["aiGenerated"]), f"{rel}: AI mark present={has_ai_text} but aiGenerated={m['aiGenerated']}")
    ok(len(hashes) == 9, f"distinct print PDFs: {len(hashes)}")
    rows = H.read_csv_text(z.read(f"{root}/素材来源表.csv").decode("utf-8"))
    header, recs = rows[0], [dict(zip(rows[0], r)) for r in rows[1:] if r]
    ok(header == H.sources_template_header(), "source table header differs from sources-template.csv")
    ok({r["作品ID"] for r in recs} == {m["itemId"] for m in manifest["items"]}, "source table rows do not cover every item")
    for r in recs:
        ok(bool(HEX64.match(r["SHA256"])), f"source row without SHA256: {r['作品ID']}")
        for col in ("作者或模型版本", "生成任务或公有领域依据", "证据链接或相对路径", "取得时间", "使用范围", "来源类型", "AI标识"):
            ok(bool(r[col].strip()), f"source row {r['作品ID']} empty {col}")
        if r["来源类型"] == "AI 生成":
            ok(r["AI标识"].startswith("AI 生成"), f"AI row without label: {r['作品ID']}")
    ai_raw = [n for n in names if "/sources/" in n and "_ai_raw_" in n]
    for n in ai_raw:
        rel = n[len(root) + 1:]
        digest = H.sha256(z.read(n))
        ok(any(r["证据链接或相对路径"] == rel and r["SHA256"] == digest for r in recs), f"AI original {rel} not matched in source table")
    rep["aiOriginals"] = len(ai_raw)
    rep["sourceRows"] = len(recs)
    rep["reviewStates"] = sorted({r["审核状态"] for r in recs})
    rep["fails"] = fails
    rep["passed"] = not fails
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--json", help="write the report here")
    a = ap.parse_args()
    rep = check(Path(a.zip).read_bytes())
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.json:
        Path(a.json).write_text(text, "utf-8")
    print(f"{rep['root']}  mode={rep['mode']}  items={len(rep['items'])}  aiOriginals={rep['aiOriginals']}  sourceRows={rep['sourceRows']}  "
          f"review={rep['reviewStates']}  -> {'PASS' if rep['passed'] else 'FAIL'}")
    for f in rep["fails"]:
        print("  FAIL", f)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
