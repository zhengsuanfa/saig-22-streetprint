"""Local procedural pattern generator (NOT AI). Code-drawn vector-like artwork rendered with Pillow.

Three slots with different composition and visual language (not recolours):
  A woodcut  朱砂木刻 — framed street-corner scene, cinnabar sun, carved hatching, seal with the theme name
  B cyanotype 蓝晒立面 — technical facade elevation, white line work on Prussian blue, detail callouts, title block
  C lattice  窗格节奏 — all-over seamless repeat of window/brick/leaf cells, no focal point

Inputs are only the user's theme text, motifs, requirements and a seed. Motif words switch generic drawing
features (brick, balcony, trees, shadows, corner, cobbles, arches ...). The drawing is a stylised interpretation,
not a historical record: anything showing architecture must pass human review against reliable references.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from ..config import FONT_PATH

GENERATOR_VERSION = "streetprint-procedural/1.2"

STYLES = {
    "A": {"key": "woodcut", "name": "朱砂街角", "family": "朱砂木刻"},
    "B": {"key": "cyanotype", "name": "蓝晒立面", "family": "蓝晒立面"},
    "C": {"key": "lattice", "name": "窗格节奏", "family": "窗格图案"},
}

FEATURE_WORDS = {
    "brick": ["红砖", "砖"],
    "balcony": ["阳台", "铁艺", "栏杆"],
    "trees": ["梧桐", "树", "林荫", "绿荫"],
    "shadow": ["树影", "光影", "影"],
    "corner": ["街角", "转角", "拐角", "弧形"],
    "cobble": ["石板", "麻石", "石路", "砖路"],
    "arch": ["拱", "券", "拱窗"],
    "dome": ["穹顶", "圆顶", "塔楼", "钟楼"],
    "lamp": ["路灯", "街灯"],
    "bike": ["单车", "自行车"],
}


def extract_features(texts: Sequence[str]) -> Dict[str, bool]:
    blob = " ".join(t for t in texts if t)
    return {k: any(w in blob for w in words) for k, words in FEATURE_WORDS.items()}


def derive_seed(*parts: str) -> int:
    h = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return int(h[:8], 16) & 0x7FFFFFFF


@dataclass
class GenInput:
    theme: str
    motifs: List[str]
    requirements: str = ""
    constraints: str = ""
    style_prefs: List[str] = field(default_factory=list)
    seed: int = 1


@dataclass
class GenOutput:
    image: Image.Image
    key_regions: List[Dict]
    palette: List[str]
    features: Dict[str, bool]
    summary: str
    depicts_architecture: bool
    cells: Dict[str, int] = field(default_factory=dict)  # template C: motif kinds actually drawn


def _hex(c: Tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % c


def _jit(rng: random.Random, c: Tuple[int, int, int], amt: int = 10) -> Tuple[int, int, int]:
    return tuple(max(0, min(255, v + rng.randint(-amt, amt))) for v in c)  # type: ignore[return-value]


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH), size)


def leaf_poly(cx: float, cy: float, size: float, rot: float, lobes: int = 5) -> List[Tuple[float, float]]:
    pts = []
    n = 90
    for i in range(n):
        th = 2 * math.pi * i / n
        r = size * (0.42 + 0.58 * abs(math.cos(lobes / 2 * (th - math.pi / 2))) ** 2.2)
        if math.sin(th) > 0.82:  # notch at stem
            r *= 0.75
        x = cx + r * math.cos(th + rot)
        y = cy + r * math.sin(th + rot)
        pts.append((x, y))
    return pts


@dataclass
class Building:
    floors: int
    bays: int
    corner: bool
    balcony_floors: List[int]
    arch_top: bool
    dome: bool
    brick: Tuple[int, int, int]
    trim: Tuple[int, int, int]


def make_building(rng: random.Random, f: Dict[str, bool]) -> Building:
    floors = rng.randint(3, 4)
    bays = rng.randint(5, 7)
    corner = f["corner"] or rng.random() < 0.35
    balc = sorted(rng.sample(range(1, floors), k=min(floors - 1, 2))) if f["balcony"] else []
    brick = _jit(rng, (176, 74, 46) if f["brick"] else (196, 150, 104), 12)
    trim = _jit(rng, (236, 222, 196), 6)
    return Building(floors, bays, corner, balc, f["arch"] or rng.random() < 0.5, f["dome"], brick, trim)


# ---------------------------------------------------------------- A · woodcut street corner

def render_woodcut(inp: GenInput, S: int) -> GenOutput:
    rng = random.Random(inp.seed)
    f = extract_features([inp.theme, *inp.motifs, inp.requirements, inp.constraints])
    paper = _jit(rng, (242, 228, 204), 6)
    ink = (58, 36, 28)
    cinnabar = _jit(rng, (205, 72, 42), 10)
    greens = [_jit(rng, c, 12) for c in [(94, 118, 76), (132, 146, 88), (196, 160, 72), (168, 128, 60)]]
    img = Image.new("RGB", (S, S), paper)
    d = ImageDraw.Draw(img)
    u = S / 1000.0

    # wood grain
    for i in range(0, 1000, 7):
        y = i * u + rng.uniform(-2, 2) * u
        d.line([(0, y), (S, y + rng.uniform(-6, 6) * u)], fill=_jit(rng, (232, 214, 186), 4), width=max(1, int(0.6 * u)))

    # cinnabar sun with carved rings
    sx, sy, sr = (720 + rng.uniform(-60, 40)) * u, (190 + rng.uniform(-30, 30)) * u, (120 + rng.uniform(-15, 20)) * u
    d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=cinnabar)
    for k in range(3, 10, 2):
        rr = sr * k / 11
        d.arc([sx - rr, sy - rr, sx + rr, sy + rr], rng.randint(0, 120), rng.randint(200, 330), fill=_jit(rng, (232, 120, 84), 8), width=max(1, int(2.2 * u)))

    # ground band (key content is composed inside the common safe core x 0.12–0.88, y 0.21–0.79)
    ground_y = 780 * u
    d.rectangle([0, ground_y, S, S], fill=_jit(rng, (226, 200, 160), 6))
    if f["cobble"]:
        for row in range(12):
            y = ground_y + (row + 0.5) * 17 * u
            off = (row % 2) * 22
            for col in range(-1, 24):
                x = (col * 44 + off) * u
                d.rounded_rectangle([x + 2 * u, y - 7 * u, x + 40 * u, y + 7 * u], radius=6 * u, outline=_jit(rng, (176, 146, 110), 6), width=max(1, int(1.6 * u)))
    if f["shadow"] or f["trees"]:
        for _ in range(26):
            cx, cy = rng.uniform(0, 1000) * u, rng.uniform(815, 990) * u
            w, h = rng.uniform(30, 90) * u, rng.uniform(8, 22) * u
            d.ellipse([cx - w, cy - h, cx + w, cy + h], fill=_jit(rng, (120, 104, 84), 8))

    # building (frontal with optional rounded corner tower)
    b = make_building(rng, f)
    bx0, bx1 = 250 * u, 680 * u
    cap_extra = 30 * u + (90 * u if b.dome else 36 * u) if b.corner else 18 * u
    floor_h = (ground_y - 228 * u - 40 * u - cap_extra) / b.floors
    top = ground_y - b.floors * floor_h - 40 * u
    d.rectangle([bx0, top, bx1, ground_y], fill=b.brick, outline=ink, width=int(4 * u))
    # brick courses (carved hatching)
    for y in range(int(top + 12 * u), int(ground_y), max(2, int(9 * u))):
        d.line([(bx0 + 4 * u, y), (bx1 - 4 * u, y)], fill=_jit(rng, (150, 58, 36), 6), width=max(1, int(1.3 * u)))
    # cornice + string courses
    d.rectangle([bx0 - 14 * u, top - 18 * u, bx1 + 14 * u, top + 10 * u], fill=b.trim, outline=ink, width=int(3 * u))
    for fl in range(1, b.floors):
        y = ground_y - fl * floor_h
        d.rectangle([bx0, y - 5 * u, bx1, y + 5 * u], fill=b.trim)
    # windows
    bay_w = (bx1 - bx0) / b.bays
    for fl in range(b.floors):
        y1 = ground_y - fl * floor_h - 22 * u
        y0 = y1 - floor_h * 0.58
        for i in range(b.bays):
            cx = bx0 + (i + 0.5) * bay_w
            ww = bay_w * 0.42
            if fl == 0 and i == b.bays // 2:
                d.rectangle([cx - ww * 0.75, y0 - 10 * u, cx + ww * 0.75, ground_y], fill=(52, 58, 50), outline=b.trim, width=int(6 * u))
                d.pieslice([cx - ww * 0.75, y0 - 10 * u - ww * 0.75, cx + ww * 0.75, y0 - 10 * u + ww * 0.75], 180, 360, fill=(52, 58, 50), outline=b.trim, width=int(6 * u))
                continue
            d.rectangle([cx - ww / 2 - 6 * u, y0 - 6 * u, cx + ww / 2 + 6 * u, y1 + 6 * u], fill=b.trim)
            d.rectangle([cx - ww / 2, y0, cx + ww / 2, y1], fill=(56, 64, 58))
            if b.arch_top and fl == b.floors - 1:
                d.pieslice([cx - ww / 2 - 6 * u, y0 - ww / 2 - 6 * u, cx + ww / 2 + 6 * u, y0 + ww / 2 + 6 * u], 180, 360, fill=b.trim)
                d.pieslice([cx - ww / 2, y0 - ww / 2, cx + ww / 2, y0 + ww / 2], 180, 360, fill=(56, 64, 58))
            d.line([(cx, y0), (cx, y1)], fill=b.trim, width=max(1, int(3 * u)))
            d.line([(cx - ww / 2, (y0 + y1) / 2), (cx + ww / 2, (y0 + y1) / 2)], fill=b.trim, width=max(1, int(3 * u)))
    # balconies
    for fl in b.balcony_floors:
        y = ground_y - fl * floor_h + 2 * u
        x0, x1 = bx0 + bay_w * 1.6, bx1 - bay_w * 1.6
        d.rectangle([x0, y - 6 * u, x1, y + 4 * u], fill=b.trim, outline=ink, width=int(2 * u))
        d.line([(x0, y - 42 * u), (x1, y - 42 * u)], fill=ink, width=int(4 * u))
        xs = x0
        while xs <= x1:
            d.line([(xs, y - 42 * u), (xs, y - 6 * u)], fill=ink, width=max(1, int(2.4 * u)))
            xs += 9 * u
    # corner tower
    tx0, tx1 = bx1 - 6 * u, bx1 + 120 * u
    if b.corner:
        d.rectangle([tx0, top - 30 * u, tx1, ground_y], fill=_jit(rng, b.brick, 8), outline=ink, width=int(4 * u))
        for xx in range(int(tx0 + 14 * u), int(tx1), int(18 * u)):
            d.line([(xx, top - 20 * u), (xx, ground_y)], fill=_jit(rng, (150, 58, 36), 6), width=max(1, int(1.4 * u)))
        for fl in range(b.floors):
            y1 = ground_y - fl * floor_h - 22 * u
            y0 = y1 - floor_h * 0.58
            cx = (tx0 + tx1) / 2
            d.rectangle([cx - 26 * u, y0 - 6 * u, cx + 26 * u, y1 + 6 * u], fill=b.trim)
            d.rectangle([cx - 20 * u, y0, cx + 20 * u, y1], fill=(56, 64, 58))
            if fl in b.balcony_floors:
                d.rectangle([tx0 - 8 * u, y1 + 8 * u, tx1 + 8 * u, y1 + 18 * u], fill=b.trim, outline=ink, width=int(2 * u))
                for xx in range(int(tx0 - 4 * u), int(tx1 + 6 * u), int(8 * u)):
                    d.line([(xx, y1 - 26 * u), (xx, y1 + 8 * u)], fill=ink, width=max(1, int(2.2 * u)))
        cap_top = top - 30 * u - (90 * u if b.dome else 36 * u)
        d.pieslice([tx0 - 6 * u, cap_top, tx1 + 6 * u, top - 30 * u + (90 * u if b.dome else 36 * u)], 180, 360, fill=b.trim, outline=ink, width=int(3 * u))
    bld_box = (bx0 - 14 * u, top - cap_extra, (tx1 + 8 * u) if b.corner else (bx1 + 14 * u), ground_y)

    # trees framing (plane-tree leaves)
    if f["trees"] or not any(f.values()):
        for side in (0, 1):
            tx = (70 if side == 0 else 900) * u + rng.uniform(-20, 20) * u
            d.polygon([(tx - 16 * u, ground_y + 20 * u), (tx + 16 * u, ground_y + 20 * u), (tx + 8 * u, 330 * u), (tx - 8 * u, 330 * u)], fill=(88, 70, 52), outline=ink)
            for k in range(8):
                yy = ground_y - k * 55 * u
                d.line([(tx - 10 * u, yy), (tx + 4 * u, yy - 12 * u)], fill=(214, 196, 160), width=max(1, int(3 * u)))
            for _ in range(70):
                lx = tx + rng.gauss(0, 95) * u
                ly = 300 * u + rng.gauss(0, 120) * u
                sz = rng.uniform(22, 40) * u
                col = rng.choice(greens)
                d.polygon(leaf_poly(lx, ly, sz, rng.uniform(0, math.tau)), fill=col, outline=ink)
    if f["bike"]:
        bx, by = 520 * u, ground_y + 70 * u
        for wx in (bx - 40 * u, bx + 40 * u):
            d.ellipse([wx - 30 * u, by - 30 * u, wx + 30 * u, by + 30 * u], outline=ink, width=int(4 * u))
        d.line([(bx - 40 * u, by), (bx, by - 30 * u), (bx + 40 * u, by), (bx - 10 * u, by - 34 * u)], fill=ink, width=int(4 * u))
    if f["lamp"]:
        lx = 790 * u
        d.line([(lx, ground_y + 10 * u), (lx, 520 * u)], fill=ink, width=int(6 * u))
        d.rectangle([lx - 18 * u, 490 * u, lx + 18 * u, 530 * u], fill=_jit(rng, (238, 196, 92), 6), outline=ink, width=int(3 * u))

    # border carved frame
    d.rectangle([12 * u, 12 * u, S - 12 * u, S - 12 * u], outline=ink, width=int(6 * u))

    # seal with theme name
    seal_box = _seal(d, inp.theme, 135 * u, 640 * u, 110 * u, cinnabar, paper)
    regions = [
        {"name": "建筑主体", "box": _norm(bld_box, S)},
        {"name": "主题印章", "box": _norm(seal_box, S)},
    ]
    summary = _summary("A 朱砂木刻", inp, f)
    return GenOutput(img, regions, [_hex(c) for c in [cinnabar, paper, greens[0], greens[2], b.brick]], f, summary, True)


def _seal(d: ImageDraw.ImageDraw, text: str, x: float, y: float, size: float, red, paper) -> Tuple[float, float, float, float]:
    chars = [c for c in text if not c.isspace()][:4] or ["印"]
    d.rounded_rectangle([x, y, x + size, y + size], radius=size * 0.08, fill=red)
    d.rounded_rectangle([x + size * 0.06, y + size * 0.06, x + size * 0.94, y + size * 0.94], radius=size * 0.06, outline=paper, width=max(1, int(size * 0.03)))
    n = len(chars)
    grid = 1 if n == 1 else 2
    cell = size * 0.82 / grid
    fnt = _font(int(cell * 0.9))
    # traditional seal order: right column top->bottom, then left column
    for i, ch in enumerate(chars):
        if grid == 1:
            col, row = 0, 0
        else:
            col, row = 1 - i // 2, i % 2
        cx = x + size * 0.09 + col * cell + cell / 2
        cy = y + size * 0.09 + row * cell + cell / 2
        d.text((cx, cy), ch, font=fnt, fill=paper, anchor="mm")
    return (x, y, x + size, y + size)


def _norm(box: Tuple[float, float, float, float], S: int) -> List[float]:
    return [round(max(0.0, min(1.0, v / S)), 4) for v in box]


def _summary(style: str, inp: GenInput, f: Dict[str, bool]) -> str:
    feats = "、".join(k for k, v in f.items() if v) or "默认"
    motifs = "、".join(inp.motifs) or "无"
    req = (inp.requirements or "").strip()[:60]
    return f"{style}｜主题：{inp.theme}｜元素：{motifs}｜启用特征：{feats}｜要求：{req or '无'}｜seed={inp.seed}"


# ---------------------------------------------------------------- B · cyanotype elevation

def render_cyanotype(inp: GenInput, S: int) -> GenOutput:
    rng = random.Random(inp.seed ^ 0x5A5A)
    f = extract_features([inp.theme, *inp.motifs, inp.requirements, inp.constraints])
    blue = _jit(rng, (28, 74, 134), 8)
    line = (236, 242, 250)
    faint = tuple(min(255, c + 34) for c in blue)
    img = Image.new("RGB", (S, S), blue)
    d = ImageDraw.Draw(img)
    u = S / 1000.0
    lw = max(1, int(2.2 * u))
    # paper mottling + grid
    for _ in range(500):
        x, y, r = rng.uniform(0, S), rng.uniform(0, S), rng.uniform(4, 22) * u
        d.ellipse([x - r, y - r, x + r, y + r], fill=_jit(rng, blue, 5))
    for i in range(0, 1001, 25):
        d.line([(i * u, 0), (i * u, S)], fill=faint, width=1)
        d.line([(0, i * u), (S, i * u)], fill=faint, width=1)

    b = make_building(rng, f)
    gx0, gx1, ground = 142 * u, 600 * u, 780 * u
    cap = 110 * u if b.dome else 50 * u
    head = 26 * u + ((60 * u + cap + 30 * u) if b.corner else 0)
    floor_h = (ground - 228 * u - head) / b.floors
    top = ground - b.floors * floor_h
    # facade outline
    d.rectangle([gx0, top, gx1, ground], outline=line, width=int(3.2 * u))
    d.line([(40 * u, ground), (660 * u, ground)], fill=line, width=int(4 * u))
    # cornice
    d.rectangle([gx0 - 16 * u, top - 26 * u, gx1 + 16 * u, top], outline=line, width=lw)
    d.line([(gx0 - 10 * u, top - 12 * u), (gx1 + 10 * u, top - 12 * u)], fill=line, width=lw)
    if b.corner:  # rounded corner tower in elevation
        cx = gx1 - 70 * u
        d.rectangle([cx - 60 * u, top - 60 * u, cx + 60 * u, ground], outline=line, width=lw)
        d.arc([cx - 66 * u, top - 60 * u - cap, cx + 66 * u, top - 60 * u + cap], 180, 360, fill=line, width=lw)
        d.line([(cx, top - 60 * u - cap), (cx, top - 60 * u - cap - 30 * u)], fill=line, width=lw)
    bay_w = (gx1 - gx0) / b.bays
    for fl in range(b.floors):
        y_floor = ground - fl * floor_h
        d.line([(gx0, y_floor - floor_h), (gx1, y_floor - floor_h)], fill=line, width=max(1, int(1.2 * u)))
        for i in range(b.bays):
            cx = gx0 + (i + 0.5) * bay_w
            ww = bay_w * 0.46
            y1 = y_floor - 24 * u
            y0 = y1 - floor_h * 0.6
            if b.arch_top or (fl == 0 and i == b.bays // 2):
                d.arc([cx - ww / 2, y0 - ww / 2, cx + ww / 2, y0 + ww / 2], 180, 360, fill=line, width=lw)
                d.line([(cx - ww / 2, y0), (cx - ww / 2, y1)], fill=line, width=lw)
                d.line([(cx + ww / 2, y0), (cx + ww / 2, y1)], fill=line, width=lw)
                d.line([(cx - ww / 2, y1), (cx + ww / 2, y1)], fill=line, width=lw)
            else:
                d.rectangle([cx - ww / 2, y0, cx + ww / 2, y1], outline=line, width=lw)
            d.line([(cx, y0), (cx, y1)], fill=line, width=max(1, int(1.2 * u)))
            for k in (1, 2):
                yy = y0 + (y1 - y0) * k / 3
                d.line([(cx - ww / 2, yy), (cx + ww / 2, yy)], fill=line, width=max(1, int(1.0 * u)))
        if fl in b.balcony_floors:
            yb = y_floor - floor_h + 4 * u
            d.rectangle([gx0 + bay_w, yb - 46 * u, gx1 - bay_w, yb], outline=line, width=lw)
            xx = gx0 + bay_w
            while xx < gx1 - bay_w:
                d.arc([xx, yb - 40 * u, xx + 14 * u, yb - 6 * u], 0, 360, fill=line, width=max(1, int(1.2 * u)))
                xx += 16 * u
    # brick coursing hint on ground floor
    if f["brick"]:
        for yy in range(int(ground - floor_h + 8 * u), int(ground), int(12 * u)):
            d.line([(gx0 + 4 * u, yy), (gx0 + bay_w * 0.9, yy)], fill=faint, width=1)
    # dimension lines
    d.line([(gx0, ground + 40 * u), (gx1, ground + 40 * u)], fill=line, width=max(1, int(1.4 * u)))
    for x in (gx0, gx1):
        d.line([(x - 8 * u, ground + 48 * u), (x + 8 * u, ground + 32 * u)], fill=line, width=lw)
    d.line([(50 * u, top), (50 * u, ground)], fill=line, width=max(1, int(1.4 * u)))
    for fl in range(b.floors + 1):
        y = ground - fl * floor_h
        d.line([(42 * u, y + 8 * u), (58 * u, y - 8 * u)], fill=line, width=lw)
    # detail callouts
    callouts = []
    for k, cy in enumerate((170, 380, 590)):
        cx, r = 790 * u, 90 * u
        cy = cy * u
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=line, width=int(3 * u))
        callouts.append((cx - r, cy - r, cx + r, cy + r))
        if k == 0:  # railing scrollwork
            for j in range(-3, 4):
                x = cx + j * 26 * u
                d.arc([x - 13 * u, cy - 30 * u, x + 13 * u, cy], 0, 360, fill=line, width=lw)
                d.arc([x - 13 * u, cy, x + 13 * u, cy + 30 * u], 0, 360, fill=line, width=lw)
            d.line([(cx - r * 0.9, cy - 34 * u), (cx + r * 0.9, cy - 34 * u)], fill=line, width=lw)
            d.line([(cx - r * 0.9, cy + 34 * u), (cx + r * 0.9, cy + 34 * u)], fill=line, width=lw)
        elif k == 1:  # brick bond
            for row in range(-4, 5):
                y = cy + row * 18 * u
                half = math.sqrt(max(0.0, (r * 0.92) ** 2 - (row * 18 * u) ** 2))
                d.line([(cx - half, y), (cx + half, y)], fill=line, width=max(1, int(1.4 * u)))
                off = (row % 2) * 20 * u
                x = cx - half + off
                while x < cx + half:
                    d.line([(x, y), (x, y + 18 * u)], fill=line, width=max(1, int(1.2 * u)))
                    x += 40 * u
        else:  # arched window detail
            d.arc([cx - 45 * u, cy - 70 * u, cx + 45 * u, cy + 20 * u], 180, 360, fill=line, width=lw)
            d.rectangle([cx - 45 * u, cy - 25 * u, cx + 45 * u, cy + 70 * u], outline=line, width=lw)
            d.line([(cx, cy - 70 * u), (cx, cy + 70 * u)], fill=line, width=lw)
            d.line([(cx - 45 * u, cy + 20 * u), (cx + 45 * u, cy + 20 * u)], fill=line, width=lw)
        d.line([(gx1 + 20 * u, top + (k + 0.5) * (ground - top) / 3), (cx - r, cy)], fill=faint, width=max(1, int(1.4 * u)))
    # title block
    tb = (610 * u, 695 * u, 870 * u, 785 * u)
    d.rectangle(tb, outline=line, width=lw)
    d.line([(tb[0], tb[1] + 50 * u), (tb[2], tb[1] + 50 * u)], fill=line, width=max(1, int(1.2 * u)))
    fnt_big = _font(int(34 * u))
    fnt_small = _font(int(17 * u))
    d.text((tb[0] + 12 * u, tb[1] + 25 * u), inp.theme[:8], font=fnt_big, fill=line, anchor="lm")
    d.text((tb[0] + 12 * u, tb[1] + 70 * u), ("立面 1:100  " + "/".join(inp.motifs[:3]))[:22], font=fnt_small, fill=line, anchor="lm")
    regions = [
        {"name": "立面主体", "box": _norm((gx0 - 16 * u, top - head, gx1 + 16 * u, ground), S)},
        {"name": "图签", "box": _norm(tb, S)},
    ]
    summary = _summary("B 蓝晒立面", inp, f)
    return GenOutput(img, regions, [_hex(c) for c in [blue, line, faint]], f, summary, True)


# ---------------------------------------------------------------- C · lattice repeat

def render_lattice(inp: GenInput, S: int) -> GenOutput:
    rng = random.Random(inp.seed ^ 0x33CC)
    f = extract_features([inp.theme, *inp.motifs, inp.requirements, inp.constraints])
    bg = _jit(rng, (246, 234, 212), 5)
    brick = _jit(rng, (214, 108, 66), 10)
    brick2 = _jit(rng, (190, 86, 52), 10)
    green = _jit(rng, (84, 118, 82), 10)
    sage = _jit(rng, (150, 164, 120), 10)
    ochre = _jit(rng, (222, 172, 64), 10)
    ink = (70, 52, 40)
    img = Image.new("RGB", (S, S), bg)
    d = ImageDraw.Draw(img)
    n = rng.choice([5, 6])
    cell = S / n
    # motifs come only from what the theme / elements / requirements mention: no arches, bricks or leaves the user did
    # not ask for. The window lattice is the style itself, so it is always there (and alone when nothing else matched).
    kinds = ["arch", "brick", "leaf", "lattice"]
    weights = [3 if f["arch"] else 0, 2 if f["brick"] else 0, 3 if f["trees"] else 0, 2]
    used: Dict[str, int] = {k: 0 for k in kinds}
    for r in range(n + 1):
        for c in range(n + 1):
            off = (cell / 2) if r % 2 else 0
            x0, y0 = c * cell - off, r * cell
            kind = rng.choices(kinds, weights)[0]
            used[kind] += 1
            m = cell * 0.08
            if kind == "arch":
                aw = cell - 2 * m
                d.rectangle([x0 + m, y0 + m + aw / 2, x0 + cell - m, y0 + cell - m], fill=brick)
                d.pieslice([x0 + m, y0 + m, x0 + cell - m, y0 + m + aw], 180, 360, fill=brick)
                im = cell * 0.2
                d.rectangle([x0 + im, y0 + im + (aw / 2 - (im - m)), x0 + cell - im, y0 + cell - m * 1.4], fill=green)
                d.pieslice([x0 + im, y0 + im, x0 + cell - im, y0 + im + (cell - 2 * im)], 180, 360, fill=green)
                cx = x0 + cell / 2
                d.line([(cx, y0 + im), (cx, y0 + cell - m * 1.4)], fill=bg, width=max(1, int(cell * 0.025)))
                for k in (0.48, 0.7):
                    d.line([(x0 + im, y0 + cell * k), (x0 + cell - im, y0 + cell * k)], fill=bg, width=max(1, int(cell * 0.025)))
                for k in range(5):  # voussoir bricks
                    a = math.pi + k * math.pi / 4
                    rr = aw / 2
                    px, py = x0 + cell / 2 + rr * math.cos(a), y0 + m + aw / 2 + rr * math.sin(a)
                    d.line([(px, py), (x0 + cell / 2 + (rr - cell * 0.1) * math.cos(a), y0 + m + aw / 2 + (rr - cell * 0.1) * math.sin(a))], fill=bg, width=max(1, int(cell * 0.02)))
            elif kind == "brick":
                bh = cell / 6
                for k in range(6):
                    oo = (k % 2) * cell / 4
                    for j in range(-1, 3):
                        bx = x0 + oo + j * cell / 2
                        rx0, rx1 = max(x0, bx + 3), min(x0 + cell, bx + cell / 2 - 3)
                        if rng.random() < 0.8 and rx1 - rx0 > 4:
                            d.rectangle([rx0, y0 + k * bh + 3, rx1, y0 + (k + 1) * bh - 3], fill=rng.choice([brick, brick2]))
            elif kind == "leaf":
                for _ in range(2):
                    lx, ly = x0 + cell * rng.uniform(0.3, 0.7), y0 + cell * rng.uniform(0.3, 0.7)
                    col = rng.choice([ochre, sage, green])
                    d.polygon(leaf_poly(lx, ly, cell * rng.uniform(0.22, 0.34), rng.uniform(0, math.tau)), fill=col)
                    d.line([(lx, ly), (lx + cell * 0.2, ly + cell * 0.25)], fill=ink, width=max(1, int(cell * 0.015)))
            else:
                im = cell * 0.18
                d.rectangle([x0 + im, y0 + im, x0 + cell - im, y0 + cell - im], fill=sage, outline=brick2, width=max(1, int(cell * 0.05)))
                for k in (1, 2):
                    xx = x0 + im + (cell - 2 * im) * k / 3
                    d.line([(xx, y0 + im), (xx, y0 + cell - im)], fill=bg, width=max(1, int(cell * 0.02)))
                    yy = y0 + im + (cell - 2 * im) * k / 3
                    d.line([(x0 + im, yy), (x0 + cell - im, yy)], fill=bg, width=max(1, int(cell * 0.02)))
    summary = _summary("C 窗格节奏", inp, f)
    out = GenOutput(img, [], [_hex(c) for c in [brick, sage, ochre, bg, green]], f, summary, True)
    out.cells = {k: v for k, v in used.items() if v}  # which motif kinds were actually drawn (checked by tests)
    return out


RENDERERS = {"A": render_woodcut, "B": render_cyanotype, "C": render_lattice}


# Style preferences are a deterministic tone pass on top of the composition (they never replace the three layouts).
STYLE_TONES = {
    "暖调复古": "warm",
    "清新淡雅": "light",
    "高对比": "contrast",
    "低饱和": "muted",
}


def apply_tones(img: Image.Image, prefs: Sequence[str]) -> Tuple[Image.Image, List[str]]:
    from PIL import ImageEnhance

    applied = []
    for pref in prefs or []:
        tone = STYLE_TONES.get(pref.strip())
        if not tone or pref in applied:
            continue
        if tone == "warm":
            r, g, b = img.split()
            r = r.point(lambda v: min(255, int(v * 1.05 + 6)))
            b = b.point(lambda v: int(v * 0.9))
            img = Image.merge("RGB", (r, g, b))
        elif tone == "light":
            img = ImageEnhance.Brightness(img).enhance(1.07)
            img = ImageEnhance.Color(img).enhance(0.85)
        elif tone == "contrast":
            img = ImageEnhance.Contrast(img).enhance(1.22)
        elif tone == "muted":
            img = ImageEnhance.Color(img).enhance(0.62)
        applied.append(pref.strip())
    return img, applied


def generate(slot: str, inp: GenInput, size: int) -> GenOutput:
    out = RENDERERS[slot](inp, size)
    if inp.style_prefs:
        out.image, applied = apply_tones(out.image, inp.style_prefs)
        if applied:
            out.summary = f"{out.summary}；风格偏好：{'、'.join(applied)}"
    return out


SIG_N = 32


def _edge_bits(arr, n: int, q: float) -> List[int]:
    import numpy as np

    gx = np.abs(np.diff(arr, axis=1))[:-1, :]
    gy = np.abs(np.diff(arr, axis=0))[:, :-1]
    if arr.ndim == 3:
        gx, gy = gx.max(axis=2), gy.max(axis=2)
    m = np.asarray(Image.fromarray(np.hypot(gx, gy).astype(np.float32)).resize((n, n), Image.BOX))
    return (m > np.quantile(m, q)).astype(int).ravel().tolist()


def structural_signature(img: Image.Image, n: int = SIG_N, q: float = 0.7) -> List[int]:
    """Where the strong edges are, on an n×n grid (top 30 % edge cells), computed twice: on colour channels and on
    luminance. Recolouring (channel swap, hue rotation, tone mapping) keeps one of the two maps in place; a different
    composition moves both. Returns 2·n² bits: colour-edge bits followed by luminance-edge bits."""
    import numpy as np
    from PIL import ImageFilter

    small = img.convert("RGB").resize((256, 256), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.5))
    rgb = np.asarray(small, dtype=float)
    lum = np.asarray(small.convert("L"), dtype=float)
    return _edge_bits(rgb, n, q) + _edge_bits(lum, n, q)


def hamming(a: Sequence[int], b: Sequence[int]) -> float:
    """Structural distance in [0, 1]. For structural_signature() output: the smaller of the colour-edge and
    luminance-edge mismatch rates (so a pure recolour scores near 0 on at least one map)."""
    if len(a) == len(b) == 2 * SIG_N * SIG_N:
        h = SIG_N * SIG_N
        d1 = sum(1 for x, y in zip(a[:h], b[:h]) if x != y) / h
        d2 = sum(1 for x, y in zip(a[h:], b[h:]) if x != y) / h
        return min(d1, d2)
    return sum(1 for x, y in zip(a, b) if x != y) / max(1, len(a))
