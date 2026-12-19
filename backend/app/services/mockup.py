"""Scene mock-ups for preview only (shadows, cloth, perspective-free product silhouettes). Never placed in production PDFs."""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter

from .geometry import Spec

BG = (236, 222, 200)


def _trim_crop(raster: Image.Image, spec: Spec) -> Image.Image:
    pw, ph = raster.size
    sx, sy = pw / spec.bleed_w_mm, ph / spec.bleed_h_mm
    b = spec.bleed_mm
    return raster.crop((round(b * sx), round(b * sy), round((b + spec.width_mm) * sx), round((b + spec.height_mm) * sy)))


def _shadow(canvas: Image.Image, box, radius: int = 18, offset=(10, 14), alpha: int = 90) -> None:
    sh = Image.new("L", canvas.size, 0)
    d = ImageDraw.Draw(sh)
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]], radius=radius, fill=alpha)
    sh = sh.filter(ImageFilter.GaussianBlur(16))
    dark = Image.new("RGB", canvas.size, (90, 66, 44))
    canvas.paste(dark, (0, 0), sh)


def mockup(raster: Image.Image, spec: Spec, W: int = 1200, H: int = 900) -> Image.Image:
    art = _trim_crop(raster, spec)
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    for y in range(0, H, 6):  # linen texture
        d.line([(0, y), (W, y)], fill=(230, 214, 190), width=1)
    if spec.product == "tote-print":
        bag_w, bag_h = 640, 700
        x0, y0 = (W - bag_w) // 2, 170
        _shadow(canvas, (x0, y0, x0 + bag_w, y0 + bag_h), radius=24)
        d.rounded_rectangle([x0, y0, x0 + bag_w, y0 + bag_h], radius=20, fill=(242, 234, 216), outline=(210, 196, 170), width=3)
        for hx in (x0 + 150, x0 + bag_w - 150):
            d.arc([hx - 90, y0 - 150, hx + 90, y0 + 60], 180, 360, fill=(226, 214, 190), width=26)
        aw = 420
        ah = int(aw * spec.height_mm / spec.width_mm)
        art_r = art.resize((aw, ah), Image.LANCZOS)
        canvas.paste(art_r, ((W - aw) // 2, y0 + 90))
    elif spec.product == "magnet":
        s = 420
        x0, y0 = (W - s) // 2, (H - s) // 2
        _shadow(canvas, (x0, y0, x0 + s, y0 + s), radius=40, offset=(14, 18), alpha=110)
        m = Image.new("L", (s, s), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, s - 1, s - 1], radius=36, fill=255)
        canvas.paste(art.resize((s, s), Image.LANCZOS), (x0, y0), m)
        gloss = Image.new("L", (s, s), 0)
        ImageDraw.Draw(gloss).polygon([(0, 0), (s * 0.55, 0), (0, s * 0.45)], fill=40)
        canvas.paste(Image.new("RGB", (s, s), (255, 255, 255)), (x0, y0), Image.composite(gloss, Image.new("L", (s, s), 0), m))
        d.rounded_rectangle([x0, y0, x0 + s, y0 + s], radius=36, outline=(200, 186, 160), width=3)
    else:
        aw = 820
        ah = int(aw * spec.height_mm / spec.width_mm)
        x0, y0 = (W - aw) // 2, (H - ah) // 2
        _shadow(canvas, (x0, y0, x0 + aw, y0 + ah), radius=6)
        canvas.paste(art.resize((aw, ah), Image.LANCZOS), (x0, y0))
        d.rectangle([x0, y0, x0 + aw, y0 + ah], outline=(250, 246, 238), width=10)
    return canvas
