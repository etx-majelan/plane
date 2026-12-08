# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.majelan.github.config import get_config, stage_for_environment


def test_off_without_app_id(monkeypatch):
    monkeypatch.delenv("MX_GITHUB_APP_ID")
    assert get_config() is None


def test_reads_settings(private_key_pem):
    config = get_config()
    assert config.app_id == "12345"
    assert config.private_key == private_key_pem
    assert config.webhook_secret == b"s3cret"
    assert config.org == "example-org"
    assert config.workspace_slug == "test-workspace"
    assert config.link_only_repositories == frozenset()


def test_link_only_list(monkeypatch):
    monkeypatch.setenv("MX_GITHUB_LINK_ONLY_REPOSITORIES", " Example-Org/Memory , ,example-org/x")
    assert get_config().link_only_repositories == frozenset({"example-org/memory", "example-org/x"})


@pytest.mark.parametrize(
    "environment, stage",
    [
        ("production", "production"),
        ("prod", "production"),
        ("app-prod", "production"),
        ("PRODUCTION", "production"),
        ("web_production", "production"),
        ("staging", "staging"),
        ("app-staging", "staging"),
        ("preprod", None),
        ("production-eu", None),
        ("ci", None),
        ("stagingx", None),
    ],
)
def test_default_stages(environment, stage):
    assert stage_for_environment(get_config(), environment) == stage


def test_stage_regex_override(monkeypatch):
    monkeypatch.setenv("MX_GITHUB_STAGING_ENV_REGEX", "^qa$")
    config = get_config()
    assert stage_for_environment(config, "qa") == "staging"
    assert stage_for_environment(config, "staging") is None
