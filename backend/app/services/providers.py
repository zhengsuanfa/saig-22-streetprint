"""Image generation providers (server-side adapters).

procedural  local code-drawn artwork, always available, NOT AI (source kind: procedural / 自有)
saig        SAIG gateway via services/saig.py (image + advisory vision self-check), composed by services/compose.py;
            AI content, labelled on the print surface and in the source table
test-stub   only when STREETPRINT_ENV=test: deterministic fake *AI* provider for exercising the AI-label path in tests
"""
from __future__ import annotations

import base64
import io
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import httpx
from PIL import Image

from ..config import settings
from . import compose, procedural, saig
from .jobs import FatalError, RetryableError

# Each style fixes only composition and visual language. The subject must come from the theme and the user's
# elements, never from a sample theme (a fixed 「拱窗、清水红砖与梧桐叶」 here once made every theme look like 巴公房子).
STYLE_PROMPTS = {
    "A": "朱砂木刻版画：街角透视视角，一座主体建筑位于画面中部，朱红色太阳在建筑后方，暖米色宣纸底，黑色刻刀线条加朱红平涂色块；主体居中，四周留出约 12% 纸色空白边",
    "B": "蓝晒（cyanotype）建筑立面正投影线稿：正立面、无透视，普鲁士蓝底白色细线，含一处细部放大圆圈；主体居中，四周留出约 12% 蓝底空白",
    "C": "窗格四方连续图案单元：平面纹样、无透视，以该主题建筑的窗格、门洞与立面构件为母题，与所列元素交替排列成规整网格，米色底，砖红、朱红、墨绿三色；纹样铺满画面直到四边",
}

@dataclass
class ProviderResult:
    image: Image.Image
    provider: str
    model_version: str
    request_id: str
    seed: Optional[int]
    prompt_summary: str
    ai_generated: bool
    key_regions: List[Dict]
    palette: List[str]
    depicts_architecture: bool
    meta: Dict = field(default_factory=dict)


def provider_status() -> Dict[str, Dict]:
    st = saig.status_public()
    usable = st["state"] in ("configured", "available", "upstream_error")
    return {
        "procedural": {"state": "ready", "label": "本地程序化生成（非 AI）", "model": procedural.GENERATOR_VERSION, "cost": "免费，本机运行"},
        "saig": {
            # configured = can be called; health = what the last real call said (真实可用 / 上游故障 / 尚未实测)
            "state": "configured" if usable else st["state"],
            "health": st["state"],
            "healthLabel": st["label"],
            "label": "SAIG 图像网关（AI 生成）",
            "model": settings.saig_image_model if usable else "",
            "textModel": st["textModel"],
            "visionModel": st["visionModel"],
            "lastOkAt": st.get("lastOkAt"),
            "lastError": st.get("lastError"),
            "cost": "按网关计费：每套 1 次图像调用 + 1 次视觉自检；评委演示默认不调用",
            "env": ["SAIG_BASE_URL", "SAIG_API_KEY", "SAIG_IMAGE_MODEL", "SAIG_MODEL"],
        },
        **({"test-stub": {"state": "test-only", "label": "测试桩（仅测试环境）", "model": "test-stub/1"}} if settings.is_test else {}),
    }


def prompt_body(slot: str, theme: str, motifs: List[str], requirements: str) -> str:
    """The creative part of an AI prompt — what the user sees and may edit before generating."""
    parts = [f"主题：武汉江岸{theme}", STYLE_PROMPTS[slot]]
    if motifs:
        parts.append("元素：" + "、".join(motifs))
    if requirements:
        parts.append("要求：" + requirements[:120])
    return "；".join(parts)


def prompt_tail(preserve: bool, constraints: str) -> str:
    """Clauses the server always appends, even to an edited prompt (red lines and print needs: no text / watermark)."""
    parts = []
    if preserve:
        parts.append("必须尊重历史建筑原貌，不改变建筑结构、比例与门窗形制" + (f"；{constraints[:80]}" if constraints else ""))
    parts.append("画面无文字、无水印、无签名、无边框")
    return "；".join(parts)


def build_prompt(slot: str, theme: str, motifs: List[str], requirements: str, constraints: str, preserve: bool,
                 body: Optional[str] = None) -> str:
    """Final prompt = the user's edited body (if any) or the template body, plus the fixed tail."""
    head = (body or "").strip().rstrip("；;。.") or prompt_body(slot, theme, motifs, requirements)
    return head + "；" + prompt_tail(preserve, constraints)


def run_procedural(slot: str, inp: procedural.GenInput, size: int) -> ProviderResult:
    out = procedural.generate(slot, inp, size)
    return ProviderResult(
        image=out.image,
        provider="procedural",
        model_version=procedural.GENERATOR_VERSION,
        request_id=f"proc-{uuid.uuid4().hex[:12]}",
        seed=inp.seed,
        prompt_summary=out.summary,
        ai_generated=False,
        key_regions=out.key_regions,
        palette=out.palette,
        depicts_architecture=out.depicts_architecture,
        meta={"features": out.features},
    )


