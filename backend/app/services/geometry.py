"""Print geometry in millimetres. Single source of truth for preview, preflight and PDF output.

Coordinate frame for placement maths: origin at the top-left of the *bleed box*, x to the right, y down, mm.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

MM_PER_INCH = 25.4
PT_PER_MM = 72.0 / 25.4

# Example specs from docs/fixtures/print-spec.json. Only these are seeded; users may edit and save their own.
DEFAULT_SPECS: List[Dict] = [
    {"product": "postcard", "label": "明信片", "width_mm": 148, "height_mm": 100, "bleed_mm": 3, "safe_inset_mm": 5, "dpi": 300},
    {"product": "tote-print", "label": "帆布袋印花区", "width_mm": 200, "height_mm": 240, "bleed_mm": 3, "safe_inset_mm": 5, "dpi": 300},
    {"product": "magnet", "label": "冰箱贴", "width_mm": 60, "height_mm": 60, "bleed_mm": 3, "safe_inset_mm": 5, "dpi": 300},
]
PRODUCTS = [s["product"] for s in DEFAULT_SPECS]
PRODUCT_SHORT = {"postcard": "明信片", "tote-print": "帆布袋", "magnet": "冰箱贴"}

MIN_DIM_MM = 10.0
MAX_DIM_MM = 1000.0
MAX_BLEED_MM = 20.0
MIN_DPI = 150
MAX_DPI = 1200


class SpecError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True)
class Spec:
    product: str
    label: str
    width_mm: float
    height_mm: float
    bleed_mm: float
    safe_inset_mm: float
    dpi: int

    @property
    def bleed_w_mm(self) -> float:
        return self.width_mm + 2 * self.bleed_mm

    @property
    def bleed_h_mm(self) -> float:
        return self.height_mm + 2 * self.bleed_mm

    @property
    def raster_px(self) -> Tuple[int, int]:
        """Minimum raster size covering the bleed box at the spec dpi: ceil(mm * dpi / 25.4)."""
        return (min_px(self.bleed_w_mm, self.dpi), min_px(self.bleed_h_mm, self.dpi))

    @property
    def trim_rect(self) -> Tuple[float, float, float, float]:
        b = self.bleed_mm
        return (b, b, b + self.width_mm, b + self.height_mm)

    @property
    def safe_rect(self) -> Tuple[float, float, float, float]:
        b, s = self.bleed_mm, self.safe_inset_mm
        return (b + s, b + s, b + self.width_mm - s, b + self.height_mm - s)

    def summary(self) -> Dict:
        d = asdict(self)
        d.update(
            bleed_size_mm=[round(self.bleed_w_mm, 3), round(self.bleed_h_mm, 3)],
            raster_px=list(self.raster_px),
            safe_size_mm=[round(self.width_mm - 2 * self.safe_inset_mm, 3), round(self.height_mm - 2 * self.safe_inset_mm, 3)],
        )
        return d


def min_px(mm: float, dpi: int) -> int:
    # round to 1e-9 first so 154mm@300dpi = 1818.897.. -> 1819 and exact integers are not bumped by float noise
    return int(math.ceil(round(mm * dpi / MM_PER_INCH, 9)))


def validate_spec(d: Dict) -> Spec:
    """Validate a user-supplied spec. Raises SpecError on the first invalid field (nothing is persisted)."""

    def num(name: str) -> float:
        v = d.get(name)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise SpecError(name, f"{name} 必须是有限数字")
        return float(v)

    product = str(d.get("product") or "").strip()
    if not product:
        raise SpecError("product", "缺少产品 ID")
    w, h, b, s = num("width_mm"), num("height_mm"), num("bleed_mm"), num("safe_inset_mm")
    dpi_v = d.get("dpi", 300)
    if isinstance(dpi_v, bool) or not isinstance(dpi_v, (int, float)) or int(dpi_v) != dpi_v:
        raise SpecError("dpi", "dpi 必须是整数")
    dpi = int(dpi_v)
    if w <= 0:
        raise SpecError("width_mm", "成品宽度必须大于 0 mm")
    if h <= 0:
        raise SpecError("height_mm", "成品高度必须大于 0 mm")
    if w < MIN_DIM_MM or h < MIN_DIM_MM:
        raise SpecError("width_mm" if w < MIN_DIM_MM else "height_mm", f"成品尺寸不得小于 {MIN_DIM_MM:g} mm")
    if w > MAX_DIM_MM or h > MAX_DIM_MM:
        raise SpecError("width_mm" if w > MAX_DIM_MM else "height_mm", f"成品尺寸不得大于 {MAX_DIM_MM:g} mm")
    if b < 0:
        raise SpecError("bleed_mm", "出血不能为负数")
    if b > MAX_BLEED_MM:
        raise SpecError("bleed_mm", f"出血不得大于 {MAX_BLEED_MM:g} mm")
    if s < 0:
        raise SpecError("safe_inset_mm", "安全内缩不能为负数")
    if 2 * s >= min(w, h):
        raise SpecError("safe_inset_mm", "安全内缩过大，安全区为空")
    if dpi < MIN_DPI or dpi > MAX_DPI:
        raise SpecError("dpi", f"dpi 需在 {MIN_DPI}–{MAX_DPI}")
    label = str(d.get("label") or product)[:40]
    return Spec(product, label, w, h, b, s, dpi)


@dataclass(frozen=True)
class Transform:
    scale_x: float = 1.0
    scale_y: float = 1.0
    offset_x_mm: float = 0.0
    offset_y_mm: float = 0.0


MIN_SCALE = 0.2
MAX_SCALE = 4.0
EPS = 1e-6


def validate_transform(t: Transform) -> None:
    for name in ("scale_x", "scale_y", "offset_x_mm", "offset_y_mm"):
        v = getattr(t, name)
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            raise SpecError(name, f"{name} 必须是有限数字")
    if not (MIN_SCALE <= t.scale_x <= MAX_SCALE and MIN_SCALE <= t.scale_y <= MAX_SCALE):
        raise SpecError("scale", f"缩放需在 {int(MIN_SCALE*100)}%–{int(MAX_SCALE*100)}%")
    if abs(t.offset_x_mm) > 500 or abs(t.offset_y_mm) > 500:
        raise SpecError("offset", "位移超出范围（±500 mm）")


@dataclass(frozen=True)
class Placed:
    """Placed master rectangle in bleed-box mm coordinates plus derived quality facts."""

    x0: float
    y0: float
    w: float
    h: float
    covers_bleed: bool
    covers_trim: bool
    effective_ppi: float
    uncovered_mm2: float

    def as_dict(self) -> Dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def place(spec: Spec, master_w_px: int, master_h_px: int, t: Transform) -> Placed:
    """Scale 1.0 = 'cover' fit of the master onto the bleed box, centred; offsets move the master centre."""
    bw, bh = spec.bleed_w_mm, spec.bleed_h_mm
    base = max(bw / master_w_px, bh / master_h_px)  # mm per master px at 100 %
    w = master_w_px * base * t.scale_x
    h = master_h_px * base * t.scale_y
    x0 = bw / 2 + t.offset_x_mm - w / 2
    y0 = bh / 2 + t.offset_y_mm - h / 2
    covers_bleed = x0 <= EPS and y0 <= EPS and x0 + w >= bw - EPS and y0 + h >= bh - EPS
    tx0, ty0, tx1, ty1 = spec.trim_rect
    covers_trim = x0 <= tx0 + EPS and y0 <= ty0 + EPS and x0 + w >= tx1 - EPS and y0 + h >= ty1 - EPS
    ppi = min(master_w_px / (w / MM_PER_INCH), master_h_px / (h / MM_PER_INCH))
    ix = max(0.0, min(bw, x0 + w) - max(0.0, x0))
    iy = max(0.0, min(bh, y0 + h) - max(0.0, y0))
    uncovered = bw * bh - ix * iy
    return Placed(x0, y0, w, h, covers_bleed, covers_trim, ppi, max(0.0, uncovered))


def region_to_mm(placed: Placed, region: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    """Normalised master region (0..1, x0,y0,x1,y1) -> bleed-box mm rect."""
    rx0, ry0, rx1, ry1 = region
    return (placed.x0 + rx0 * placed.w, placed.y0 + ry0 * placed.h, placed.x0 + rx1 * placed.w, placed.y0 + ry1 * placed.h)


def rect_inside(inner: Tuple[float, float, float, float], outer: Tuple[float, float, float, float], tol: float = 1e-6) -> bool:
    return inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol and inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol


def rect_intersects(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def pdf_layout(spec: Spec, mark_len_mm: float = 5.0, mark_gap_mm: float = 1.0, slug_extra_mm: float = 6.0) -> Dict[str, float]:
    """Page layout for the production PDF (mm, PDF origin bottom-left).

    MediaBox is enlarged beyond the BleedBox so crop marks and the slug line sit outside the finished size.
    """
    b = spec.bleed_mm
    margin = b + mark_gap_mm + mark_len_mm + slug_extra_mm  # trim -> media edge
    return {
        "margin": margin,
        "media_w": spec.width_mm + 2 * margin,
        "media_h": spec.height_mm + 2 * margin,
        "trim_x0": margin,
        "trim_y0": margin,
        "bleed_x0": margin - b,
        "bleed_y0": margin - b,
        "mark_len": mark_len_mm,
        "mark_gap": mark_gap_mm,
    }


def mm_to_pt(v: float) -> float:
    return v * PT_PER_MM


def spec_from_row(row) -> Spec:
    return Spec(row.product, row.label, float(row.width_mm), float(row.height_mm), float(row.bleed_mm), float(row.safe_inset_mm), int(row.dpi))


def transform_from_row(row) -> Transform:
    return Transform(float(row.scale_x), float(row.scale_y), float(row.offset_x_mm), float(row.offset_y_mm))


def safe_rect_for(spec: Spec) -> Tuple[float, float, float, float]:
    return spec.safe_rect


def label_rect(spec: Spec, label_w_mm: float = 13.0, label_h_mm: float = 4.2) -> Tuple[float, float, float, float]:
    """Where the visible 'AI 生成' mark goes: bottom-right corner inside the safe area (bleed-box coords)."""
    sx0, sy0, sx1, sy1 = spec.safe_rect
    return (sx1 - label_w_mm, sy1 - label_h_mm, sx1, sy1)


def describe_label_position(spec: Spec) -> str:
    r = label_rect(spec)
    right = spec.bleed_mm + spec.width_mm - r[2]
    bottom = spec.bleed_mm + spec.height_mm - r[3]
    return f"印面右下角，安全区内；距右裁切线 {right:g} mm、距下裁切线 {bottom:g} mm；标签 {r[2]-r[0]:g}×{r[3]-r[1]:g} mm"


def optional_float(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
