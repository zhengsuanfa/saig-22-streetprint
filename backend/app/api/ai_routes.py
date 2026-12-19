"""/api/v1/ai/*: the only way the browser reaches the SAIG model gateway (front end never holds a key or calls SAIG)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import AiCall
from ..services import saig
from .deps import ApiError, Principal, limiter, own_project, require_principal, require_writer

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])

PING_PROMPT = "只回复 SAIG OK"
PING_EXPECT = "SAIG OK"


def _raise(e: saig.SaigError) -> None:
    headers = {"Retry-After": str(int((e.retry_after or 30) + 1))} if e.kind == "rate_limited" else None
    raise ApiError(e.status, e.code, e.message, e.as_details(), headers)


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "") or ""


def _calls_summary(db: Session) -> Dict[str, Any]:
    q = db.query(AiCall.kind, AiCall.status, func.count()).filter(AiCall.env == settings.env).group_by(AiCall.kind, AiCall.status).all()
    by: Dict[str, Dict[str, int]] = {}
    for kind, status, n in q:
        by.setdefault(kind, {"ok": 0, "error": 0})[status] = n
    total = sum(v["ok"] + v["error"] for v in by.values())
    return {"env": settings.env, "total": total, "byKind": by}


@router.get("/status", summary="SAIG 状态：未配置 / 已配置未实测 / 真实可用 / 上游故障（默认不调用上游）")
def ai_status(request: Request, probe: bool = Query(False, description="true：调用一次免费的 GET /models 校验凭据与连通（限流）"),
              db: Session = Depends(get_db)):
    probe_out = None
    if probe:
        limiter.check("ai-probe", 6, 60)
        ctx = saig.CallCtx(purpose="probe:models", request_id="probe-" + (_rid(request) or "x"))
        try:
            models = saig.list_models(ctx)
            probe_out = {"ok": True, "modelCount": len(models), "textModelListed": settings.saig_model in models,
                         "imageModelListed": settings.saig_image_model in models, "visionModelListed": settings.saig_vision_model in models}
        except saig.SaigError as e:
            probe_out = {"ok": False, "code": e.code, "message": e.message, **e.as_details()}
    return {**saig.status_public(), "probe": probe_out, "calls": _calls_summary(db), "frontendHoldsKey": False}


class PingOut(BaseModel):
    ok: bool
    expected: str
    reply: str
    model: str
    requestId: str
    saigRequestId: str
    upstreamRequestId: str
    latencyMs: int
    attempts: int
    at: datetime
    prompt: str


@router.post("/ping", response_model=PingOut, summary="连通自检：经本后端向 SAIG 发送「只回复 SAIG OK」，核对真实回复")
def ai_ping(request: Request, p: Principal = Depends(require_writer)):
    limiter.check(f"ai-ping:{p.id}", 3, 60)
    limiter.check("ai-ping:all", 30, 3600)
    ctx = saig.CallCtx(purpose="ping", owner_id=p.owner.id if p.owner else None, request_id="ping-" + (_rid(request) or "x"))
    try:
        res = saig.chat([{"role": "user", "content": PING_PROMPT}], ctx=ctx, max_tokens=16, temperature=0)
    except saig.SaigError as e:
        _raise(e)
    reply = res.text.strip()
    return {"ok": reply == PING_EXPECT, "expected": PING_EXPECT, "reply": reply[:200], "model": res.model, "requestId": _rid(request),
            "saigRequestId": res.request_id, "upstreamRequestId": res.upstream_id, "latencyMs": res.latency_ms, "attempts": res.attempts,
            "at": datetime.now(timezone.utc), "prompt": PING_PROMPT}


class ChatMsg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    system: Optional[str] = Field(default=None, max_length=2000, description="自定义 system prompt")
    messages: List[ChatMsg] = Field(min_length=1, max_length=20, description="多轮对话，最后一条须为 user")
    maxTokens: int = Field(default=512, ge=1, le=2048)
    temperature: float = Field(default=0.3, ge=0, le=1.5)


@router.post("/chat", summary="通用多轮对话（自定义 system prompt），仅设计师/管理员")
def ai_chat(request: Request, body: ChatIn, p: Principal = Depends(require_principal)):
    if p.role not in ("designer", "admin"):
        raise ApiError(403, "FORBIDDEN", "评委演示会话不开放通用对话（收费调用）；可用「连通自检」")
    if body.messages[-1].role != "user":
        raise ApiError(422, "VALIDATION_ERROR", "最后一条消息必须是 user")
    limiter.check(f"ai-chat:{p.id}", 10, 60)
    ctx = saig.CallCtx(purpose="chat", owner_id=p.owner.id if p.owner else None, request_id="chat-" + (_rid(request) or "x"))
    try:
        res = saig.chat([m.model_dump() for m in body.messages], ctx=ctx, system=body.system, max_tokens=body.maxTokens, temperature=body.temperature)
    except saig.SaigError as e:
        _raise(e)
    return {**res.public(), "requestId": _rid(request), "saigRequestId": res.request_id, "turns": len(body.messages)}


BRIEF_SCHEMA = {
    "type": "object",
    "required": ["motifs", "styleNotes", "cautions"],
    "properties": {
        "motifs": {"type": "array", "minItems": 3, "maxItems": 6, "items": {"type": "string", "minLength": 1, "maxLength": 20}},
        "styleNotes": {
            "type": "object", "required": ["A", "B", "C"],
            "properties": {k: {"type": "string", "minLength": 4, "maxLength": 80} for k in ("A", "B", "C")},
        },
        "cautions": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 80}},
    },
}
BRIEF_SYSTEM = (
    "你是老街文创图案策划助手，按用户给出的主题与地点理解对象。只输出一个 JSON 对象，不要任何解释或 Markdown。格式严格如下：\n"
    '{"motifs":["元素一","元素二","元素三"],"styleNotes":{"A":"朱砂木刻：……","B":"蓝晒立面：……","C":"窗格图案：……"},'
    '"cautions":["……需核对"]}\n'
    "约束：motifs 3-6 个属于本主题自身、可画的视觉元素名词短语，每个不超过 10 个汉字，不要沿用其他街区或建筑的元素；styleNotes 的 A/B/C 各一句构图建议，每句不超过 40 个汉字；"
    "cautions 最多 3 条、每条不超过 30 个汉字，写涉及真实历史建筑时需人工核对的要点。不要编造年代与史实，不确定就写“需核对”。"
)


class BriefDraftIn(BaseModel):
    """The creation form before the project is saved: the theme is required, the rest optional."""
    theme: str = Field(min_length=1, max_length=60)
    location: Optional[str] = Field(default=None, max_length=60)
    motifs: Optional[List[str]] = Field(default=None, max_length=8)
    requirements: Optional[str] = Field(default=None, max_length=100)


class BriefIn(BaseModel):
    """Optional draft of the creation form; a field left out falls back to the saved project."""
    theme: Optional[str] = Field(default=None, min_length=1, max_length=60)
    location: Optional[str] = Field(default=None, max_length=60)
    motifs: Optional[List[str]] = Field(default=None, max_length=8)
    requirements: Optional[str] = Field(default=None, max_length=100)


def _brief_guard(p: Principal) -> None:
    if p.role == "judge" and not settings.allow_judge_ai:
        raise ApiError(403, "FORBIDDEN", "评委演示会话不调用收费 AI（STREETPRINT_ALLOW_JUDGE_AI=0）")
    if p.role not in ("designer", "admin", "judge"):
        raise ApiError(403, "FORBIDDEN", "当前角色不能调用收费 AI")
    limiter.check(f"ai-brief:{p.id}", 6, 60)


def _run_brief(request: Request, theme: str, location: str, motifs: List[str], requirements: str, owner_id: Optional[str],
               project_id: Optional[str]) -> Dict:
    motifs = [m.strip()[:20] for m in motifs if m and m.strip()]
    user = f"主题：{theme}；地点：{location or '未填写'}；已选元素：{'、'.join(motifs) or '无'}；要求：{(requirements or '')[:120]}"
    ctx = saig.CallCtx(purpose="brief", owner_id=owner_id, project_id=project_id, request_id="brief-" + (_rid(request) or "x"))
    try:
        out = saig.chat_json([{"role": "user", "content": user}], BRIEF_SCHEMA, ctx=ctx, system=BRIEF_SYSTEM, max_tokens=700, max_repairs=1)
    except saig.SaigError as e:
        _raise(e)
    model = (out["calls"][-1].get("model") if out.get("calls") else None) or settings.saig_model  # what the gateway says answered
    return {"suggestion": out["data"], "repairs": out["repairs"], "calls": out["calls"], "model": model, "requestId": _rid(request),
            "aiGenerated": True, "note": "AI 建议，仅供参考；采用前请人工确认，不作为史料"}


@router.post("/brief", summary="新建主题时（尚未保存项目）用文本模型把主题拆成元素与三套构图建议；与项目版相同的校验与限流")
def ai_brief_draft(request: Request, body: BriefDraftIn, p: Principal = Depends(require_principal)):
    _brief_guard(p)
    return _run_brief(request, body.theme.strip(), body.location or "", body.motifs or [], body.requirements or "", p.id, None)


@router.post("/projects/{project_id}/brief", summary="结构化输出：用文本模型把主题拆成元素与三套构图建议（JSON Schema 校验，修复上限 1 次）")
def ai_brief(project_id: str, request: Request, body: Optional[BriefIn] = Body(default=None), p: Principal = Depends(require_principal),
             db: Session = Depends(get_db)):
    _brief_guard(p)
    proj = own_project(db, p, project_id)
    d = body or BriefIn()
    theme = (d.theme if d.theme is not None else proj.theme).strip()
    location = d.location if d.location is not None else proj.location
    motifs = d.motifs if d.motifs is not None else list(proj.motifs or [])
    requirements = d.requirements if d.requirements is not None else proj.requirements
    return _run_brief(request, theme, location or "", motifs, requirements or "", proj.owner_id, proj.id)
