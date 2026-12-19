"""SAIG model gateway client: the single server-side entry for every model call (chat, structured JSON, vision, image).

Gateway facts verified on 2026-12-19 with real calls (see docs/saig.md):
  * OpenAI-compatible: GET /models, POST /chat/completions, POST /images/generations
  * chat: system prompt + multi-turn OK; response_format {"type":"json_object"} accepted (output still validated here);
    image_url content parts (vision) accepted by qwen4-max; stream=true returns SSE (not used by this app)
  * images: size must be "auto" or "WIDTHxHEIGHT"; qwen-image-2.0 returned 2048x2048 via a short-lived URL
  * x-request-id carries "<gateway id>, <upstream id>"

Rules enforced here: concurrency cap, per-process rate limit, bounded retries with exponential backoff
(401/403/400 never retried), timeouts, readable error classes, requestId + upstream id on every call,
an ai_calls audit row per request, and no secret ever logged or returned. Test env never reaches the network
unless STREETPRINT_REAL_SAIG=1 (used only by `scripts/sp test-real`).
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import random
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import httpx

from ..config import settings

log = logging.getLogger("streetprint.saig")

# --------------------------------------------------------------------------- errors


class SaigError(Exception):
    """kind: not_configured | auth | forbidden | rate_limited | upstream | timeout | network | bad_request | bad_response | schema | disabled"""

    HTTP = {"not_configured": 409, "auth": 502, "forbidden": 502, "rate_limited": 503, "upstream": 502, "timeout": 504,
            "network": 502, "bad_request": 502, "bad_response": 502, "schema": 502, "disabled": 403}
    CODE = {"not_configured": "PROVIDER_NOT_CONFIGURED", "auth": "UPSTREAM_AUTH", "forbidden": "UPSTREAM_FORBIDDEN",
            "rate_limited": "UPSTREAM_RATE_LIMITED", "upstream": "UPSTREAM_FAILED", "timeout": "UPSTREAM_TIMEOUT",
            "network": "UPSTREAM_UNAVAILABLE", "bad_request": "UPSTREAM_REJECTED", "bad_response": "UPSTREAM_BAD_RESPONSE",
            "schema": "UPSTREAM_SCHEMA_INVALID", "disabled": "PROVIDER_DISABLED"}
    RETRYABLE = {"rate_limited", "upstream", "timeout", "network"}

    def __init__(self, kind: str, message: str, *, http_status: Optional[int] = None, upstream_id: str = "",
                 request_id: str = "", attempts: int = 1, retry_after: Optional[float] = None, details: Any = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.http_status = http_status
        self.upstream_id = upstream_id
        self.request_id = request_id
        self.attempts = attempts
        self.retry_after = retry_after
        self.details = details

    @property
    def code(self) -> str:
        return self.CODE.get(self.kind, "UPSTREAM_FAILED")

    @property
    def status(self) -> int:
        return self.HTTP.get(self.kind, 502)

    @property
    def retryable(self) -> bool:
        return self.kind in self.RETRYABLE

    def as_details(self) -> Dict[str, Any]:
        out = {"kind": self.kind, "upstreamStatus": self.http_status, "upstreamRequestId": self.upstream_id,
               "saigRequestId": self.request_id, "attempts": self.attempts}
        if isinstance(self.details, dict) and self.details.get("errors"):
            out["validationErrors"] = [scrub(e)[:160] for e in self.details["errors"]][:4]
        return out


def _readable(kind: str, status: Optional[int], extra: str = "") -> str:
    s = f"（HTTP {status}）" if status else ""
    return {
        "auth": f"SAIG 拒绝凭据{s}：请检查服务端 SAIG_API_KEY 是否有效；不会自动重试",
        "forbidden": f"SAIG 无权使用该模型{s}：请确认账号对模型的授权；不会自动重试",
        "rate_limited": f"SAIG 限流{s}：请求过于频繁，已按退避重试仍未成功，请稍后再试",
        "upstream": f"SAIG 上游故障{s}：已按退避重试仍失败，可稍后重试或改用本地程序生成",
        "timeout": f"SAIG 响应超时{extra}：已按退避重试仍超时，可稍后重试",
        "network": f"无法连接 SAIG 网关{extra}：请检查网络或 SAIG_BASE_URL",
        "bad_request": f"SAIG 拒绝请求参数{s}{extra}",
        "bad_response": f"SAIG 返回内容无法解析{extra}",
    }.get(kind, f"SAIG 调用失败{s}")


# --------------------------------------------------------------------------- redaction

_GENERIC = re.compile(r"(Bearer\s+)\S+|(sk-[A-Za-z0-9]{3})[A-Za-z0-9_\-]{8,}|([?&](?:Signature|signature|OSSAccessKeyId|Expires|x-oss-[a-z-]+|token)=)[^&\s\"]+", re.I)


def scrub(text: Any) -> str:
    """Remove the configured key literal and anything key/signature-shaped. Used for every log line and error detail."""
    s = str(text)
    for key in (settings.saig_api_key, settings.volc_api_key):  # the Ark fallback key is scrubbed the same way
        if key and len(key) >= 8:
            s = s.replace(key, "***")
    return _GENERIC.sub(lambda m: (m.group(1) or m.group(2) or m.group(3)) + "***", s)


def _short_url(url: str) -> str:
    """Log the host+path of a signed URL without its query string."""
    return url.split("?", 1)[0][:120]


# --------------------------------------------------------------------------- gate: concurrency + rate


class _Gate:
    def __init__(self):
        self._lock = threading.Lock()
        self._sem: Optional[threading.BoundedSemaphore] = None
        self._sem_n = 0
        self._hits: List[float] = []

    def sem(self) -> threading.BoundedSemaphore:
        with self._lock:
            if self._sem is None or self._sem_n != settings.saig_max_concurrency:
                self._sem = threading.BoundedSemaphore(settings.saig_max_concurrency)
                self._sem_n = settings.saig_max_concurrency
            return self._sem

    def take(self) -> None:
        t = time.time()
        with self._lock:
            self._hits = [x for x in self._hits if t - x < 60]
            if len(self._hits) >= settings.saig_rate_per_min:
                retry = 60 - (t - self._hits[0])
                raise SaigError("rate_limited", f"本服务对 SAIG 的调用已达每分钟上限 {settings.saig_rate_per_min} 次，请 {int(retry) + 1} 秒后再试",
                                retry_after=retry, details={"localLimit": True})
            self._hits.append(t)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


gate = _Gate()

# --------------------------------------------------------------------------- status (shared between API and worker via a small file)


def _status_path():
    return settings.data_dir / "saig_status.json"


def _is_local(url: str) -> bool:
    host = (url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]).lower()
    return host in ("127.0.0.1", "localhost", "::1", "[::1]")


def configured_state() -> str:
    if not settings.saig_configured:
        return "unconfigured"
    if settings.is_test and os.environ.get("STREETPRINT_REAL_SAIG") != "1" and not _is_local(settings.saig_base_url):
        return "disabled_in_test"  # test env: only a local fake gateway (127.0.0.1) or `sp test-real` may be called
    return "configured"


def read_status() -> Dict[str, Any]:
    st = configured_state()
    out: Dict[str, Any] = {"state": st, "lastOkAt": None, "lastError": None, "lastCheckedAt": None}
    if st != "configured":
        return out
    try:
        data = json.loads(_status_path().read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    out.update({k: data.get(k) for k in ("lastOkAt", "lastError", "lastCheckedAt", "lastKind", "lastModel")})
    ok_at, err = data.get("lastOkAt"), data.get("lastError") or None
    if err and (not ok_at or err.get("at", "") > ok_at):
        out["state"] = "upstream_error"
    elif ok_at:
        out["state"] = "available"
    return out


def _is_outage(err: SaigError) -> bool:
    """Whether a failure says something about the gateway's health (bad parameters / our own local limit do not)."""
    if err.kind in ("bad_request", "schema", "disabled", "not_configured"):
        return False
    if err.kind == "rate_limited" and isinstance(err.details, dict) and err.details.get("localLimit"):
        return False
    return True


