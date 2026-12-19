"""Signed file URLs: stable within a window so a page reload does not swap every <img> src (which aborted loads in
flight and defeated the browser cache — seen as net::ERR_ABORTED in E2E-02), yet always valid for at least the TTL."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from app.api import deps


def _q(url):
    q = parse_qs(urlparse(url).query)
    return int(q["exp"][0]), q["sig"][0]


def test_signed_url_is_stable_within_window_and_valid_for_ttl(monkeypatch):
    t0 = 1_800_000_000 + 17  # not on a window boundary
    monkeypatch.setattr(deps.time, "time", lambda: t0)
    a = deps.sign_file("file_x")
    monkeypatch.setattr(deps.time, "time", lambda: t0 + 45)
    b = deps.sign_file("file_x")
    assert a == b, "same file, same window → same URL"
    exp, sig = _q(a)
    assert t0 + 3600 <= exp <= t0 + 3600 + deps.SIGN_WINDOW_S
    assert exp % deps.SIGN_WINDOW_S == 0
    assert deps.verify_sig("file_x", exp, sig)
    assert not deps.verify_sig("file_y", exp, sig)
    assert deps.sign_file("file_y") != b
