# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.core.cache import cache

from plane.tests.contract.api.majelan.conftest import (  # noqa: F401
    celery_eager,
    other_project,
    project,
    states,
)


@pytest.fixture(autouse=True)
def slack_env(monkeypatch, settings):
    monkeypatch.setenv("MX_SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("MX_SLACK_SIGNING_SECRET", "s3cret")
    monkeypatch.setenv("MX_SLACK_WORKSPACE_SLUG", "test-workspace")
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
