# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Plane to Slack: work item activity posted in synced threads, the project's channel and personal DMs"""

import json
from functools import cached_property

from celery import shared_task
from slack_sdk import WebClient

from plane.bgtasks.notification_task import get_new_comment_mentions, get_new_mentions
from plane.db.models import Issue, IssueActivity, ProjectMember, State, StateGroup, User
from plane.majelan.slack import escape
from plane.majelan.slack.cards import button, work_item_blocks
from plane.majelan.slack.config import get_config
from plane.majelan.slack.models import (
    SlackPostedMessage,
    SlackProjectNotification,
    SlackThreadLink,
    SlackUserConnection,
)
from plane.majelan.slack.tasks import issue_key, issue_url
from plane.majelan.slack.tokens import decrypt
from plane.utils.exception_logger import log_exception

# Leaves room for the headline in Slack's 3000-character section
MAX_TEXT = 2000
CLOSED_GROUPS = {StateGroup.COMPLETED.value, StateGroup.CANCELLED.value}


def section(text: str) -> dict:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def reply_button(issue) -> dict:
    return button("Reply", action_id="reply", value=str(issue.id))


def name(user) -> str:
    return escape((user and (user.display_name or user.email)) or "Someone")


def ref(issue) -> str:
    return f"<{issue_url(issue)}|{issue_key(issue)} {escape(issue.name)}>"


def body_of(comment) -> str:
    # Escaped first: entities lengthen the text
    body = escape((comment.comment_stripped or "").strip())
    return body if len(body) <= MAX_TEXT else body[:MAX_TEXT] + "…"


class Outbound:
    """One activity batch; the bot client is built only when something is posted"""

    def __init__(self, config, issue: Issue):
        self.config, self.issue = config, issue

    @cached_property
    def bot(self) -> WebClient:
        return WebClient(token=self.config.bot_token)

    @cached_property
    def threads(self) -> list:
        return list(SlackThreadLink.objects.filter(issue=self.issue, sync=True).values_list("channel_id", "thread_ts"))

    @cached_property
    def channel(self):
        return SlackProjectNotification.objects.filter(project_id=self.issue.project_id).first()

    def connection(self, user_id, dm=False):
        rows = SlackUserConnection.objects.filter(workspace_id=self.issue.workspace_id, user_id=user_id)
        return (rows.filter(dm_notifications=True) if dm else rows.exclude(user_token_enc="")).first()

    def send(self, client, channel: str, **kwargs) -> None:
        ts = client.chat_postMessage(channel=channel, **kwargs)["ts"]
        if kwargs.get("thread_ts"):
            # Saved in autocommit right away, so the message event finds it and Thread Sync skips it
            SlackPostedMessage.objects.get_or_create(channel_id=channel, ts=ts)

    def safely(self, call, *args, **kwargs) -> None:
        try:
            call(*args, **kwargs)
        except Exception as e:
            log_exception(e)

    def thread_note(self, text: str) -> None:
        for channel, thread_ts in self.threads:
            self.safely(self.send, self.bot, channel, thread_ts=thread_ts, text=text)

    def to_channel(self, flag: str, text: str, blocks: list) -> None:
        if self.channel and getattr(self.channel, flag):
            self.safely(self.send, self.bot, self.channel.channel_id, text=text, blocks=blocks)

    def dm(self, user_id, actor, text: str, blocks: list) -> None:
        # Nobody is told about their own action
        if not user_id or (actor and str(user_id) == str(actor.id)):
            return
        # A mention may name someone outside a private project: the DM would leak the title
        member = ProjectMember.objects.filter(project_id=self.issue.project_id, member_id=user_id, is_active=True)
        connection = member.exists() and self.connection(user_id, dm=True)
        if connection:
            self.safely(self.send, self.bot, connection.slack_user_id, text=text, blocks=blocks)

    def as_author(self, actor, channel: str, thread_ts: str, text: str) -> None:
        """With the author's user token when connected, else the bot under the author's name"""
        connection = actor and self.connection(actor.id)
        if connection:
            try:
                client = WebClient(token=decrypt(connection.user_token_enc))
                return self.send(client, channel, thread_ts=thread_ts, text=text)
            except Exception as e:
                # Revoked token, or the person is not in the channel
                log_exception(e, warning=True)
        icon = getattr(actor, "avatar_url", None) or ""
        extra = {"icon_url": icon} if icon.startswith("http") else {}
        username = (actor and (actor.display_name or actor.email)) or "Plane"
        self.send(self.bot, channel, thread_ts=thread_ts, text=text, username=username, **extra)

    def mentions(self, actor, user_ids, where: str) -> None:
        text = f"{name(actor)} mentioned you in {where} of {ref(self.issue)}"
        view = button("View Work Item", action_id="view_work_item", url=issue_url(self.issue))
        blocks = [section(text), {"type": "actions", "elements": [view, reply_button(self.issue)]}]
        for user_id in user_ids:
            self.dm(user_id, actor, text, blocks)

    def created(self) -> None:
        issue, actor = self.issue, self.issue.created_by
        self.to_channel("on_created", f"{name(actor)} created {ref(issue)}", work_item_blocks(issue))
        found = get_new_mentions(json.dumps({"description_html": issue.description_html}), json.dumps({}))
        if found:
            self.mentions(actor, found, "the description")

    def comment(self, activity) -> None:
        comment, actor = activity.issue_comment, activity.actor
        # Comments imported from Slack are already there
        if comment is None or comment.deleted_at or comment.external_source == "slack":
            return
        body = body_of(comment)
        for channel, thread_ts in self.threads:
            self.safely(self.as_author, actor, channel, thread_ts, body)
        text = f"{name(actor)} commented on {ref(self.issue)}"
        blocks = [section(f"{text}\n{body}"), {"type": "actions", "elements": [reply_button(self.issue)]}]
        self.to_channel("on_comment", text, blocks)
        found = get_new_comment_mentions(comment.comment_html, None)
        if found:
            self.mentions(actor, found, "a comment")

    def state(self, activity) -> None:
        note = f"{name(activity.actor)} changed state from {escape(activity.old_value or 'None')} to " + escape(
            activity.new_value or "None"
        )
        self.thread_note(note)
        group = State.all_state_objects.filter(pk=activity.new_identifier).values_list("group", flat=True).first()
        closed = group in CLOSED_GROUPS and self.channel and self.channel.on_done_or_cancelled
        if self.channel and (self.channel.on_state_change or closed):
            text = f"{note} on {ref(self.issue)}"
            self.safely(self.send, self.bot, self.channel.channel_id, text=text, blocks=[section(text)])

    def assignees(self, activity) -> None:
        actor = activity.actor
        added = bool(activity.new_identifier)
        who = escape(activity.new_value if added else activity.old_value) or "someone"
        self.thread_note(f"{name(actor)} {'assigned' if added else 'removed'} {who}")
        text = f"You were {'assigned to' if added else 'removed from'} {ref(self.issue)} by {name(actor)}"
        self.dm(activity.new_identifier or activity.old_identifier, actor, text, [section(text)])

    def edited(self, kind: str, actor, requested: dict, current: dict) -> None:
        """Mentions an edit adds, diffed on the request: autosaves merge into one description activity"""
        if kind == "issue.activity.updated" and "description_html" in requested:
            found, where = get_new_mentions(json.dumps(requested), json.dumps(current)), "the description"
        elif kind == "comment.activity.updated" and "comment_html" in requested:
            found, where = get_new_comment_mentions(requested["comment_html"], current.get("comment_html")), "a comment"
        else:
            return
        if found:
            self.mentions(actor, found, where)


