# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.majelan.slack.config import get_config

pytestmark = pytest.mark.unit


def test_off_without_signing_secret(monkeypatch):
    monkeypatch.setenv("MX_SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.delenv("MX_SLACK_SIGNING_SECRET", raising=False)
    assert get_config() is None


def test_on_without_env_token_and_no_query(monkeypatch):
    # No django_db mark: any query would raise, so the config is built without the database
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN", raising=False)
    monkeypatch.setenv("MX_SLACK_SIGNING_SECRET", "sec")
    assert get_config().signing_secret == b"sec"


def test_reads_env(monkeypatch):
    monkeypatch.setenv("MX_SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("MX_SLACK_SIGNING_SECRET", "sec")
    monkeypatch.setenv("MX_SLACK_WORKSPACE_SLUG", "test-workspace")
    config = get_config()
    assert config.bot_token == "xoxb-test"
    assert config.signing_secret == b"sec"
    assert config.workspace_slug == "test-workspace"
