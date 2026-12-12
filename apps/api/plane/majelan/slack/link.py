# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Link Work Item: search the work items a Slack user can read, link one to the thread and post its card"""

import json
import re

from celery import shared_task
from django.db.models import Exists, OuterRef, Q
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from plane.api.views.issue import visible_issue_q
from plane.db.models import Issue
from plane.majelan.slack import escape
from plane.majelan.slack.cards import work_item_blocks
from plane.majelan.slack.config import get_config
from plane.majelan.slack.create import notify, read
from plane.majelan.slack.identity import can_write, plane_user
from plane.majelan.slack.models import SlackThreadLink
from plane.majelan.slack.tasks import issue_key
from plane.utils.exception_logger import log_exception

NO_ACCOUNT = "No Plane account matches your Slack email, so no work item was linked."
NOT_FOUND = "Work item not found, or you do not have access to it."
NO_ACCESS = "You do not have access to link work items in that project."
FAILED = "Something went wrong while linking the work item; try again in a moment."
MAX_RESULTS = 20
_KEY = re.compile(r"^\s*([A-Za-z0-9]+)-(\d+)\s*$")


def readable_issues(user, workspace_slug: str):
    """Work items of unarchived projects that user may view, as IssueSearchEndpoint filters them"""
    visible = Issue.issue_objects.filter(id=OuterRef("id")).filter(visible_issue_q(user)).values("id")
    return Issue.issue_objects.filter(workspace__slug=workspace_slug, project__archived_at__isnull=True).filter(
        Exists(visible)
    )


def search(user, workspace_slug: str, query: str) -> list[tuple[str, str]]:
    """(label, value) options: name, project key or sequence id, as IssueSearchEndpoint; KEY-N matches that item"""
    q = Q(name__icontains=query)
    key = _KEY.match(query)
    if key:
        q |= Q(project__identifier__iexact=key.group(1), sequence_id=key.group(2))
    else:
        q |= Q(project__identifier__icontains=query)
        for sequence_id in re.findall(r"\b\d+\b", query):
            q |= Q(sequence_id=sequence_id)
    issues = readable_issues(user, workspace_slug).filter(q).select_related("project")
    issues = issues.order_by("project__identifier", "sequence_id")[:MAX_RESULTS]
    return [(f"{issue_key(i)} {i.name}", str(i.id)) for i in issues]


def submit(payload: dict) -> dict | None:
    """Slack's answer to the Link submission: a field error, or None to close the modal"""
    view = payload["view"]
    work_item = read(view["state"]["values"]).get("work_item")
    if not work_item:
        return {"response_action": "errors", "errors": {"work_item": "Choose a work item."}}
    try:
        link_from_modal.delay(work_item, json.loads(view["private_metadata"]))
    except Exception as e:
        log_exception(e)
        return {"response_action": "errors", "errors": {"work_item": FAILED}}
    return None


@shared_task
def link_from_modal(issue_id: str, meta: dict):
    config = get_config()
    if config is None:
        return
    client = WebClient(token=config.bot_token)
    try:
        _link(client, config, issue_id, meta)
    except Exception as e:
        log_exception(e)


def _link(client, config, issue_id: str, meta: dict) -> None:
    user = plane_user(meta["team"], meta["user"], client)
    if user is None:
        return notify(client, meta, NO_ACCOUNT)
    # The submitted value is checked again: the item may be gone or the access revoked since the search
    issue = readable_issues(user, config.workspace_slug).filter(pk=issue_id).select_related("project", "state").first()
    if issue is None:
        return notify(client, meta, NOT_FOUND)
    if not can_write(user, issue.project):
        return notify(client, meta, NO_ACCESS)
    # A link made with Thread Sync at creation keeps syncing
    SlackThreadLink.objects.get_or_create(
        issue=issue,
        channel_id=meta["channel"],
        thread_ts=meta["thread_ts"],
        defaults={"project": issue.project, "team_id": meta["team"], "sync": False},
    )
    text, blocks = f"{issue_key(issue)} {escape(issue.name)}", work_item_blocks(issue)
    try:
        client.chat_postMessage(channel=meta["channel"], thread_ts=meta["thread_ts"], text=text, blocks=blocks)
    except SlackApiError:
        # The bot is not in the channel: the card goes to the user's DM
        client.chat_postMessage(channel=meta["user"], text=text, blocks=blocks)
