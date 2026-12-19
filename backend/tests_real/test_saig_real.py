"""Real-service check for the SAIG image gateway. Run: scripts/sp test-real (needs SAIG_* in .env, authorised use only).

Without configuration this test reports BLOCKED (skip) with the exact steps; it never fakes a result.
"""
import os

import pytest

pytestmark = pytest.mark.real


def test_saig_generates_one_labelled_image():
    from app.config import settings
    from app.services import providers

    if not settings.saig_configured:
        pytest.skip("BLOCKED: SAIG 未配置。补测步骤：在仓库根 .env 填写 SAIG_BASE_URL / SAIG_API_KEY / SAIG_IMAGE_MODEL（获授权后），再运行 scripts/sp test-real；预计 1 次调用")
    res = providers.run_saig("A", providers.build_prompt("A", "巴公房子", ["红砖"], "", "", True), 12345)
    assert res.ai_generated is True
    assert res.image.size[0] >= 512 and res.request_id
