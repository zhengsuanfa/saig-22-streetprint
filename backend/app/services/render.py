"""Apply a placement transform to a master image and produce the bleed-box raster for one product.

The same geometry.place() result drives the browser preview (returned by the API), preflight and this raster.
"""
from __future__ import annotations

from typing import Tuple

from PIL import Image

from .geometry import Placed, Spec

PAPER_WHITE = (255, 255, 255)


def render_bleed_raster(master: Image.Image, spec: Spec, placed: Placed) -> Image.Image:
    """Raster covering exactly the bleed box at >= spec.dpi. Uncovered areas stay paper white (preflight blocks them)."""
    pw, ph = spec.raster_px
    bw, bh = spec.bleed_w_mm, spec.bleed_h_mm
    sx, sy = pw / bw, ph / bh  # px per mm in output
    mw, mh = master.size
    # visible intersection of placed master and bleed box (mm)
    ix0, iy0 = max(0.0, placed.x0), max(0.0, placed.y0)
    ix1, iy1 = min(bw, placed.x0 + placed.w), min(bh, placed.y0 + placed.h)
    out = Image.new("RGB", (pw, ph), PAPER_WHITE)
    if ix1 <= ix0 or iy1 <= iy0:
        return out
    # source box in master px (float)
    kx, ky = mw / placed.w, mh / placed.h
    box = ((ix0 - placed.x0) * kx, (iy0 - placed.y0) * ky, (ix1 - placed.x0) * kx, (iy1 - placed.y0) * ky)
    box = (max(0.0, box[0]), max(0.0, box[1]), min(float(mw), box[2]), min(float(mh), box[3]))
    # destination px rect
    dx0, dy0 = int(round(ix0 * sx)), int(round(iy0 * sy))
    dx1, dy1 = int(round(ix1 * sx)), int(round(iy1 * sy))
    dw, dh = max(1, dx1 - dx0), max(1, dy1 - dy0)
    part = master.convert("RGB").resize((dw, dh), Image.LANCZOS, box=box)
    out.paste(part, (dx0, dy0))
    return out


def thumbnail(img: Image.Image, size: int = 720) -> Image.Image:
    t = img.convert("RGB").copy()
    t.thumbnail((size, size), Image.LANCZOS)
    return t


def to_jpeg_bytes(img: Image.Image, quality: int = 88) -> bytes:
    import io

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def to_png_bytes(img: Image.Image) -> bytes:
    import io

    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def size_of(img: Image.Image) -> Tuple[int, int]:
    return img.size
