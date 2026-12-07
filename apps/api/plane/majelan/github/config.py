# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import base64
import os
import re
from dataclasses import dataclass

DEFAULT_PRODUCTION_ENV = r"(^|[-_])(production|prod)$"
DEFAULT_STAGING_ENV = r"(^|[-_])staging$"


@dataclass(frozen=True)
class GithubConfig:
    app_id: str
    private_key: str
    webhook_secret: bytes
    org: str
    workspace_slug: str
    link_only_repositories: frozenset[str]
    production_env: re.Pattern
    staging_env: re.Pattern


def get_config() -> GithubConfig | None:
    """The integration's settings, read on each call; None when MX_GITHUB_APP_ID is unset (module off)"""
    env = os.environ.get
    app_id = env("MX_GITHUB_APP_ID", "").strip()
    if not app_id:
        return None
    return GithubConfig(
        app_id=app_id,
        private_key=base64.b64decode(env("MX_GITHUB_APP_PRIVATE_KEY", "")).decode(),
        webhook_secret=env("MX_GITHUB_WEBHOOK_SECRET", "").encode(),
        org=env("MX_GITHUB_ORG", "").strip(),
        workspace_slug=env("MX_GITHUB_WORKSPACE_SLUG", "").strip(),
        link_only_repositories=frozenset(
            name.strip().lower() for name in env("MX_GITHUB_LINK_ONLY_REPOSITORIES", "").split(",") if name.strip()
        ),
        production_env=re.compile(env("MX_GITHUB_PRODUCTION_ENV_REGEX") or DEFAULT_PRODUCTION_ENV, re.IGNORECASE),
        staging_env=re.compile(env("MX_GITHUB_STAGING_ENV_REGEX") or DEFAULT_STAGING_ENV, re.IGNORECASE),
    )


def stage_for_environment(config: GithubConfig, environment: str) -> str | None:
    if config.production_env.search(environment):
        return "production"
    if config.staging_env.search(environment):
        return "staging"
    return None