def _write_status(ok: bool, kind: str, model: str, err: Optional[SaigError] = None) -> None:
    try:
        p = _status_path()
        try:
            data = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            data = {}
        t = datetime.now(timezone.utc).isoformat()
        data["lastCheckedAt"] = t
        data["lastKind"] = kind
        data["lastModel"] = model
        if ok:
            data["lastOkAt"] = t
        elif err is not None and _is_outage(err):
            data["lastError"] ={"at": t, "kind": err.kind, "code": err.code, "httpStatus": err.http_status, "message": err.message[:160]}
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        tmp.replace(p)
    except OSError:  # status is advisory; never break a call because of it
        pass


# --------------------------------------------------------------------------- audit


@dataclass
class CallCtx:
    purpose: str
    owner_id: Optional[str] = None
    project_id: Optional[str] = None
    job_id: Optional[str] = None
    request_id: str = field(default_factory=lambda: "saig-" + uuid.uuid4().hex[:16])


def _audit(ctx: CallCtx, kind: str, model: str, *, ok: bool, attempts: int, latency_ms: int, upstream_id: str = "",
           http_status: Optional[int] = None, error_kind: str = "", prompt_chars: int = 0, usage: Any = None) -> None:
    try:
        from ..db import SessionLocal
        from ..models import AiCall, new_id

        with SessionLocal() as db:
            db.add(AiCall(id=new_id("aic"), env=settings.env, kind=kind, purpose=ctx.purpose[:40], model=model[:80], request_id=ctx.request_id,
                          upstream_request_id=upstream_id[:160], owner_id=ctx.owner_id, project_id=ctx.project_id, job_id=ctx.job_id,
                          status="ok" if ok else "error", http_status=http_status, error_kind=error_kind, attempts=attempts,
                          latency_ms=latency_ms, prompt_chars=prompt_chars, usage=usage))
            db.commit()
    except Exception as e:  # pragma: no cover - audit must not break the call
        log.warning("saig audit write failed: %s", type(e).__name__)


