"""Public judge mode (STREETPRINT_PUBLIC_JUDGE=1): the same app, narrowed for teachers reaching it from outside this machine.

- Only judge demo sessions exist: POST /sessions (designer) and the free-form /ai/chat are closed.
  Every other endpoint still checks resource ownership, so a demo only sees its own copy.
- The admin token is never accepted, even if STREETPRINT_ADMIN_TOKEN is set (see deps.optional_principal).
- Limits: requests per IP per minute; costly actions (AI generation, judge runs, exports) per IP per hour and in total per hour;
  new demo sessions per IP per hour. Behind a tunnel, set STREETPRINT_CLIENT_IP_HEADER to the header it sets;
  without it every visitor counts as one IP, so the limits only get stricter.
This module does not open a tunnel or listen on a public address: scripts/sp start-public binds 127.0.0.1.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from ..config import settings
from .deps import ApiError, client_ip, limiter

CLOSED = [
    ("POST", re.compile(r"^/api/v1/sessions$"), "公开评委模式不开放设计师会话：请从评委页「加载演示」进入（每个演示是独立隔离的空间）"),
    ("POST", re.compile(r"^/api/v1/ai/chat$"), "公开评委模式不开放自由对话接口"),
]

COSTLY = [  # (method, path, weight): one generation = 3 images; a batch runs all 8 cases
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/generations$"), 1),
    ("POST", re.compile(r"^/api/v1/designs/[^/]+/versions$"), 1),
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/exports$"), 1),
    ("POST", re.compile(r"^/api/v1/judge/runs$"), 1),
    ("POST", re.compile(r"^/api/v1/judge/runs/batch$"), 8),
    ("POST", re.compile(r"^/api/v1/ai/(brief|ping|projects/[^/]+/brief)$"), 1),
]


def _match(method: str, path: str, table) -> Optional[Tuple]:
    for row in table:
        if row[0] == method and row[1].match(path):
            return row
    return None


def check(method: str, path: str, ip: str) -> None:
    """Raise ApiError when public judge mode refuses or limits this request. No-op when the mode is off."""
    if not settings.public_judge or not path.startswith("/api/"):
        return
    closed = _match(method, path, CLOSED)
    if closed:
        raise ApiError(403, "PUBLIC_JUDGE_ONLY", closed[2])
    limiter.check(f"pub-rpm:{ip}", settings.public_rpm_per_ip, 60)
    if method == "POST" and path == "/api/v1/demo-sessions":
        limiter.check(f"pub-demo:{ip}", settings.public_demos_per_ip_hour, 3600)
        limiter.check("pub-demo:all", settings.public_demos_per_ip_hour * 6, 3600)
    costly = _match(method, path, COSTLY)
    if costly:
        limiter.check(f"pub-costly:{ip}", settings.public_costly_per_ip_hour, 3600, cost=costly[2])
        limiter.check("pub-costly:all", settings.public_costly_per_hour, 3600, cost=costly[2])


def describe() -> dict:
    return {
        "publicJudge": settings.public_judge,
        "limits": {"requestsPerIpPerMin": settings.public_rpm_per_ip, "costlyPerIpPerHour": settings.public_costly_per_ip_hour,
                   "costlyPerHour": settings.public_costly_per_hour, "demosPerIpPerHour": settings.public_demos_per_ip_hour,
                   "clientIpHeader": settings.client_ip_header or None} if settings.public_judge else None,
    }


__all__ = ["check", "describe", "client_ip"]
