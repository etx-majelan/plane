# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Thread Sync, Slack to Plane: replies in a synced thread become work item comments"""

import json
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from crum import impersonate
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone
from slack_sdk import WebClient

from plane.app.serializers import IssueCommentSerializer
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.webhook_task import model_activity
from plane.db.models import IssueComment
from plane.majelan.slack.config import get_config
from plane.majelan.slack.identity import can_write, plane_user
from plane.majelan.slack.models import SlackInstallation, SlackPostedMessage, SlackThreadLink
from plane.majelan.slack.tasks import display_name
from plane.majelan.slack.text import to_html, user_ids
from plane.utils.exception_logger import log_exception

# thread_broadcast is a reply also sent to the channel; edits, joins and files carry other subtypes
REPLY_SUBTYPES = {None, "thread_broadcast"}
CATCH_UP_WINDOW = timedelta(days=14)
MAX_REPLIES = 200


def is_reply(message: dict) -> bool:
    """A human reply inside a thread, not its parent"""
    thread_ts = message.get("thread_ts")
    return (
        bool(thread_ts)
        and message.get("ts") != thread_ts
        and not message.get("bot_id")
        and message.get("subtype") in REPLY_SUBTYPES
    )


def synced_links(**filters):
    # The deleted_at filter matters: soft delete cascades to the links in a later task
    return SlackThreadLink.objects.filter(sync=True, issue__deleted_at__isnull=True, **filters).select_related(
        "issue", "project__workspace"
    )


def fallback_author(link: SlackThreadLink):
    """Who posts for a Slack user without a Plane seat: the installer, else the work item's creator"""
    installation = SlackInstallation.objects.filter(workspace_id=link.project.workspace_id).first()
    return (installation and installation.installed_by) or link.issue.created_by


def import_reply(link: SlackThreadLink, message: dict, client) -> IssueComment | None:
    if not is_reply(message):
        return None
    external_id = f"{link.channel_id}:{message['ts']}"
    if IssueComment.all_objects.filter(issue=link.issue, external_source="slack", external_id=external_id).exists():
        return None
    # Plane's own posts, e.g. a comment mirrored with its author's user token
    if SlackPostedMessage.objects.filter(channel_id=link.channel_id, ts=message["ts"]).exists():
        return None
    text = message.get("text", "")
    names = {uid: display_name(client, uid) for uid in user_ids(text)}
    author = plane_user(link.team_id, message["user"], client)
    if can_write(author, link.project):
        body = to_html([(None, text)], names)
    else:
        author = fallback_author(link)
        body = to_html([(f"{display_name(client, message['user'])} on Slack", text)], names)
    if author is None:
        return None
    return add_comment(link.issue, author, body, external_source="slack", external_id=external_id)


def add_comment(issue, author, body: str, **external) -> IssueComment:
    """A comment by author with the web's side effects (history, notifications, webhooks) after the commit"""
    with impersonate(author):
        comment = IssueComment.objects.create(
            issue=issue, project=issue.project, actor=author, comment_html=body, **external
        )
    data = json.dumps(IssueCommentSerializer(comment).data, cls=DjangoJSONEncoder)
    actor, origin = str(author.id), settings.WEB_URL
    slug = issue.workspace.slug

    def dispatch():
        issue_activity.delay(
            type="comment.activity.created",
            requested_data=data,
            actor_id=actor,
            issue_id=str(issue.id),
            project_id=str(issue.project_id),
            current_instance=None,
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=origin,
        )
        model_activity.delay(
            model_name="issue_comment",
            model_id=str(comment.id),
            requested_data={"comment_html": body},
            current_instance=None,
            actor_id=actor,
            slug=slug,
            origin=origin,
        )

    transaction.on_commit(dispatch, robust=True)
    return comment


def on_message(envelope: dict, client) -> None:
    """A live reply: imported into every work item its thread syncs with; the cursor is left to the catch-up"""
    event = envelope["event"]
    links = synced_links(team_id=envelope["team_id"], channel_id=event["channel"], thread_ts=event["thread_ts"])
    # The row lock keeps a concurrent catch-up from importing the same reply
    for link in links.select_for_update(of=("self",)):
        import_reply(link, event, client)


@shared_task
def catch_up():
    """Import replies the live events missed, e.g. while the database was stopped"""
    config = get_config()
    if config is None:
        return
    try:
        recent = synced_links(
            project__workspace__slug=config.workspace_slug, updated_at__gte=timezone.now() - CATCH_UP_WINDOW
        )
        link_ids = list(recent.values_list("id", flat=True))
    except (OperationalError, InterfaceError):
        # The database is stopped at night; the next run catches up
        return
    client = WebClient(token=config.bot_token)
    for link_id in link_ids:
        try:
            with transaction.atomic():
                link = synced_links(pk=link_id).select_for_update(of=("self",)).first()
                if link:
                    _catch_up_link(link, client)
        except Exception as e:
            log_exception(e)


def _catch_up_link(link: SlackThreadLink, client) -> None:
    # shortcut: one page of replies; the cursor moves forward each hour, so only a burst above 200 waits
    replies = client.conversations_replies(
        channel=link.channel_id, ts=link.thread_ts, oldest=link.last_synced_ts or link.thread_ts, limit=MAX_REPLIES
    )["messages"]
    replies = [m for m in replies if is_reply(m)]
    for message in replies:
        import_reply(link, message, client)
    latest = max((m["ts"] for m in replies), key=Decimal, default=None)
    if latest and (not link.last_synced_ts or Decimal(latest) > Decimal(link.last_synced_ts)):
        link.last_synced_ts = latest
        link.save(update_fields=["last_synced_ts", "updated_at"])
