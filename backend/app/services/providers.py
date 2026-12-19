"""Image generation providers (server-side adapters).

procedural  local code-drawn artwork, always available, NOT AI (source kind: procedural / 自有)
saig        SAIG gateway via services/saig.py (image + advisory vision self-check), composed by services/compose.py;
            AI content, labelled on the print surface and in the source table
test-stub   only when STREETPRINT_ENV=test: deterministic fake *AI* provider for exercising the AI-label path in tests
"""
from __future__ import annotations

import base64
import io
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import httpx
from PIL import Image

from ..config import settings
from . import compose, procedural, saig, volc
from .jobs import FatalError, RetryableError

log = logging.getLogger("streetprint.providers")

# Each style fixes only composition and visual language. The subject must come from the theme and the user's
# elements, never from a sample theme (a fixed 「拱窗、清水红砖与梧桐叶」 here once made every theme look like 巴公房子).
STYLE_PROMPTS = {
    # Each style fixes only the visual language and layout. The SUBJECT is whatever the theme is (a building, a ship, a
    # street, an object): the templates must not decide it, or every theme comes out as the same corner building.
    "A": "朱砂木刻版画：画面主体就是该主题本身最有代表性的形象（是建筑就画建筑，是船就画船，是街巷就画街景，按主题而定），"
         "三分之二透视，背后一轮朱红圆日，暖米色宣纸底，黑色刻刀线条加朱红平涂色块；主体居中，四周留出约 12% 纸色空白边",
    "B": "蓝晒（cyanotype）工程线稿：该主题主体的正投影线稿（建筑画正立面，船画侧舷，器物画正视），无透视，"
         "普鲁士蓝底白色细线，含一处细部放大圆圈；主体居中，四周留出约 12% 蓝底空白",
    "C": "四方连续图案单元：平面纹样、无透视，取该主题主体最典型的构件与细节为母题（建筑取门窗与立面构件，船取舷窗、栏杆与烟囱，"
         "器物取纹饰），与所列元素交替排列成规整网格，米色底，砖红、朱红、墨绿三色；纹样铺满画面直到四边",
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


AI_ORDER = ("saig", "volc")  # default AI image service when the request names none: SAIG (the original), else 火山方舟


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
            "cost": "按网关计费：每套 1 次图像调用 + 1 次视觉自检" + ("；评委演示会话也可调用（STREETPRINT_ALLOW_JUDGE_AI=1）" if settings.allow_judge_ai else "；评委演示会话不调用（STREETPRINT_ALLOW_JUDGE_AI=0）"),
            "judgeAllowed": settings.allow_judge_ai,  # whether a judge demo session may spend on SAIG (server switch)
            "env": ["SAIG_BASE_URL", "SAIG_API_KEY", "SAIG_IMAGE_MODEL", "SAIG_MODEL"],
        },
        "volc": volc.status_public(),  # not a selectable provider: used only inside the SAIG path when SAIG cannot draw
        **({"test-stub": {"state": "test-only", "label": "测试桩（仅测试环境）", "model": "test-stub/1"}} if settings.is_test else {}),
    }


def prompt_body(slot: str, theme: str, motifs: List[str], requirements: str, location: str = "",
                style_prefs: Optional[List[str]] = None) -> str:
    """The creative part of an AI prompt — what the user sees and may edit before generating. Everything in it comes
    from the project (theme, its own location, elements, style preferences, requirements) plus the slot's style."""
    loc = " ".join((location or "").replace("·", " ").split())  # "武汉 · 江岸区" -> "武汉 江岸区"
    parts = [f"主题：{theme}" + (f"（{loc}）" if loc else ""), STYLE_PROMPTS[slot]]
    prefs = [s.strip() for s in (style_prefs or []) if s and s.strip()]
    if prefs:
        parts.append("风格偏好：" + "、".join(prefs[:6]))
    if motifs:
        parts.append("元素：" + "、".join(motifs))
    if requirements:
        parts.append("要求：" + requirements[:120])
    return "；".join(parts)


def prompt_tail(preserve: bool, constraints: str) -> str:
    """Clauses the server always appends, even to an edited prompt (red lines and print needs: no text / watermark)."""
    parts = []
    if preserve:
        # red line, without implying the subject must be a building: it binds whatever real object is drawn
        parts.append("必须尊重历史建筑原貌与真实实物原貌（画面中出现真实建筑、船只等对象时，不改变其结构、比例与门窗形制）"
                     + (f"；{constraints[:80]}" if constraints else ""))
    parts.append("画面无文字、无水印、无签名、无边框")
    return "；".join(parts)


