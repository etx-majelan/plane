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
