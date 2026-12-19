"""Image generation providers (server-side adapters).

procedural  local code-drawn artwork, always available, NOT AI (source kind: procedural / 自有)
saig        OpenAI-compatible image gateway (SAIG_BASE_URL / SAIG_API_KEY / SAIG_IMAGE_MODEL); AI content, must be labelled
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
from . import procedural
from .jobs import FatalError, RetryableError

STYLE_PROMPTS = {
    "A": "朱砂木刻版画风格，暖米色纸底，朱红色太阳，刻刀线条与平涂色块，街角视角",
    "B": "蓝晒（cyanotype）建筑立面图风格，普鲁士蓝底白色线稿，含细部放大圆圈与图签",
    "C": "窗格节奏四方连续图案，米色底，拱窗、砖块与梧桐叶交替排列，无透视",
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
    return {
        "procedural": {"state": "ready", "label": "本地程序化生成（非 AI）", "model": procedural.GENERATOR_VERSION, "cost": "免费，本机运行"},
        "saig": {
            "state": "configured" if settings.saig_configured else "unconfigured",
            "label": "SAIG 图像网关（AI）",
            "model": settings.saig_image_model if settings.saig_configured else "",
            "cost": "按网关计费；未授权前不调用",
            "env": ["SAIG_BASE_URL", "SAIG_API_KEY", "SAIG_IMAGE_MODEL"],
        },
        **({"test-stub": {"state": "test-only", "label": "测试桩（仅测试环境）", "model": "test-stub/1"}} if settings.is_test else {}),
    }


def build_prompt(slot: str, theme: str, motifs: List[str], requirements: str, constraints: str, preserve: bool) -> str:
    parts = [f"主题：武汉江岸{theme}", STYLE_PROMPTS[slot]]
    if motifs:
        parts.append("元素：" + "、".join(motifs))
    if requirements:
        parts.append("要求：" + requirements[:120])
    if preserve:
        parts.append("必须尊重历史建筑原貌，不改变建筑结构、比例与门窗形制" + (f"；{constraints[:80]}" if constraints else ""))
    parts.append("画面无文字、无水印、无签名")
    return "；".join(parts)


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


AI_DEFAULT_REGIONS = [{"name": "画面中心（AI 图默认关键区）", "box": [0.22, 0.25, 0.78, 0.75]}]


def run_saig(slot: str, prompt: str, seed: int) -> ProviderResult:
    if not settings.saig_configured:
        raise FatalError("PROVIDER_NOT_CONFIGURED", "SAIG 图像网关未配置（缺 SAIG_BASE_URL / SAIG_API_KEY / SAIG_IMAGE_MODEL）")
    url = f"{settings.saig_base_url}/images/generations"
    body = {"model": settings.saig_image_model, "prompt": prompt, "n": 1, "size": settings.saig_image_size.replace("x", "*") if "qwen" in settings.saig_image_model else settings.saig_image_size, "seed": seed}
    headers = {"Authorization": f"Bearer {settings.saig_api_key}", "Content-Type": "application/json"}
    t0 = time.time()
    try:
        with httpx.Client(timeout=settings.saig_timeout_s) as cli:
            r = cli.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise RetryableError("UPSTREAM_TIMEOUT", f"SAIG 网关超时（>{settings.saig_timeout_s:g}s）")
    except httpx.HTTPError as e:
        raise RetryableError("UPSTREAM_UNAVAILABLE", f"SAIG 网关连接失败：{type(e).__name__}")
    rid = r.headers.get("x-request-id") or r.headers.get("request-id") or ""
    if r.status_code in (401, 403):
        raise FatalError("UPSTREAM_AUTH", f"SAIG 网关拒绝凭据（HTTP {r.status_code}）")
    if r.status_code == 429 or r.status_code >= 500:
        raise RetryableError("UPSTREAM_FAILED", f"SAIG 网关 HTTP {r.status_code}")
    if r.status_code >= 400:
        raise FatalError("UPSTREAM_REJECTED", f"SAIG 网关拒绝请求（HTTP {r.status_code}）", details=r.text[:300])
    data = r.json()
    rid = rid or str(data.get("id") or data.get("request_id") or "")
    item = (data.get("data") or [{}])[0]
    if item.get("b64_json"):
        raw = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        try:
            with httpx.Client(timeout=settings.saig_timeout_s) as cli:
                raw = cli.get(item["url"]).content
        except httpx.HTTPError:
            raise RetryableError("UPSTREAM_FAILED", "下载生成图失败")
    else:
        raise FatalError("UPSTREAM_BAD_RESPONSE", "网关返回中没有图像")
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    return ProviderResult(
        image=img,
        provider="saig",
        model_version=str(data.get("model") or settings.saig_image_model),
        request_id=rid or f"saig-{uuid.uuid4().hex[:10]}",
        seed=seed,
        prompt_summary=prompt[:300],
        ai_generated=True,
        key_regions=AI_DEFAULT_REGIONS,
        palette=[],
        depicts_architecture=True,
        meta={"latency_ms": int((time.time() - t0) * 1000)},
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