HANDLERS = {
    ("comment", "created"): Outbound.comment,
    ("state", "updated"): Outbound.state,
    ("assignees", "updated"): Outbound.assignees,
}


@shared_task
def on_activities(
    activity_ids: list[str],
    kind: str | None = None,
    issue_id: str | None = None,
    actor_id: str | None = None,
    requested_data: str | None = None,
    current_instance: str | None = None,
):
    """Queued by issue_activity after it saves the rows; the issue's own "created" row is not in that batch"""
    config = get_config()
    if config is None:
        return
    parse = lambda v: json.loads(v) if isinstance(v, str) else (v or {})  # noqa: E731
    requested, current = parse(requested_data), parse(current_instance)
    actor = User.objects.filter(pk=actor_id).first() if actor_id else None
    issues = Issue.issue_objects.filter(project__workspace__slug=config.workspace_slug).select_related(
        "project", "workspace", "created_by"
    )
    activities = IssueActivity.objects.filter(pk__in=activity_ids).select_related("actor", "issue_comment")
    by_issue = {}
    for activity in activities:
        by_issue.setdefault(str(activity.issue_id), []).append(activity)
    if issue_id:
        by_issue.setdefault(str(issue_id), [])
    for key, rows in by_issue.items():
        issue = issues.filter(pk=key).first()
        if issue is None:
            continue
        out = Outbound(config, issue)
        if key == str(issue_id) and kind == "issue.activity.created":
            out.safely(out.created)
        elif key == str(issue_id):
            out.safely(out.edited, kind, actor, requested, current)
        for activity in rows:
            handler = HANDLERS.get((activity.field, activity.verb))
            if handler:
                out.safely(handler, out, activity)