# --------------------------------------------------------------------------- transport

Transport = Callable[[str, str, Dict[str, Any], float], httpx.Response]


def _default_transport(method: str, url: str, body: Dict[str, Any], timeout: float) -> httpx.Response:
    headers = {"Authorization": f"Bearer {settings.saig_api_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10.0, timeout))) as cli:
        if method == "GET":
            return cli.get(url, headers=headers)
        return cli.post(url, json=body, headers=headers)


_transport: Transport = _default_transport


def set_transport(t: Optional[Transport]) -> None:
    """Tests only: inject a fake transport (never used in dev/prod)."""
    global _transport
    _transport = t or _default_transport


def _ensure_enabled() -> None:
    st = configured_state()
    if st == "unconfigured":
        raise SaigError("not_configured", "SAIG 未配置（服务端缺 SAIG_BASE_URL / SAIG_API_KEY）；可改用本地程序生成")
    if st == "disabled_in_test" and _transport is _default_transport:  # an injected test transport never touches the network
        raise SaigError("disabled", "测试环境默认不调用收费 SAIG（真实联调请用 scripts/sp test-real）")


def _upstream_ids(r: httpx.Response, data: Any = None) -> str:
    rid = r.headers.get("x-request-id") or r.headers.get("request-id") or ""
    if isinstance(data, dict) and data.get("id") and str(data.get("id")) not in rid:
        rid = (rid + ", " if rid else "") + str(data["id"])
    return rid[:160]


def _classify(status: int) -> str:
    if status == 401:
        return "auth"
    if status == 403:
        return "forbidden"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "upstream"
    return "bad_request"


def _request(ctx: CallCtx, kind: str, model: str, method: str, path: str, body: Dict[str, Any], *, timeout: float,
             max_retries: Optional[int] = None, prompt_chars: int = 0) -> Dict[str, Any]:
    """One logical call with bounded retries. Returns {"data", "upstreamId", "attempts", "latencyMs"} or raises SaigError."""
    _ensure_enabled()
    retries = settings.saig_max_retries if max_retries is None else max_retries
    url = f"{settings.saig_base_url}{path}"
    t0 = time.time()
    attempt = 0
    last: Optional[SaigError] = None
    gate.take()
    with gate.sem():
        while attempt <= retries:
            attempt += 1
            upstream_id = ""
            try:
                r = _transport(method, url, body, timeout)
            except httpx.TimeoutException:
                last = SaigError("timeout", _readable("timeout", None, f"（>{timeout:g}s）"), attempts=attempt)
            except httpx.HTTPError as e:
                last = SaigError("network", _readable("network", None, f"（{type(e).__name__}）"), attempts=attempt)
            else:
                data: Any = None
                try:
                    data = r.json()
                except ValueError:
                    data = None
                upstream_id = _upstream_ids(r, data)
                if r.status_code < 400 and isinstance(data, dict):
                    latency = int((time.time() - t0) * 1000)
                    log.info("saig ok kind=%s purpose=%s model=%s rid=%s upstream=%s attempts=%d ms=%d", kind, ctx.purpose, model, ctx.request_id, upstream_id, attempt, latency)
                    _audit(ctx, kind, model, ok=True, attempts=attempt, latency_ms=latency, upstream_id=upstream_id, http_status=r.status_code,
                           prompt_chars=prompt_chars, usage=data.get("usage") if isinstance(data.get("usage"), dict) else None)
                    _write_status(True, kind, model)
                    return {"data": data, "upstreamId": upstream_id, "attempts": attempt, "latencyMs": latency}
                if r.status_code < 400:
                    last = SaigError("bad_response", _readable("bad_response", r.status_code, "：不是 JSON 对象"), http_status=r.status_code, upstream_id=upstream_id, attempts=attempt)
                else:
                    k = _classify(r.status_code)
                    msg = ""
                    if isinstance(data, dict):
                        e = data.get("error")
                        msg = (e.get("message") if isinstance(e, dict) else str(e or "")) or ""
                    extra = f"：{scrub(msg)[:120]}" if (k == "bad_request" and msg) else ""
                    ra = r.headers.get("retry-after")
                    last = SaigError(k, _readable(k, r.status_code, extra), http_status=r.status_code, upstream_id=upstream_id, attempts=attempt,
                                     retry_after=float(ra) if ra and ra.replace(".", "", 1).isdigit() else None)
            last.request_id = ctx.request_id
            log.warning("saig fail kind=%s purpose=%s model=%s rid=%s upstream=%s attempt=%d err=%s status=%s", kind, ctx.purpose, model, ctx.request_id,
                        last.upstream_id, attempt, last.kind, last.http_status)
            if not last.retryable or attempt > retries:
                break
            delay = min(8.0, 0.8 * (2 ** (attempt - 1))) + random.uniform(0, 0.3)
            if last.retry_after:
                delay = min(15.0, max(delay, last.retry_after))
            time.sleep(delay)
    assert last is not None
    last.attempts = attempt
    if last.retryable and attempt > 1:
        last.message += f"（共尝试 {attempt} 次）"
    latency = int((time.time() - t0) * 1000)
    _audit(ctx, kind, model, ok=False, attempts=attempt, latency_ms=latency, upstream_id=last.upstream_id, http_status=last.http_status,
           error_kind=last.kind, prompt_chars=prompt_chars)
    _write_status(False, kind, model, last)
    raise last


# --------------------------------------------------------------------------- public API


@dataclass
class ChatResult:
    text: str
    model: str
    request_id: str
    upstream_id: str
    attempts: int
    latency_ms: int
    usage: Optional[Dict[str, Any]] = None
    data: Any = None

    def public(self) -> Dict[str, Any]:
        return {"text": self.text, "model": self.model, "requestId": self.request_id, "upstreamRequestId": self.upstream_id,
                "attempts": self.attempts, "latencyMs": self.latency_ms, "usage": self.usage}


MAX_MESSAGES = 20
MAX_CHARS = 8000


def _norm_messages(messages: List[Dict[str, Any]], system: Optional[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system[:2000]})
    for m in messages[-MAX_MESSAGES:]:
        role = m.get("role")
        if role not in ("user", "assistant", "system"):
            continue
        out.append({"role": role, "content": m.get("content") if isinstance(m.get("content"), list) else str(m.get("content", ""))[:MAX_CHARS]})
    return out


def chat(messages: List[Dict[str, Any]], *, ctx: CallCtx, system: Optional[str] = None, model: Optional[str] = None,
         max_tokens: int = 512, temperature: float = 0.3, json_mode: bool = False, timeout: Optional[float] = None,
         max_retries: Optional[int] = None) -> ChatResult:
    model = model or settings.saig_model
    msgs = _norm_messages(messages, system)
    body: Dict[str, Any] = {"model": model, "messages": msgs, "max_tokens": max(1, min(4096, max_tokens)), "temperature": temperature}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    chars = sum(len(m["content"]) if isinstance(m["content"], str) else 0 for m in msgs)
    out = _request(ctx, "chat", model, "POST", "/chat/completions", body, timeout=timeout or settings.saig_timeout_s, max_retries=max_retries, prompt_chars=chars)
    data = out["data"]
    try:
        msg = data["choices"][0]["message"]
        text = msg.get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    except (KeyError, IndexError, TypeError):
        raise SaigError("bad_response", _readable("bad_response", None, "：缺 choices[0].message"), upstream_id=out["upstreamId"], request_id=ctx.request_id)
    return ChatResult(text=str(text), model=str(data.get("model") or model), request_id=ctx.request_id, upstream_id=out["upstreamId"],
                      attempts=out["attempts"], latency_ms=out["latencyMs"], usage=data.get("usage"), data=data)


def _extract_json(text: str) -> Any:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"```\s*$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def chat_json(messages: List[Dict[str, Any]], schema: Dict[str, Any], *, ctx: CallCtx, system: Optional[str] = None, model: Optional[str] = None,
              max_tokens: int = 900, max_repairs: int = 1) -> Dict[str, Any]:
    """Structured output: json_object mode + local JSON-Schema validation + at most `max_repairs` repair turns.
    Never returns unvalidated data; on final failure raises SaigError('schema')."""
    import jsonschema

    convo = list(messages)
    calls: List[ChatResult] = []
    errors: List[str] = []
    for i in range(max_repairs + 1):
        res = chat(convo, ctx=CallCtx(ctx.purpose, ctx.owner_id, ctx.project_id, ctx.job_id, request_id=ctx.request_id + (f"-r{i}" if i else "")),
                   system=system, model=model, max_tokens=max_tokens, temperature=0.2, json_mode=True)
        calls.append(res)
        try:
            obj = _extract_json(res.text)
            jsonschema.validate(obj, schema)
            return {"data": obj, "calls": [c.public() for c in calls], "repairs": i}
        except (ValueError, jsonschema.ValidationError) as e:
            err = e.message if isinstance(e, jsonschema.ValidationError) else f"不是合法 JSON：{str(e)[:80]}"
            errors.append(err[:160])
            convo = convo + [{"role": "assistant", "content": res.text[:3000]},
                             {"role": "user", "content": f"上次输出不符合要求：{err[:160]}。请只输出一个符合 schema 的 JSON 对象，不要解释。"}]
    raise SaigError("schema", f"SAIG 结构化输出 {max_repairs + 1} 次仍未通过校验，已停止（不使用未校验内容）",
                    request_id=ctx.request_id, attempts=len(calls), details={"errors": errors})


