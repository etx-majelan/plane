# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import base64

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache

from plane.db.models import Issue

from plane.tests.contract.api.majelan.conftest import (  # noqa: F401
    celery_eager,
    foreign_project,
    other_project,
    project,
    states,
)


@pytest.fixture(scope="session")
def private_key_pem():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


@pytest.fixture(autouse=True)
def github_env(monkeypatch, settings, private_key_pem):
    """Every MX_GITHUB_* setting, and a local cache instead of Valkey"""
    monkeypatch.setenv("MX_GITHUB_APP_ID", "12345")
    monkeypatch.setenv("MX_GITHUB_APP_PRIVATE_KEY", base64.b64encode(private_key_pem.encode()).decode())
    monkeypatch.setenv("MX_GITHUB_WEBHOOK_SECRET", "s3cret")
    monkeypatch.setenv("MX_GITHUB_ORG", "example-org")
    monkeypatch.setenv("MX_GITHUB_WORKSPACE_SLUG", "test-workspace")
    monkeypatch.setenv("MX_GITHUB_LINK_ONLY_REPOSITORIES", "")
    monkeypatch.delenv("MX_GITHUB_PRODUCTION_ENV_REGEX", raising=False)
    monkeypatch.delenv("MX_GITHUB_STAGING_ENV_REGEX", raising=False)
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()


@pytest.fixture
def gh(mocker):
    return mocker.patch("plane.majelan.github.client.gh")


@pytest.fixture
def paginate(mocker):
    return mocker.patch("plane.majelan.github.client.paginate")


@pytest.fixture
def issues(project, states):  # noqa: F811
    """MJP-1 to MJP-3, in backlog"""
    return [
        Issue.objects.create(name=f"W{n}", workspace=project.workspace, project=project, state=states["backlog"])
        for n in range(1, 4)
    ]
