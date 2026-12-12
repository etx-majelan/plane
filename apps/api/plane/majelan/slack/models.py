# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import models
from django.db.models import Q

from plane.db.models.base import BaseModel


class SlackChannelLink(BaseModel):
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_slack_channels", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_slack_channels", on_delete=models.CASCADE)
    channel_id = models.CharField(max_length=32)
    channel_name = models.CharField(max_length=255)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "channel_id"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_slack_channel_unique",
            )
        ]
        db_table = "majelan_slack_channel_links"


class SlackEvent(BaseModel):
    """An Events API delivery, keyed by its event_id; created_at is the reception time"""

    event_id = models.CharField(max_length=64, unique=True)
    type = models.CharField(max_length=32)
    payload = models.JSONField()
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "majelan_slack_events"


class SlackWorkItemSource(BaseModel):
    team_id = models.CharField(max_length=32)
    channel_id = models.CharField(max_length=32)
    message_ts = models.CharField(max_length=32)
    project = models.ForeignKey("db.Project", related_name="majelan_slack_sources", on_delete=models.CASCADE)
    issue = models.ForeignKey(
        "db.Issue", related_name="majelan_slack_sources", on_delete=models.SET_NULL, null=True, blank=True
    )
    permalink = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team_id", "channel_id", "message_ts", "project"], name="majelan_slack_source_unique"
            )
        ]
        db_table = "majelan_slack_work_item_sources"


class SlackInstallation(BaseModel):
    """The bot installed by OAuth in a Slack team, for one Plane workspace"""

    workspace = models.ForeignKey("db.Workspace", related_name="majelan_slack_installations", on_delete=models.CASCADE)
    team_id = models.CharField(max_length=32)
    team_name = models.CharField(max_length=255, blank=True)
    bot_user_id = models.CharField(max_length=32, blank=True)
    bot_token_enc = models.TextField()
    installed_by = models.ForeignKey(
        "db.User", related_name="majelan_slack_installations", on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_slack_installation_unique",
            )
        ]
        db_table = "majelan_slack_installations"


class SlackUserConnection(BaseModel):
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_slack_connections", on_delete=models.CASCADE)
    user = models.ForeignKey("db.User", related_name="majelan_slack_connections", on_delete=models.CASCADE)
    slack_user_id = models.CharField(max_length=32)
    user_token_enc = models.TextField(blank=True)
    dm_notifications = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_slack_connection_unique",
            )
        ]
        db_table = "majelan_slack_user_connections"


class SlackThreadLink(BaseModel):
    issue = models.ForeignKey("db.Issue", related_name="majelan_slack_threads", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_slack_threads", on_delete=models.CASCADE)
    team_id = models.CharField(max_length=32)
    channel_id = models.CharField(max_length=32)
    thread_ts = models.CharField(max_length=32)
    sync = models.BooleanField(default=True)
    last_synced_ts = models.CharField(max_length=32, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "channel_id", "thread_ts"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_slack_thread_link_unique",
            )
        ]
        db_table = "majelan_slack_thread_links"


class SlackProjectNotification(BaseModel):
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_slack_notifications", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_slack_notifications", on_delete=models.CASCADE)
    channel_id = models.CharField(max_length=32)
    channel_name = models.CharField(max_length=255)
    on_created = models.BooleanField(default=True)
    on_state_change = models.BooleanField(default=True)
    on_comment = models.BooleanField(default=True)
    on_done_or_cancelled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_slack_notification_unique",
            )
        ]
        db_table = "majelan_slack_project_notifications"


class SlackPostedMessage(BaseModel):
    """A message Plane posted in a thread, so Thread Sync never imports it back (user-token posts carry no bot_id)"""

    channel_id = models.CharField(max_length=32)
    ts = models.CharField(max_length=32)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["channel_id", "ts"], name="majelan_slack_posted_unique")]
        db_table = "majelan_slack_posted_messages"