VISION_SCHEMA = {
    "type": "object",
    "required": ["has_text", "subject_cropped", "note"],
    "properties": {
        "has_text": {"type": "boolean"},
        "text_garbled": {"type": "boolean"},
        "subject_cropped": {"type": "boolean"},
        "note": {"type": "string", "maxLength": 80},
    },
}
VISION_PROMPT = (
    "你是印前辅助检查员。看这张文创图案草图，只输出 JSON：has_text 画面里是否出现文字或像文字的笔画；"
    "text_garbled 若有文字是否为乱码或错字（没有文字填 false）；subject_cropped 主体是否被画面边缘截断；"
    "note 不超过 30 字的说明。只做辅助提示，不判断历史准确性。"
)


def vision_selfcheck(img: Image.Image, ctx: saig.CallCtx) -> Dict:
    """Advisory only: flags text/garbled text/cropped subject. Never blocks, never replaces the human architecture review."""
    if not settings.saig_vision_check:
        return {"status": "off", "note": "SAIG_VISION_CHECK=0，未做视觉自检"}
    small = img.convert("RGB").copy()
    small.thumbnail((768, 768))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=85)
    try:
        out = saig.vision_json(VISION_PROMPT, buf.getvalue(), VISION_SCHEMA, ctx=ctx)
    except saig.SaigError as e:
        return {"status": "error", "code": e.code, "message": e.message[:120], "model": settings.saig_vision_model}
    d = out["data"]
    flags = [k for k in ("has_text", "text_garbled", "subject_cropped") if d.get(k)]
    return {"status": "flagged" if flags else "clear", "flags": flags, "note": str(d.get("note", ""))[:80], "model": settings.saig_vision_model,
            "upstreamRequestId": out["calls"][-1]["upstreamRequestId"], "repairs": out["repairs"], "advisory": True}


def run_saig(slot: str, prompt: str, seed: int, ctx: Optional[saig.CallCtx] = None) -> ProviderResult:
    """Real AI path: SAIG text-to-image -> honest composition (no upscaling) -> advisory vision self-check."""
    ctx = ctx or saig.CallCtx(purpose=f"generate:{slot}")
    try:
        res = saig.image(prompt, ctx=ctx, seed=seed)
    except saig.SaigError as e:
        if e.retryable:
            raise RetryableError(e.code, e.message)
        raise FatalError(e.code, e.message, details=e.as_details())
    try:
        raw = Image.open(io.BytesIO(res.raw))
        raw.load()
    except Exception:
        raise FatalError("UPSTREAM_BAD_RESPONSE", "SAIG 返回的不是可解码图像")
    raw = raw.convert("RGB")
    comp = compose.compose(slot, raw, seed)
    vctx = saig.CallCtx(purpose=f"selfcheck:{slot}", owner_id=ctx.owner_id, project_id=ctx.project_id, job_id=ctx.job_id, request_id=ctx.request_id + "-v")
    check = vision_selfcheck(raw, vctx)
    raw_png = io.BytesIO()
    raw.save(raw_png, "PNG")
    return ProviderResult(
        image=comp.image,
        provider="saig",
        model_version=res.model,
        request_id=res.upstream_id or res.request_id,
        seed=seed,
        prompt_summary=prompt[:300],
        ai_generated=True,
        key_regions=comp.key_regions,
        palette=comp.palette,
        depicts_architecture=True,
        meta={
            "latency_ms": res.latency_ms,
            "raw_png": raw_png.getvalue(),
            "ai_meta": {
                "raw": {"px": list(raw.size), "model": res.model, "sizeRequested": res.size_requested, "saigRequestId": res.request_id,
                        "upstreamRequestId": res.upstream_id, "latencyMs": res.latency_ms, "attempts": res.attempts},
                "compose": comp.recipe,
                "visionCheck": check,
                "prompt": prompt[:1500],
            },
        },
    )


def run_test_stub(slot: str, inp: procedural.GenInput, prompt: str, size: int) -> ProviderResult:
    if not settings.is_test:
        raise FatalError("PROVIDER_NOT_AVAILABLE", "测试桩仅在测试环境可用")
    out = procedural.generate(slot, inp, size)
    return ProviderResult(
        image=out.image,
        provider="test-stub",
        model_version="test-stub/1",
        request_id=f"stub-{uuid.uuid4().hex[:10]}",
        seed=inp.seed,
        prompt_summary=prompt[:300],
        ai_generated=True,
        key_regions=out.key_regions,
        palette=out.palette,
        depicts_architecture=True,
    )
