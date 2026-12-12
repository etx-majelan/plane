# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Submission of the Create a Work Item modal: validated in the request, created in a Celery task"""

import html
import json

from celery import shared_task
from django.db import transaction
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from plane.db.models import Project
from plane.majelan.slack import escape
from plane.majelan.slack.config import get_config
from plane.majelan.slack.identity import can_write, plane_user
from plane.majelan.slack.models import SlackThreadLink, SlackWorkItemSource
from plane.majelan.slack.tasks import FAILED, display_name, issue_key, issue_url, live_issue
from plane.majelan.slack.text import footer
from plane.majelan.slack.workitems import create_work_item
from plane.utils.exception_logger import log_exception

NO_ACCOUNT = "No Plane account matches your Slack email, so no work item was created."
NO_ACCESS = "You do not have access to create work items in that project."


def read(values: dict) -> dict:
    """A view's state values keyed by action_id; block_ids carry a project suffix"""
    out = {}
    for block in values.values():
        for action_id, value in block.items():
            if "selected_options" in value:
                out[action_id] = [o["value"] for o in value["selected_options"]]
            elif "selected_option" in value:
                out[action_id] = (value["selected_option"] or {}).get("value")
            else:
                out[action_id] = value.get("value")
    return out


def paragraphs(text: str | None) -> str:
    return "".join(f"<p>{html.escape(line)}</p>" for line in (text or "").splitlines() if line.strip())


def submit(payload: dict) -> dict | None:
    """Slack's answer to a view_submission: field errors, or None to close the modal"""
    view = payload["view"]
    fields = read(view["state"]["values"])
    errors = {}
    if not fields.get("project"):
        errors["project"] = "Choose a project."
    if not (fields.get("title") or "").strip():
        errors["title"] = "Enter a title."
    if errors:
        return {"response_action": "errors", "errors": errors}
    try:
        create_from_modal.delay(fields, json.loads(view["private_metadata"]))
    except Exception as e:
        log_exception(e)
        return {"response_action": "errors", "errors": {"title": FAILED}}
    return None


def notify(client, meta: dict, text: str, public=False) -> None:
    """In the source thread when public, else ephemeral; a DM when the bot cannot post in the channel"""
    try:
        if public:
            client.chat_postMessage(channel=meta["channel"], thread_ts=meta["thread_ts"], text=text)
        else:
            extra = {"thread_ts": meta["thread_ts"]} if meta.get("thread_ts") else {}
            client.chat_postEphemeral(channel=meta["channel"], user=meta["user"], text=text, **extra)
    except SlackApiError:
        client.chat_postMessage(channel=meta["user"], text=text)


@shared_task
def create_from_modal(fields: dict, meta: dict):
    config = get_config()
    if config is None:
        return
    client = WebClient(token=config.bot_token)
    try:
        text, public = _create(client, config, fields, meta)
    except Exception as e:
        log_exception(e)
        text, public = FAILED, False
    # Kept apart so a failed confirmation never reads as a failed creation (and a retried duplicate)
    try:
        notify(client, meta, text, public)
    except Exception as e:
        log_exception(e)


def _create(client, config, fields: dict, meta: dict) -> tuple[str, bool]:
    """The message for the user, and whether it goes in the thread"""
    user = plane_user(meta["team"], meta["user"], client)
    if user is None:
        return NO_ACCOUNT, False
    project = Project.objects.filter(
        pk=fields["project"], workspace__slug=config.workspace_slug, archived_at__isnull=True
    ).first()
    if project is None or not can_write(user, project):
        return NO_ACCESS, False
    as_intake = fields.get("add_as") == "intake" and project.intake_view
    keys = ("priority",) if as_intake else ("priority", "state", "labels", "assignees")
    names = {"state": "state_id", "labels": "label_ids", "assignees": "assignee_ids"}
    extra = {names.get(k, k): fields[k] for k in keys if fields.get(k)}
    description = paragraphs(fields.get("description"))
    shortcut = meta["source"] == "shortcut"
    permalink = None
    if shortcut:
        permalink = (
            meta.get("permalink")
            or client.chat_getPermalink(channel=meta["channel"], message_ts=meta["ts"])["permalink"]
        )
        author = display_name(client, meta["author"]) if meta.get("author") else None
        description += footer(meta.get("channel_name"), author, permalink)
    with transaction.atomic():
        issue = create_work_item(
            project, user, fields["title"].strip(), description or "<p></p>", permalink, as_intake=as_intake, **extra
        )
        if shortcut:
            # The :ticket: trigger then finds this message already handled
            source, _ = SlackWorkItemSource.objects.get_or_create(
                team_id=meta["team"], channel_id=meta["channel"], message_ts=meta["ts"], project=project
            )
            if not live_issue(source):
                source.issue, source.permalink = issue, permalink
                source.save(update_fields=["issue", "permalink", "updated_at"])
            if fields.get("thread_sync") and not as_intake:
                SlackThreadLink.objects.create(
                    issue=issue,
                    project=project,
                    team_id=meta["team"],
                    channel_id=meta["channel"],
                    thread_ts=meta["thread_ts"],
                    sync=True,
                    # Replies before the source message are not part of the request
                    last_synced_ts=meta["ts"],
                )
    return f"Created {issue_key(issue)} {escape(issue.name)} <{issue_url(issue)}>", shortcut
