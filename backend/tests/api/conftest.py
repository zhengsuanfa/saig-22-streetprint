from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from tests import helpers as H


@pytest.fixture(scope="session")
def openapi(app_client):
    r = app_client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    return r.json()


@pytest.fixture(scope="session")
def schema_check(openapi):
    """validate(name, instance): validate a real response against components/schemas/<name> (refs resolved)."""

    def validate(name: str, instance, many: bool = False):
        ref = {"$ref": f"#/components/schemas/{name}"}
        schema = {"type": "array", "items": ref} if many else dict(ref)
        schema["components"] = openapi["components"]
        errors = sorted(Draft202012Validator(schema).iter_errors(instance), key=lambda e: list(e.path))
        assert not errors, f"{name}: " + "; ".join(f"{list(e.path)}: {e.message}" for e in errors[:5])

    return validate


@pytest.fixture(scope="module")
def owner_a(app_client):
    return H.new_designer(app_client, "owner-A")


@pytest.fixture(scope="module")
def owner_b(app_client):
    return H.new_designer(app_client, "owner-B")


@pytest.fixture(scope="module")
def gen_project(app_client, owner_a):
    """One generated (procedural) project owned by A: {project, revision, job}."""
    proj = H.create_project(app_client, owner_a, "接口测试街区", ["红砖", "街角"])
    rev, job = H.generate(app_client, owner_a, proj["id"])
    assert job["status"] == "succeeded", job
    return {"project": proj, "revision": rev, "job": job}

