"""Auth, errors, rate limiting, signed file URLs."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from typing import Any, Dict, Optional

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Owner, Project, now

ROLE_LABEL = {"designer": "设计师", "judge": "评委演示", "admin": "管理员"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None, headers: Optional[Dict[str, str]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return "sp_" + secrets.token_urlsafe(24)


def _secret() -> bytes:
    p = settings.data_dir / "secret.key"
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_text().strip().encode()


_SECRET: Optional[bytes] = None


def secret() -> bytes:
    global _SECRET
    if _SECRET is None:
        _SECRET = _secret()
    return _SECRET


SIGN_WINDOW_S = 600


def sign_file(file_id: str, ttl: int = 3600) -> str:
    """Expiry is rounded up to a 10-minute boundary: the same file gets the same URL across reloads within the window
    (no <img> src swap, browser cache works) and every URL stays valid for at least `ttl` seconds."""
    exp = -(-(int(time.time()) + ttl) // SIGN_WINDOW_S) * SIGN_WINDOW_S
    sig = hmac.new(secret(), f"{file_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"/api/v1/files/{file_id}?exp={exp}&sig={sig}"


def verify_sig(file_id: str, exp: Optional[int], sig: Optional[str]) -> bool:
    if not exp or not sig or exp < time.time():
        return False
    good = hmac.new(secret(), f"{file_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(good, sig)


class Principal:
    def __init__(self, owner: Optional[Owner], role: str):
        self.owner = owner
        self.role = role

    @property
    def id(self) -> str:
        return self.owner.id if self.owner else "admin"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _extract_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def optional_principal(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> Optional[Principal]:
    tok = _extract_token(authorization)
    if not tok:
        return None
    if settings.admin_token and not settings.public_judge and hmac.compare_digest(tok, settings.admin_token):  # public mode: never admin
        return Principal(None, "admin")
    th = token_hash(tok)
    owner = db.query(Owner).filter(Owner.token_hash == th).first()
    if owner is None:
        from ..models import AccessToken
        from datetime import timezone as _tz

        at = db.get(AccessToken, th)
        if at is not None:
            exp = at.expires_at if at.expires_at.tzinfo else at.expires_at.replace(tzinfo=_tz.utc)
            if exp > now():
                owner = db.get(Owner, at.owner_id)
    if not owner:
        raise ApiError(401, "UNAUTHENTICATED", "令牌无效或已被重置，请重新开始会话")
    return Principal(owner, owner.role)


def lenient_principal(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> Optional[Principal]:
    """For public endpoints: a stale/invalid token is treated as anonymous instead of 401."""
    try:
        return optional_principal(authorization, db)
    except ApiError:
        return None


def require_principal(p: Optional[Principal] = Depends(optional_principal)) -> Principal:
    if p is None:
        raise ApiError(401, "UNAUTHENTICATED", "需要登录会话（Authorization: Bearer <token>）")
    if settings.public_judge and p.role != "judge":
        raise ApiError(403, "PUBLIC_JUDGE_ONLY", "公开评委模式只接受评委演示会话：请从评委页「加载演示」进入")
    return p


def require_writer(p: Principal = Depends(require_principal)) -> Principal:
    if p.role not in ("designer", "judge", "admin"):
        raise ApiError(403, "FORBIDDEN", "当前角色无写权限")
    return p


def require_admin(p: Principal = Depends(require_principal)) -> Principal:
    if not p.is_admin:
        raise ApiError(403, "FORBIDDEN", "需要管理员角色")
    return p


def require_judge(p: Principal = Depends(require_principal)) -> Principal:
    if p.role != "judge" and not p.is_admin:
        raise ApiError(403, "FORBIDDEN", "仅评委演示会话可用")
    return p


def own_project(db: Session, p: Principal, project_id: str) -> Project:
    proj = db.get(Project, project_id)
    if proj is None or (not p.is_admin and proj.owner_id != p.id):
        # same answer for "missing" and "not yours" so ids cannot be probed
        raise ApiError(404, "NOT_FOUND", "项目不存在或无权访问")
    return proj


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits: Dict[str, list] = {}

    def check(self, key: str, limit: int, window_s: float, cost: int = 1) -> None:
        t = time.time()
        with self._lock:
            arr = [x for x in self._hits.get(key, []) if t - x < window_s]
            if len(arr) + cost > limit:
                retry = int(window_s - (t - arr[0])) + 1 if arr else int(window_s)
                self._hits[key] = arr
                raise ApiError(429, "RATE_LIMITED", f"操作过于频繁，请 {retry} 秒后再试", {"limit": limit, "windowS": window_s}, {"Retry-After": str(retry)})
            arr.extend([t] * cost)
            self._hits[key] = arr

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    # Behind a tunnel or proxy every request comes from 127.0.0.1; name the header it sets (e.g. CF-Connecting-IP) to tell visitors apart.
    if settings.client_ip_header:
        v = (request.headers.get(settings.client_ip_header) or "").split(",")[0].strip()[:64]
        if v:
            return v
    return request.client.host if request.client else "unknown"


# ------------------------------------------------------------------ per-resource serialization
# Compare-then-write (optimistic version checks, duplicate/idempotency checks + insert) must be atomic.
# SQLite has a single writer and the API runs in one process, so a keyed in-process lock around the whole
# handler makes check+write atomic; DB constraints still back it up (IntegrityError → 409, see main.py).
import functools as _functools
import threading as _threading
from collections import defaultdict as _defaultdict
from contextlib import contextmanager as _contextmanager

_locks = _defaultdict(_threading.Lock)
_locks_guard = _threading.Lock()


@_contextmanager
def resource_lock(key: str):
    with _locks_guard:
        lk = _locks[key]
    with lk:
        yield


def serialized(param: str, prefix: str):
    """Decorator for sync FastAPI handlers: one request at a time per (prefix, path param)."""

    def deco(fn):
        import inspect
        import typing

        @_functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with resource_lock(f"{prefix}:{kwargs.get(param)}"):
                return fn(*args, **kwargs)

        # FastAPI resolves string annotations against the *wrapper's* module globals; hand it resolved types instead.
        hints = typing.get_type_hints(fn, include_extras=True)
        sig = inspect.signature(fn)
        wrapper.__signature__ = sig.replace(
            parameters=[prm.replace(annotation=hints.get(prm.name, prm.annotation)) for prm in sig.parameters.values()],
            return_annotation=hints.get("return", sig.return_annotation),
        )
        return wrapper

    return deco

