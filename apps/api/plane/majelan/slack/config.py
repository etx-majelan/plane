# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class SlackConfig:
    bot_token: str
    signing_secret: bytes
    workspace_slug: str


def get_config() -> SlackConfig | None:
    """The Slack ticket settings, read on each call; None unless the bot token and signing secret are set"""
    env = os.environ.get
    token = env("MX_SLACK_BOT_TOKEN", "").strip()
    secret = env("MX_SLACK_SIGNING_SECRET", "").strip()
    if not token or not secret:
        return None
    return SlackConfig(
        bot_token=token, signing_secret=secret.encode(), workspace_slug=env("MX_SLACK_WORKSPACE_SLUG", "").strip()
    )
