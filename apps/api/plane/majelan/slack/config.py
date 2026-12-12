# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import os
from dataclasses import dataclass
from functools import cached_property

from plane.majelan.slack.tokens import decrypt
from plane.utils.exception_logger import log_exception


@dataclass(frozen=True)
class SlackConfig:
    signing_secret: bytes
    workspace_slug: str

    @cached_property
    def bot_token(self) -> str:
        # Resolved on first use so building the config never reads the database before the signature check
        return bot_token(self.workspace_slug) or ""


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _installation(workspace_slug: str):
    from plane.majelan.slack.models import SlackInstallation

    return SlackInstallation.objects.filter(workspace__slug=workspace_slug).first() if workspace_slug else None


def env_bot_token() -> str:
    return _env("MX_SLACK_BOT_TOKEN")


def bot_token(workspace_slug: str | None = None) -> str | None:
    """The bot token of the workspace's installation, else MX_SLACK_BOT_TOKEN; None when neither is set"""
    slug = _env("MX_SLACK_WORKSPACE_SLUG") if workspace_slug is None else workspace_slug
    try:
        installation = _installation(slug)
        if installation:
            return decrypt(installation.bot_token_enc)
    except Exception as e:
        # Database down, or a token encrypted under another SECRET_KEY: fall back to the env token
        log_exception(e, warning=True)
    return env_bot_token() or None


def oauth() -> tuple[str, str] | None:
    """The Slack app's OAuth client id and secret; None unless both are set"""
    client_id, secret = _env("SLACK_CLIENT_ID"), _env("SLACK_CLIENT_SECRET")
    return (client_id, secret) if client_id and secret else None


def enabled(workspace_slug: str) -> bool:
    """The module serves this workspace; unlike get_config, no bot token is needed, so the install can run"""
    return bool(_env("MX_SLACK_SIGNING_SECRET")) and _env("MX_SLACK_WORKSPACE_SLUG") == workspace_slug


def get_config() -> SlackConfig | None:
    """The Slack settings, read on each call; None unless the signing secret and a bot token are set"""
    secret, slug = _env("MX_SLACK_SIGNING_SECRET"), _env("MX_SLACK_WORKSPACE_SLUG")
    if not secret:
        return None
    if not env_bot_token():
        try:
            if _installation(slug) is None:
                return None
        except Exception as e:
            log_exception(e, warning=True)
            return None
    return SlackConfig(signing_secret=secret.encode(), workspace_slug=slug)
