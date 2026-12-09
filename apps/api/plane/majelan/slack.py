# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack direct messages for people mentioned in page comments"""

import os

from django.conf import settings
from django.core.cache import cache
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from plane.db.models import User
from plane.utils.exception_logger import log_exception

HIT_TTL = 86400
MISS_TTL = 3600
MAX_COMMENT = 500


def slack_client() -> WebClient | None:
    """A client for MX_SLACK_BOT_TOKEN, read on each call; None when unset (Slack off)"""
    token = os.environ.get("MX_SLACK_BOT_TOKEN", "").strip()
    return WebClient(token=token) if token else None


def escape(text: str) -> str:
    """Slack's control characters, so user text cannot ping a channel or forge a link"""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_user_id(email: str) -> str | None:
    key = f"majelan:slack:user:{email.lower()}"
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    client = slack_client()
    if client is None:
        return None
    try:
        found = client.users_lookupByEmail(email=email.lower())["user"]["id"]
    except SlackApiError as e:
        # users_not_found is the normal miss; anything else is cached briefly too to spare the rate limit
        if e.response.get("error") != "users_not_found":
            log_exception(e)
        found = None
    except Exception as e:
        log_exception(e)
        return None
    cache.set(key, found or "", HIT_TTL if found else MISS_TTL)
    return found


def message_blocks(comment) -> tuple[str, list]:
    thread = comment.thread
    page = thread.page
    actor = escape(getattr(comment.created_by, "display_name", None) or "Someone")
    page_name = escape(page.name or "Untitled")
    body = (comment.comment_stripped or "").strip()
    body = escape(body if len(body) <= MAX_COMMENT else body[:MAX_COMMENT] + "…")
    web_url = (settings.WEB_URL or "").rstrip("/")
    url = (
        f"{web_url}/{thread.workspace.slug}/projects/{thread.project_id}/pages/{page.id}/"
        f"?paneTab=comments&thread={thread.id}"
    )
    headline = f"{actor} mentioned you on *{page_name}*"
    section = lambda text: {"type": "section", "text": {"type": "mrkdwn", "text": text}}  # noqa: E731
    # Slack rejects a section with empty text, so a missing quote or body gets no block
    blocks = [
        section(headline),
        *([section(f"> {escape(thread.quote)}")] if thread.quote else []),
        *([section(body)] if body else []),
        {
            "type": "actions",
            "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Open the thread"}, "url": url}],
        },
    ]
    return f"{actor} mentioned you on {page_name}", blocks


def send_mention_dms(comment, user_ids: list) -> None:
    """DM each mentioned user found in Slack by email; every Slack failure is logged and swallowed"""
    client = slack_client()
    if client is None or not user_ids:
        return
    try:
        text, blocks = message_blocks(comment)
        emails = User.objects.filter(id__in=user_ids).values_list("email", flat=True)
    except Exception as e:
        log_exception(e)
        return
    for email in emails:
        if not email:
            continue
        try:
            slack_id = slack_user_id(email)
            if slack_id:
                client.chat_postMessage(channel=slack_id, text=text, blocks=blocks)
        except Exception as e:
            log_exception(e)