def build_prompt(slot: str, theme: str, motifs: List[str], requirements: str, constraints: str, preserve: bool,
                 body: Optional[str] = None, location: str = "", style_prefs: Optional[List[str]] = None) -> str:
    """Final prompt = the user's edited body (if any) or the template body, plus the fixed tail."""
    head = (body or "").strip().rstrip("；;。.") or prompt_body(slot, theme, motifs, requirements, location, style_prefs)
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


def _saig_failure(e: saig.SaigError) -> Exception:
    if e.retryable:
        # a gateway rate limit needs more than the 2-3 s job backoff: wait at least 10 s (or its Retry-After, max 60 s)
        wait = min(60.0, max(10.0, e.retry_after or 0)) if e.kind == "rate_limited" else None
        return RetryableError(e.code, e.message, delay_s=wait)
    return FatalError(e.code, e.message, details=e.as_details())


def _draw(name: str, prompt: str, seed: int, ctx: saig.CallCtx, suffix: str = "") -> saig.ImageResult:
    c = saig.CallCtx(purpose=ctx.purpose, owner_id=ctx.owner_id, project_id=ctx.project_id, job_id=ctx.job_id, request_id=ctx.request_id + suffix)
    return saig.image(prompt, ctx=c, seed=seed) if name == "saig" else volc.image(prompt, ctx=c)


def _usable(name: str) -> bool:
    return volc.configured() if name == "volc" else saig.configured_state() == "configured" and settings.saig_image_configured


def run_saig(slot: str, prompt: str, seed: int, ctx: Optional[saig.CallCtx] = None, primary: str = "saig") -> ProviderResult:
    """Real AI path: text-to-image on the chosen service (SAIG or Volcano Ark) -> honest composition (no upscaling) ->
    advisory vision self-check (SAIG only).

    When the chosen service cannot draw (rate limit / no quota / credentials / upstream / timeout / network) and the
    other one is configured, the same prompt goes to the other one once. The version then says so: provider = the
    service that drew it, its model and request ID, and which service failed and why. Ark is not sent a seed."""
    ctx = ctx or saig.CallCtx(purpose=f"generate:{slot}")
    other = "saig" if primary == "volc" else "volc"
    names = {"saig": "SAIG", "volc": volc.LABEL}
    fallback: Optional[Dict] = None
    service = primary
    try:
        res = _draw(primary, prompt, seed, ctx)
    except saig.SaigError as e:
        if e.kind not in volc.FALLBACK_KINDS or not _usable(other):
            raise _saig_failure(e)
        log.warning("%s image failed (%s), falling back to %s rid=%s", primary, e.kind, other, ctx.request_id)
        try:
            res = _draw(other, prompt, seed, ctx, suffix="-" + other)
        except saig.SaigError as e2:
            msg = f"{e.message}；已自动改用{names[other]}，也失败：{e2.message}"
            if e.retryable or e2.retryable:
                raise RetryableError(e.code, msg, delay_s=getattr(_saig_failure(e), "delay_s", None))
            raise FatalError(e.code, msg, details={**e.as_details(), "fallback": e2.as_details()})
        service = other
        fallback = {"from": primary, "reason": e.kind, "httpStatus": e.http_status, "saigMessage": e.message[:200],
                    "saigUpstreamRequestId": e.upstream_id}
    try:
        raw = Image.open(io.BytesIO(res.raw))
        raw.load()
    except Exception:
        raise FatalError("UPSTREAM_BAD_RESPONSE", f"{names[service]} 返回的不是可解码图像")
    raw = raw.convert("RGB")
    comp = compose.compose(slot, raw, seed)
    if service != "saig":  # Ark drew it: the advisory check is a SAIG call; skip it (SAIG may be the one that just failed)
        check = {"status": "off", "note": (f"SAIG 出图失败（{fallback['reason']}），已改用{volc.LABEL}" if fallback else f"{volc.LABEL}出图")
                 + "；未做 SAIG 视觉自检"}
    else:
        vctx = saig.CallCtx(purpose=f"selfcheck:{slot}", owner_id=ctx.owner_id, project_id=ctx.project_id, job_id=ctx.job_id, request_id=ctx.request_id + "-v")
        check = vision_selfcheck(raw, vctx)
    raw_png = io.BytesIO()
    raw.save(raw_png, "PNG")
    return ProviderResult(
        image=comp.image,
        provider=service,
        model_version=res.model,
        request_id=res.upstream_id or res.request_id,
        seed=seed if service == "saig" else None,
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
                        "upstreamRequestId": res.upstream_id, "latencyMs": res.latency_ms, "attempts": res.attempts, "service": service},
                "fallback": fallback,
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
