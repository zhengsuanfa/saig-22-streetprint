"""Unit: generation provider adapters. The SAIG adapter is exercised against a local fake gateway on an aux port
(7220–7229) — never the real paid service. Also: test-only stub isolation, log redaction, temp-file expiry."""
from __future__ import annotations

import base64
import io
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PIL import Image

from app.config import settings
from app.services import jobs as J
from app.services import procedural as P
from app.services import providers

FAKE_KEY = "sk-test-not-a-real-key-123456"


def _port() -> int:
    for port in range(7229, 7219, -1):
        with socket.socket() as s:
            # same option HTTPServer binds with: a port left in TIME_WAIT by an earlier fake gateway is free to reuse
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no aux port free")


class _Gateway(BaseHTTPRequestHandler):
    mode = "ok"
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Gateway.seen.append({"auth": self.headers.get("Authorization"), "body": body})
        m = _Gateway.mode
        if m == "slow":
            time.sleep(1.5)
        if m in ("401", "503", "400"):
            self.send_response(int(m))
            self.end_headers()
            self.wfile.write(b'{"error":"x"}')
            return
        buf = io.BytesIO()
        Image.new("RGB", (640, 640), (120, 60, 40)).save(buf, "PNG")
        out = {"model": "fake-image-1", "id": "gw-req-1", "data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}] if m != "empty" else [{}]}
        raw = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("x-request-id", "gw-hdr-42")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture()
def gateway(monkeypatch):
    port = _port()
    srv = HTTPServer(("127.0.0.1", port), _Gateway)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    monkeypatch.setattr(settings, "saig_base_url", f"http://127.0.0.1:{port}/v1")
    monkeypatch.setattr(settings, "saig_api_key", FAKE_KEY)
    monkeypatch.setattr(settings, "saig_image_model", "fake-image-1")
    monkeypatch.setattr(settings, "saig_timeout_s", 1.0)
    monkeypatch.setattr(settings, "saig_image_timeout_s", 1.0)
    _Gateway.seen = []
    yield _Gateway
    srv.shutdown()
    srv.server_close()


def test_saig_unconfigured_is_explicit():
    assert not settings.saig_configured
    assert providers.provider_status()["saig"]["state"] == "unconfigured"
    with pytest.raises(J.FatalError) as ei:
        providers.run_saig("A", "prompt", 1)
    assert ei.value.code == "PROVIDER_NOT_CONFIGURED"


def test_saig_success_is_marked_ai(gateway):
    gateway.mode = "ok"
    assert providers.provider_status()["saig"]["state"] == "configured"
    res = providers.run_saig("B", providers.build_prompt("B", "测试街", ["红砖"], "", "", True), 777)
    assert res.ai_generated and res.provider == "saig" and res.model_version == "fake-image-1"
    assert res.request_id.startswith("gw-hdr-42") and res.seed == 777
    # composed master: AI pixels pasted 1:1 (never upscaled), so the master is the panel size / panel fraction
    meta = res.meta["ai_meta"]
    assert meta["raw"]["px"] == [640, 640] and meta["compose"]["upscaled"] is False and meta["compose"]["aiScale"] == 1.0
    assert res.image.size == (1000, 1000)
    assert res.key_regions and res.depicts_architecture
    # the advisory vision self-check never fails the generation (fake gateway has no chat endpoint -> recorded as error)
    assert meta["visionCheck"]["status"] in ("error", "clear", "flagged")
    sent = [c for c in gateway.seen if "prompt" in c["body"]][-1]  # the image call (the last POST is the vision self-check)
    assert sent["auth"] == f"Bearer {FAKE_KEY}" and "尊重历史建筑原貌" in sent["body"]["prompt"]
    assert FAKE_KEY not in json.dumps(providers.provider_status(), ensure_ascii=False)


@pytest.mark.parametrize("mode,exc,code", [
    ("401", J.FatalError, "UPSTREAM_AUTH"),
    ("400", J.FatalError, "UPSTREAM_REJECTED"),
    ("503", J.RetryableError, "UPSTREAM_FAILED"),
    ("slow", J.RetryableError, "UPSTREAM_TIMEOUT"),
    ("empty", J.FatalError, "UPSTREAM_BAD_RESPONSE"),
])
def test_saig_failures_are_classified(gateway, mode, exc, code):
    gateway.mode = mode
    with pytest.raises(exc) as ei:
        providers.run_saig("A", "prompt", 1)
    assert ei.value.code == code
    assert FAKE_KEY not in str(ei.value.message) and FAKE_KEY not in str(getattr(ei.value, "details", "") or "")


def test_saig_unreachable_is_retryable(monkeypatch):
    port = _port()  # bound-then-released: nothing listens there
    monkeypatch.setattr(settings, "saig_base_url", f"http://127.0.0.1:{port}/v1")
    monkeypatch.setattr(settings, "saig_api_key", FAKE_KEY)
    monkeypatch.setattr(settings, "saig_timeout_s", 1.0)
    with pytest.raises(J.RetryableError) as ei:
        providers.run_saig("A", "prompt", 1)
    assert ei.value.code == "UPSTREAM_UNAVAILABLE"


def test_test_stub_only_in_test_env(monkeypatch):
    inp = P.GenInput(theme="桩", motifs=[], seed=3)
    assert "test-stub" in providers.provider_status()
    res = providers.run_test_stub("A", inp, "p", 400)
    assert res.ai_generated and res.provider == "test-stub"
    monkeypatch.setattr(settings, "env", "dev")
    assert "test-stub" not in providers.provider_status()
    with pytest.raises(J.FatalError) as ei:
        providers.run_test_stub("A", inp, "p", 400)
    assert ei.value.code == "PROVIDER_NOT_AVAILABLE"


def test_simulation_forbidden_for_designer_outside_test_env(monkeypatch, app_client, designer):
    from tests import helpers as H

    p = H.create_project(app_client, designer, "演练权限")
    monkeypatch.setattr(settings, "env", "dev")
    r = app_client.post(f"/api/v1/projects/{p['id']}/generations", json={"simulate": "upstream_timeout_once"}, headers=designer)
    H.assert_error(r, 403, "FORBIDDEN")
    r = app_client.post(f"/api/v1/projects/{p['id']}/generations", json={"provider": "test-stub"}, headers=designer)
    H.assert_error(r, 422, "PROVIDER_NOT_AVAILABLE")


def test_log_redaction():
    from app.main import redact

    s = redact("GET /api/v1/files/f1?exp=1&sig=deadbeefcafe Authorization: Bearer sp_abcdefghijklmnopqrstuvwxyz token sp_ZZZZZZZZyyyyyyyy")
    assert "deadbeefcafe" not in s and "abcdefghijklmnopqrstuvwxyz" not in s and "yyyyyyyy" not in s
    assert "sig=***" in s


def test_expired_temp_files_are_purged():
    from datetime import timedelta

    from app.db import SessionLocal
    from app.models import File, now
    from app.services.storage import abs_path, purge_expired, save_bytes

    with SessionLocal() as db:
        f = save_bytes(db, b"temporary proof bytes", name="tmp.pdf", mime="application/pdf", kind="proof", owner_id=None, ttl_hours=6)
        keep = save_bytes(db, b"permanent bytes", name="keep.pdf", mime="application/pdf", kind="print_pdf", owner_id=None)
        db.commit()
        path, keep_path = abs_path(f), abs_path(keep)
        assert path.exists()
        f.expires_at = now() - timedelta(seconds=1)
        db.commit()
        n = purge_expired(db)
        db.commit()
        assert n >= 1 and not path.exists() and db.get(File, f.id) is None
        assert keep_path.exists() and db.get(File, keep.id) is not None


def test_style_prompts_carry_no_fixed_subject_motifs():
    """Each style fixes only composition and visual language; the subject comes from the theme and the user's elements.
    Regression: style C used to hard-code 拱窗、清水红砖与梧桐叶, so 江汉路 came out looking like 巴公房子."""
    for slot in "ABC":
        p = providers.build_prompt(slot, "江汉路", [], "", "", True)
        assert "主题：江汉路；" in p and "武汉" not in p and "江岸" not in p  # no location is invented
        for w in ("红砖", "清水", "梧桐", "拱窗", "阳台"):
            assert w not in p, (slot, w, p)
    p = providers.build_prompt("C", "江汉路", ["钟楼", "骑楼"], "", "", False)
    assert "元素：钟楼、骑楼" in p
    # the project's own location and style preferences reach the AI prompt
    p = providers.build_prompt("A", "江汉路", ["钟楼"], "", "", True, location="武汉 · 江汉区", style_prefs=["高对比", "低饱和"])
    assert "主题：江汉路（武汉 江汉区）" in p and "风格偏好：高对比、低饱和" in p


def test_custom_prompt_body_keeps_fixed_safety_tail():
    """A user-edited prompt replaces only the creative part; the preservation and no-text clauses are always appended."""
    default = providers.build_prompt("A", "江汉路", ["钟楼"], "立体感强", "", True)
    assert default == providers.prompt_body("A", "江汉路", ["钟楼"], "立体感强") + "；" + providers.prompt_tail(True, "")
    custom = providers.build_prompt("A", "江汉路", ["红砖"], "", "穹顶不改", True, body="江汉关大楼钟楼，花岗岩立柱，朱砂木刻。")
    assert custom.startswith("江汉关大楼钟楼，花岗岩立柱，朱砂木刻；") and "红砖" not in custom
    assert "必须尊重历史建筑原貌" in custom and "穹顶不改" in custom and custom.endswith("画面无文字、无水印、无签名、无边框")
    assert "尊重历史建筑原貌" not in providers.build_prompt("B", "江汉路", [], "", "", False, body="街景线稿")


def test_lattice_draws_only_named_motifs():
    """Template C used to draw arches (and some bricks / leaves) for every theme. Now it only draws what the theme,
    elements or requirements name; the window lattice is the style and is always there."""
    plain = P.render_lattice(P.GenInput(theme="江汉路", motifs=["钟楼", "花岗岩立柱"], seed=11), 400)
    assert set(plain.cells) == {"lattice"}
    named = P.render_lattice(P.GenInput(theme="黎黄陂路", motifs=["拱窗", "红砖", "梧桐"], seed=11), 400)
    assert {"arch", "brick", "leaf", "lattice"} >= set(named.cells) >= {"arch", "leaf"}
