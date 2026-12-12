# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Reply: the button on Plane's Slack posts opens a modal whose text becomes a work item comment"""

import json

from celery import shared_task
from slack_sdk import WebClient

from plane.db.models import Issue
from plane.majelan.slack.config import get_config
from plane.majelan.slack.create import read
from plane.majelan.slack.identity import can_write, plane_user
from plane.majelan.slack.modals import input_block, message_view, plain
from plane.majelan.slack.sync import add_comment
from plane.majelan.slack.text import to_html
from plane.utils.exception_logger import log_exception

REPLY_ID = "reply_comment"
TITLE = "Reply"
NO_ACCOUNT = "No Plane account matches your Slack email, so no comment was added."
NO_ACCESS = "You do not have access to comment in that project."
NOT_FOUND = "Work item not found."
FAILED = "Something went wrong while adding the comment; try again in a moment."


def check(config, client, meta: dict, no_account=NO_ACCOUNT, no_access=NO_ACCESS):
    """(user, issue, None) when that Slack user may write on that work item, else (None, None, reason)"""
    user = plane_user(meta["team"], meta["user"], client)
    if user is None:
        return None, None, no_account
    issue = Issue.issue_objects.filter(pk=meta["issue"], workspace__slug=config.workspace_slug)
    issue = issue.select_related("project", "workspace").first()
    if issue is None:
        return None, None, NOT_FOUND
    return (user, issue, None) if can_write(user, issue.project) else (None, None, no_access)


def view(meta: dict) -> dict:
    element = {"type": "plain_text_input", "action_id": "comment", "multiline": True, "max_length": 3000}
    return {
        "type": "modal",
        "callback_id": REPLY_ID,
        "title": plain(TITLE),
        "submit": plain("Reply"),
        "close": plain("Cancel"),
        "private_metadata": json.dumps(meta),
        "blocks": [input_block("comment", "Comment", element)],
    }


def open_view(config, client, payload: dict) -> dict:
    """The modal for the clicked work item, or a one-section refusal"""
    meta = {
        "team": payload["team"]["id"],
        "user": payload["user"]["id"],
        "issue": payload["actions"][0]["value"],
    }
    reason = check(config, client, meta)[2]
    return message_view(reason, TITLE) if reason else view(meta)


def submit(payload: dict) -> dict | None:
    view_ = payload["view"]
    text = (read(view_["state"]["values"]).get("comment") or "").strip()
    if not text:
        return {"response_action": "errors", "errors": {"comment": "Enter a comment."}}
    try:
        reply_from_modal.delay(text, json.loads(view_["private_metadata"]))
    except Exception as e:
        log_exception(e)
        return {"response_action": "errors", "errors": {"comment": FAILED}}
    return None


@shared_task
def reply_from_modal(text: str, meta: dict):
    config = get_config()
    if config is None:
        return
    client = WebClient(token=config.bot_token)
    try:
        # Checked again: the item may be gone or the access revoked since the modal opened
        user, issue, reason = check(config, client, meta)
        if reason is None:
            add_comment(issue, user, to_html([(None, text)], {}))
            return
    except Exception as e:
        log_exception(e)
        reason = FAILED
    try:
        # The modal is closed by now, so the refusal goes to the person's DM
        client.chat_postMessage(channel=meta["user"], text=reason)
    except Exception as e:
        log_exception(e)
