"""Turn one raw SAIG image into a print master for one design slot, honestly.

Rule: AI pixels are pasted at 1:1 or downscaled, never upscaled. The master's pixel size is therefore a truthful upper
bound for the AI content's resolution, so the shared geometry (effective ppi = master px / placed mm) and preflight
stay correct without special cases. Everything added around the AI image is drawn by this code (own work, not AI).

  A 朱砂木刻   framed print: AI woodcut panel centred on a code-drawn paper ground matched to the panel's paper tone
  B 蓝晒立面   blueprint sheet: AI cyanotype elevation centred on a code-drawn cyanotype field with a drafting grid
  C 窗格图案   window lattice: the AI pattern unit repeated 3×3 by translation only (no flips) between lattice bars
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

COMPOSE_VERSION = "streetprint-compose/1"
PANEL_FRAC = {"A": 0.68, "B": 0.64}
LATTICE_N = 3
LATTICE_MASTER = 3600
LATTICE_BAR = 44


@dataclass
class Composed:
    image: Image.Image
    key_regions: List[Dict]
    recipe: Dict
    palette: List[str]


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


def border_tone(img: Image.Image, frac: float = 0.03) -> Tuple[int, int, int]:
    a = np.asarray(img.convert("RGB"), dtype=np.uint8)
    h, w, _ = a.shape
    k = max(2, int(min(w, h) * frac))
    strip = np.concatenate([a[:k].reshape(-1, 3), a[-k:].reshape(-1, 3), a[:, :k].reshape(-1, 3), a[:, -k:].reshape(-1, 3)])
    return tuple(int(v) for v in np.median(strip, axis=0))


def dark_tone(img: Image.Image) -> Tuple[int, int, int]:
    a = np.asarray(img.convert("RGB").resize((256, 256)), dtype=np.float32).reshape(-1, 3)
    lum = a[:, 0] * 0.299 + a[:, 1] * 0.587 + a[:, 2] * 0.114
    sel = a[lum <= np.percentile(lum, 12)]
    return tuple(int(v) for v in sel.mean(axis=0))


def _palette(img: Image.Image, n: int = 5) -> List[str]:
    q = img.convert("RGB").resize((200, 200)).quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: n * 3]
    counts = sorted(q.getcolors(), reverse=True)
    return [_hex(pal[i * 3: i * 3 + 3]) for _, i in counts[:n]]


def _noise(size: int, seed: int, cells: int) -> np.ndarray:
    """Smooth value noise in [-1, 1] (bicubic upsample of a small random grid)."""
    rng = np.random.default_rng(seed)
    small = Image.fromarray(((rng.random((cells, cells)) * 255).astype(np.uint8)), "L")
    big = np.asarray(small.resize((size, size), Image.BICUBIC), dtype=np.float32)
    return big / 127.5 - 1.0


def _ground(size: int, tone: Tuple[int, int, int], seed: int, grain: float, mottle: float) -> Image.Image:
    rng = np.random.default_rng(seed + 7)
    base = np.empty((size, size, 3), dtype=np.float32)
    base[:] = tone
    m = _noise(size, seed, 24) * mottle
    g = (rng.standard_normal((size, size)).astype(np.float32)) * grain
    shade = (m + g)[..., None]
    out = np.clip(base + shade, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB")


def _feather_mask(w: int, h: int, ramp: int) -> Image.Image:
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rectangle([ramp, ramp, w - 1 - ramp, h - 1 - ramp], fill=255)
    return mask.filter(ImageFilter.GaussianBlur(ramp / 2.2))


def _fit(raw: Image.Image, max_side: int) -> Image.Image:
    """Downscale only (never upscale)."""
    w, h = raw.size
    k = min(1.0, max_side / max(w, h))
    return raw if k >= 1.0 else raw.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)


def _panel_master(slot: str, raw: Image.Image, seed: int) -> Composed:
    frac = PANEL_FRAC[slot]
    w, h = raw.size
    side = max(w, h)
    master = int(round(side / frac))
    tone = border_tone(raw)
    if slot == "A":
        ground = _ground(master, tone, seed, grain=4.0, mottle=2.5)
    else:
        ground = _ground(master, tone, seed, grain=3.0, mottle=10.0)
        d = ImageDraw.Draw(ground, "RGBA")
        step = master / 36.0
        line = (255, 255, 255, 30)
        for i in range(1, 36):
            p = int(round(i * step))
            d.line([(p, 0), (p, master)], fill=line, width=2)
            d.line([(0, p), (master, p)], fill=line, width=2)
    x0, y0 = (master - w) // 2, (master - h) // 2
    ramp = max(12, int(side * 0.07))
    ground.paste(raw, (x0, y0), _feather_mask(w, h, ramp))
    inset = 0.08 * frac
    pfx0, pfy0 = x0 / master, y0 / master
    pfx1, pfy1 = (x0 + w) / master, (y0 + h) / master
    key = [max(pfx0 + inset, 0.13), max(pfy0 + inset, 0.22), min(pfx1 - inset, 0.87), min(pfy1 - inset, 0.78)]
    recipe = {
        "composer": COMPOSE_VERSION, "layout": "framed_panel" if slot == "A" else "blueprint_sheet", "masterPx": master,
        "aiPanelPx": [w, h], "aiPanelBox": [round(pfx0, 4), round(pfy0, 4), round(pfx1, 4), round(pfy1, 4)], "aiScale": 1.0,
        "groundTone": _hex(tone), "ownWork": "纸纹/蓝晒底、网格、羽化边由本项目代码绘制（非 AI）", "upscaled": False,
    }
    return Composed(ground, [{"name": "AI 图主体（画面中部）", "box": [round(v, 4) for v in key]}], recipe, _palette(raw))


def _lattice_master(raw: Image.Image, seed: int) -> Composed:
    n, bar = LATTICE_N, LATTICE_BAR
    tile = min((LATTICE_MASTER - (n + 1) * bar) // n, min(raw.size))
    master = n * tile + (n + 1) * bar
    unit = raw.convert("RGB")
    w, h = unit.size
    s = min(w, h)
    unit = unit.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    unit = _fit(unit, tile)
    bar_c = dark_tone(raw)
    out = Image.new("RGB", (master, master), bar_c)
    # translation-only repeat: no mirroring/flipping, so any architectural element keeps its real orientation
    for j in range(n):
        for i in range(n):
            out.paste(unit, (bar + i * (tile + bar), bar + j * (tile + bar)))
    d = ImageDraw.Draw(out, "RGBA")
    hi = (255, 255, 255, 46)
    for k in range(n + 1):
        p = k * (tile + bar)
        d.line([(p + bar // 2, 0), (p + bar // 2, master)], fill=hi, width=3)
        d.line([(0, p + bar // 2), (master, p + bar // 2)], fill=hi, width=3)
    recipe = {
        "composer": COMPOSE_VERSION, "layout": "lattice_repeat", "masterPx": master, "aiPanelPx": list(raw.size), "tilePx": tile,
        "repeat": f"{n}×{n} 平移重复（四方连续，不镜像不翻转）", "barPx": bar, "barTone": _hex(bar_c), "aiScale": round(tile / s, 4),
        "ownWork": "窗格分隔条与高光线由本项目代码绘制（非 AI）", "upscaled": False,
    }
    return Composed(out, [], recipe, _palette(raw))


def compose(slot: str, raw: Image.Image, seed: int) -> Composed:
    raw = raw.convert("RGB")
    if slot in PANEL_FRAC:
        return _panel_master(slot, raw, seed)
    if slot == "C":
        return _lattice_master(raw, seed)
    raise ValueError(f"unknown slot {slot}")
