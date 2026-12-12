# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from slack_sdk import WebClient

from plane.db.models import Issue, Project, ProjectMember, User
from plane.majelan.slack import escape
from plane.majelan.slack.config import get_config
from plane.majelan.slack.models import (
    SlackChannelLink,
    SlackEvent,
    SlackPostedMessage,
    SlackWorkItemSource,
)
from plane.majelan.slack.text import footer, parse_mention, title_from, to_html, user_ids
from plane.majelan.slack.workitems import create_work_item
from plane.utils.exception_logger import log_exception

EVENT_RETENTION = timedelta(days=30)
REQUEUE_AFTER = timedelta(minutes=5)
NAME_TTL = 86400
MIN_ROLE = 15
USAGE = "Mention me inside a thread, optionally followed by a project key and a title: `@Plane KEY title`."
FAILED = "Something went wrong while creating the work item; try again in a moment."
# Events nobody asked a reply for: thread replies to sync and links to preview
SILENT = ("message", "link_shared")


def display_name(client, slack_id: str) -> str:
    key = f"majelan:slack:name:{slack_id}"
    name = cache.get(key)
    if name:
        return name
    user = client.users_info(user=slack_id)["user"]
    name = user.get("profile", {}).get("display_name") or user.get("real_name") or slack_id
    cache.set(key, name, NAME_TTL)
    return name


def fetch_message(client, channel: str, ts: str) -> dict:
    """The message at ts, which conversations.history only returns for top-level messages"""
    messages = client.conversations_history(channel=channel, latest=ts, inclusive=True, limit=1)["messages"]
    if messages and messages[0]["ts"] == ts:
        return messages[0]
    # Slack puts the thread parent first even for a reply's ts, so no limit: the target is picked by ts
    replies = client.conversations_replies(channel=channel, ts=ts, oldest=ts, latest=ts, inclusive=True)["messages"]
    found = next((m for m in replies if m["ts"] == ts), None)
    if found is None:
        raise LookupError(f"message {ts} not found in {channel}")
    return found


def channel_name(client, channel: str, link: SlackChannelLink | None) -> str | None:
    if link:
        return link.channel_name
    try:
        return client.conversations_info(channel=channel)["channel"]["name"]
    except Exception as e:
        log_exception(e)
        return None


def live_issue(source: SlackWorkItemSource) -> Issue | None:
    # Soft delete nulls the foreign key through the cascade, but keep the deleted_at check for stale rows
    if source.issue_id is None:
        return None
    return Issue.all_objects.filter(pk=source.issue_id, deleted_at__isnull=True).select_related("project").first()


def issue_key(issue: Issue) -> str:
    return f"{issue.project.identifier}-{issue.sequence_id}"


def issue_url(issue: Issue) -> str:
    return f"{(settings.WEB_URL or '').rstrip('/')}/{issue.workspace.slug}/browse/{issue_key(issue)}/"