def vision_json(prompt: str, image_jpeg: bytes, schema: Dict[str, Any], *, ctx: CallCtx, model: Optional[str] = None) -> Dict[str, Any]:
    b64 = base64.b64encode(image_jpeg).decode()
    msgs = [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]
    return chat_json(msgs, schema, ctx=ctx, model=model or settings.saig_vision_model, max_tokens=300, max_repairs=1)


@dataclass
class ImageResult:
    raw: bytes
    model: str
    request_id: str
    upstream_id: str
    attempts: int
    latency_ms: int
    size_requested: str


def image(prompt: str, *, ctx: CallCtx, seed: Optional[int] = None, size: Optional[str] = None, model: Optional[str] = None) -> ImageResult:
    """Text-to-image. Retries here are 0: the job queue owns retries (with backoff, max_attempts) so a paid image is
    never silently re-requested inside one attempt."""
    if not settings.saig_image_configured:
        raise SaigError("not_configured", "SAIG 图像模型未配置（SAIG_IMAGE_MODEL）")
    model = model or settings.saig_image_model
    size = (size or settings.saig_image_size).lower().replace("*", "x")
    body: Dict[str, Any] = {"model": model, "prompt": prompt[:1500], "n": 1, "size": size}
    if seed is not None:
        body["seed"] = int(seed) % 2147483647
    out = _request(ctx, "image", model, "POST", "/images/generations", body, timeout=settings.saig_image_timeout_s, max_retries=0, prompt_chars=len(prompt))
    data = out["data"]
    items = data.get("data") or []
    if not items:
        raise SaigError("bad_response", _readable("bad_response", None, "：没有图像"), upstream_id=out["upstreamId"], request_id=ctx.request_id)
    it = items[0]
    if it.get("b64_json"):
        raw = base64.b64decode(it["b64_json"])
    elif it.get("url"):
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as cli:
                rr = cli.get(it["url"])
            if rr.status_code >= 400:
                raise SaigError("upstream", f"下载生成图失败（HTTP {rr.status_code}，{_short_url(it['url'])}）", http_status=rr.status_code,
                                upstream_id=out["upstreamId"], request_id=ctx.request_id)
            raw = rr.content
        except httpx.HTTPError as e:
            raise SaigError("network", f"下载生成图失败（{type(e).__name__}）", upstream_id=out["upstreamId"], request_id=ctx.request_id)
    else:
        raise SaigError("bad_response", _readable("bad_response", None, "：没有 b64_json 或 url"), upstream_id=out["upstreamId"], request_id=ctx.request_id)
    model = str(data.get("model") or model)[:80]  # the model the gateway says drew it, not only the one we asked for
    return ImageResult(raw=raw, model=model, request_id=ctx.request_id, upstream_id=out["upstreamId"], attempts=out["attempts"],
                       latency_ms=out["latencyMs"], size_requested=size)


