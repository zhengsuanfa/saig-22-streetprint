"""Volcano Engine Ark (火山方舟) text-to-image — server-side fallback used only when SAIG cannot produce an image
(rate-limited / out of quota / credentials refused / upstream down / timeout / network / not configured).

Same rules as the SAIG client: the key stays on the server (VOLC_ARK_API_KEY, never logged or returned), every call is
audited in ai_calls (model = the Seedream model that actually drew the image), and the test environment never calls the
real service unless a fake transport is injected. Ark adds a visible watermark by default; we ask for none because the
print master carries our own 「AI 生成」 label, and the prompt forbids text in the picture.
"""
from __future__ import annotations

import base64
import logging
import re
import time
from typing import Any, Callable, Dict, Optional

import httpx

from ..config import settings
from . import saig

log = logging.getLogger("streetprint.volc")
LABEL = "火山方舟"
# SAIG failures after which the Ark fallback is tried. A refused prompt (bad_request) or an unreadable answer is not
# retried elsewhere: another model would not fix the request.
FALLBACK_KINDS = {"rate_limited", "upstream", "timeout", "network", "auth", "forbidden", "not_configured"}

Transport = Callable[[str, str, Dict[str, Any], float], httpx.Response]


def _default_transport(method: str, url: str, body: Dict[str, Any], timeout: float) -> httpx.Response:
    headers = {"Authorization": f"Bearer {settings.volc_api_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10.0, timeout))) as cli:
        return cli.get(url, headers=headers) if method == "GET" else cli.post(url, json=body, headers=headers)


_transport: Transport = _default_transport


def set_transport(t: Optional[Transport]) -> None:
    """Tests only: inject a fake transport (never used in dev/prod)."""
    global _transport
    _transport = t or _default_transport


def configured() -> bool:
    return bool(settings.volc_api_key and settings.volc_image_model and settings.volc_base_url)


_ACCOUNT = re.compile(r"(account\s*(?:id)?\s*[:：]?\s*)\d{5,}", re.I)


def scrub(text: Any) -> str:
    # both key literals and anything key-shaped (saig.scrub), plus the Ark account number Ark puts in some errors
    return _ACCOUNT.sub(lambda m: m.group(1) + "***", saig.scrub(text))


def status_public() -> Dict[str, Any]:
    on = configured()
    return {"state": "configured" if on else "unconfigured", "health": "configured" if on else "unconfigured",
            "healthLabel": "已配置（可选；SAIG 出图失败时也自动改用）" if on else "未配置",
            "label": f"{LABEL}图像（Seedream）", "model": settings.volc_image_model if on else "",
            "env": ["VOLC_ARK_API_KEY", "VOLC_ARK_BASE_URL", "VOLC_ARK_IMAGE_MODEL"],
            "judgeAllowed": settings.allow_judge_ai,
            "cost": "按火山方舟计费：选它时每套 1 次图像调用（不做 SAIG 视觉自检）；选 SAIG 时只在 SAIG 出图失败后改用"}


def _fail(kind: str, msg: str, **kw) -> saig.SaigError:
    return saig.SaigError(kind, msg, **kw)


def image(prompt: str, *, ctx: saig.CallCtx, size: Optional[str] = None) -> saig.ImageResult:
    if not configured():
        raise _fail("not_configured", f"{LABEL}未配置（服务端缺 VOLC_ARK_API_KEY / VOLC_ARK_IMAGE_MODEL）")
    if settings.is_test and _transport is _default_transport:
        raise _fail("disabled", f"测试环境默认不调用收费的{LABEL}")
    model = settings.volc_image_model
    size = (size or settings.saig_image_size).lower().replace("*", "x")
    body: Dict[str, Any] = {"model": model, "prompt": prompt[:1500], "size": size, "response_format": "b64_json", "watermark": False}
    url = settings.volc_base_url.rstrip("/") + "/images/generations"
    t0 = time.time()
    err: Optional[saig.SaigError] = None
    r: Optional[httpx.Response] = None
    try:
        r = _transport("POST", url, body, settings.saig_image_timeout_s)
    except httpx.TimeoutException:
        err = _fail("timeout", f"{LABEL}响应超时（{int(settings.saig_image_timeout_s)} 秒）")
    except httpx.HTTPError as e:
        err = _fail("network", f"{LABEL}连接失败（{type(e).__name__}）")
    data: Any = None
    upstream = ""
    if r is not None:
        upstream = (r.headers.get("x-request-id") or r.headers.get("x-tt-logid") or "")[:160]
        try:
            data = r.json()
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("id") and not upstream:
            upstream = str(data["id"])[:160]
        if r.status_code >= 400:
            kind = saig._classify(r.status_code)
            e = (data or {}).get("error") if isinstance(data, dict) else None
            detail = scrub((e.get("message") if isinstance(e, dict) else e) or "")[:160]
            word = {"auth": "拒绝凭据", "forbidden": "无权使用该模型或额度不足", "rate_limited": "限流", "upstream": "上游故障"}.get(kind, "拒绝请求")
            code = str(e.get("code") or "") if isinstance(e, dict) else ""
            if code == "AccountOverdueError":  # Ark's own code: the account balance is negative
                word, detail = "账户欠费", "请到火山方舟控制台充值后再试（本服务不会代为充值）"
            elif code in ("ModelNotOpen", "InvalidEndpointOrModel.NotFound") or (r.status_code == 404 and "not activated" in detail):
                word, detail = "模型未开通", f"{settings.volc_image_model} 需在火山方舟控制台开通，或在 VOLC_ARK_IMAGE_MODEL 换成已开通的模型"
            err = _fail(kind, f"{LABEL}{word}（HTTP {r.status_code}）" + (f"：{detail}" if detail else ""), http_status=r.status_code, upstream_id=upstream,
                        retry_after=float(r.headers["retry-after"]) if (r.headers.get("retry-after") or "").replace(".", "", 1).isdigit() else None)
    raw: Optional[bytes] = None
    if err is None:
        items = (data or {}).get("data") if isinstance(data, dict) else None
        it = items[0] if items else None
        try:
            if it and it.get("b64_json"):
                raw = base64.b64decode(it["b64_json"])
            elif it and it.get("url"):
                with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as cli:
                    rr = cli.get(it["url"])
                if rr.status_code >= 400:
                    err = _fail("upstream", f"下载{LABEL}生成图失败（HTTP {rr.status_code}）", http_status=rr.status_code, upstream_id=upstream)
                raw = rr.content
            else:
                err = _fail("bad_response", f"{LABEL}返回内容里没有图像", upstream_id=upstream)
        except (ValueError, httpx.HTTPError) as e:
            err = _fail("bad_response", f"{LABEL}图像无法读取（{type(e).__name__}）", upstream_id=upstream)
    latency = int((time.time() - t0) * 1000)
    saig._audit(ctx, "image", model, ok=err is None, attempts=1, latency_ms=latency, upstream_id=upstream,
                http_status=r.status_code if r is not None else None, error_kind=err.kind if err else "", prompt_chars=len(prompt),
                usage=(data or {}).get("usage") if isinstance(data, dict) else None)
    if err is not None:
        err.request_id = ctx.request_id
        log.warning("volc fail purpose=%s model=%s rid=%s upstream=%s err=%s status=%s", ctx.purpose, model, ctx.request_id, upstream, err.kind, err.http_status)
        raise err
    log.info("volc ok purpose=%s model=%s rid=%s upstream=%s ms=%d", ctx.purpose, model, ctx.request_id, upstream, latency)
    model = str((data or {}).get("model") or model)[:80]  # the model Ark says drew it, not just the one we asked for
    return saig.ImageResult(raw=raw or b"", model=model, request_id=ctx.request_id, upstream_id=upstream, attempts=1, latency_ms=latency, size_requested=size)