def handle(config, envelope: dict) -> None:
    """Create the work item a trigger asks for; Slack replies are queued for after the commit"""
    event = envelope["event"]
    team_id = envelope["team_id"]
    client = WebClient(token=config.bot_token)
    if event["type"] == "message":
        # Imported here: sync builds on this module's helpers
        from plane.majelan.slack.sync import on_message

        return on_message(envelope, client)
    if event["type"] == "link_shared":
        from plane.majelan.slack.unfurl import on_link_shared

        return on_link_shared(config, envelope, client)
    is_reaction = event["type"] == "reaction_added"
    channel = event["item"]["channel"] if is_reaction else event["channel"]
    slack_user = event["user"]
    root = None if is_reaction else event.get("thread_ts")

    def after_commit(call, **kwargs):
        def run():
            try:
                call(**kwargs)
            except Exception as e:
                log_exception(e)

        transaction.on_commit(run)

    def say(text: str):
        extra = {"thread_ts": root} if root else {}
        after_commit(client.chat_postEphemeral, channel=channel, user=slack_user, text=text, **extra)

    projects = Project.objects.filter(workspace__slug=config.workspace_slug, archived_at__isnull=True)
    forced = None
    if is_reaction:
        message_ts = event["item"]["ts"]
        message = fetch_message(client, channel, message_ts)
        root = message.get("thread_ts") or message_ts
        thread = [message]
        title_text = ""
    else:
        if not root:
            return say(USAGE)
        forced, title_text = parse_mention(event.get("text", ""), set(projects.values_list("identifier", flat=True)))
        message_ts = root
        mention_ts = float(event["ts"])
        replies = client.conversations_replies(channel=channel, ts=root, limit=200)["messages"]
        thread = [m for m in replies if not m.get("bot_id") and float(m["ts"]) < mention_ts]

    link = SlackChannelLink.objects.filter(workspace__slug=config.workspace_slug, channel_id=channel).first()
    project = (
        projects.filter(identifier=forced).first() if forced else (link and projects.filter(pk=link.project_id).first())
    )
    if project is None:
        return say("This channel is not linked to a Plane project; use `@Plane PROJECT-KEY` in a thread.")

    email = client.users_info(user=slack_user)["user"].get("profile", {}).get("email") or ""
    user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
    if user is None:
        return say("No Plane account matches your Slack email, so no work item was created.")

    source = SlackWorkItemSource.objects.filter(
        team_id=team_id, channel_id=channel, message_ts=message_ts, project=project
    ).first()
    allowed = ProjectMember.objects.filter(project=project, member=user, is_active=True, role__gte=MIN_ROLE).exists()
    if not allowed:
        if source and live_issue(source):
            return say("This message already has a work item in a project you cannot access.")
        return say("You do not have access to create work items in that project.")

    names = {
        uid: display_name(client, uid)
        for uid in {m["user"] for m in thread if m.get("user")} | {u for m in thread for u in user_ids(m["text"])}
    }
    title = title_from(title_text, names) or (title_from(thread[0]["text"], names) if thread else "")
    if not title:
        return say(USAGE)
    description = to_html([(names.get(m.get("user")), m["text"]) for m in thread], names)
    permalink = client.chat_getPermalink(channel=channel, message_ts=message_ts)["permalink"]
    author = names.get(thread[0].get("user")) if thread else None
    description += footer(channel_name(client, channel, link), author, permalink)

    source, _ = SlackWorkItemSource.objects.get_or_create(
        team_id=team_id, channel_id=channel, message_ts=message_ts, project=project
    )
    source = SlackWorkItemSource.objects.select_for_update().get(pk=source.pk)
    existing = live_issue(source)
    if existing:
        return say(f"This message already has a work item: {issue_key(existing)} <{issue_url(existing)}>")
    issue = create_work_item(project, user, title, description, permalink)
    source.issue, source.permalink = issue, permalink
    source.save(update_fields=["issue", "permalink", "updated_at"])

    text = f"{issue_key(issue)} {escape(issue.name)} <{issue_url(issue)}>"
    if link and link.project_id == project.id:
        after_commit(client.chat_postMessage, channel=channel, thread_ts=root, text=text)
    else:
        say(f"Created {text}")
        after_commit(client.reactions_add, channel=channel, timestamp=message_ts, name="white_check_mark")


@shared_task
def process_slack_event(event_pk: str):
    config = get_config()
    if config is None:
        return
    with transaction.atomic():
        # The row lock makes a second copy of the task wait, then find the row processed.
        row = SlackEvent.objects.select_for_update().filter(pk=event_pk, processed_at__isnull=True).first()
        if row is None:
            return
        try:
            with transaction.atomic():
                handle(config, row.payload)
            row.error = ""
        except Exception as e:
            log_exception(e)
            row.error = repr(e)
            # A failed thread sync or preview is not the user's request, so it stays silent
            if row.payload["event"]["type"] not in SILENT:
                transaction.on_commit(lambda: _tell_failed(config, row.payload["event"]))
        row.processed_at = timezone.now()
        row.save(update_fields=["error", "processed_at", "updated_at"])


def _tell_failed(config, event: dict):
    try:
        kwargs = {"thread_ts": event["thread_ts"]} if event.get("thread_ts") else {}
        channel = (event.get("item") or {}).get("channel") or event["channel"]
        WebClient(token=config.bot_token).chat_postEphemeral(channel=channel, user=event["user"], text=FAILED, **kwargs)
    except Exception as e:
        log_exception(e)


@shared_task
def requeue_unprocessed_events():
    """Re-enqueue events stored but never processed (broker down, worker killed); processing is idempotent"""
    if get_config() is None:
        return
    now = timezone.now()
    stuck = SlackEvent.objects.filter(
        processed_at__isnull=True, created_at__lt=now - REQUEUE_AFTER, created_at__gte=now - EVENT_RETENTION
    ).values_list("id", flat=True)
    for event_id in stuck:
        process_slack_event.delay(str(event_id))


@shared_task
def purge_slack_events():
    SlackEvent.all_objects.filter(created_at__lt=timezone.now() - EVENT_RETENTION).delete()
    # Outlives the catch-up's 14-day window, the only reader of old replies
    SlackPostedMessage.all_objects.filter(created_at__lt=timezone.now() - EVENT_RETENTION).delete()