def list_models(ctx: CallCtx) -> List[str]:
    out = _request(ctx, "models", "-", "GET", "/models", {}, timeout=min(20.0, settings.saig_timeout_s), max_retries=0)
    return sorted(str(m.get("id")) for m in (out["data"].get("data") or []) if isinstance(m, dict))


def status_public() -> Dict[str, Any]:
    st = read_status()
    label = {"unconfigured": "未配置", "configured": "已配置（尚未实测）", "available": "真实可用", "upstream_error": "上游故障",
             "disabled_in_test": "测试环境默认不调用"}[st["state"]]
    return {
        **st,
        "label": label,
        "textModel": settings.saig_model if settings.saig_configured else "",
        "visionModel": settings.saig_vision_model if settings.saig_configured else "",
        "imageModel": settings.saig_image_model if settings.saig_configured else "",
        "imageSize": settings.saig_image_size,
        "timeoutS": settings.saig_timeout_s,
        "imageTimeoutS": settings.saig_image_timeout_s,
        "maxConcurrency": settings.saig_max_concurrency,
        "maxRetries": settings.saig_max_retries,
        "ratePerMin": settings.saig_rate_per_min,
        "env": ["SAIG_BASE_URL", "SAIG_API_KEY", "SAIG_MODEL", "SAIG_IMAGE_MODEL", "SAIG_VISION_MODEL"],
    }
