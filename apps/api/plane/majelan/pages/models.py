# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import models

from plane.db.models.base import BaseModel


class PageStatus(BaseModel):
    """A page's review status, written on its first change; a page without a row is a draft"""

    class Status(models.TextChoices):
        DRAFT = "draft"
        IN_REVIEW = "in_review"
        APPROVED = "approved"
        REJECTED = "rejected"

    page = models.OneToOneField("db.Page", related_name="majelan_status", on_delete=models.CASCADE)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        db_table = "majelan_page_statuses"


class PageStatusSettings(BaseModel):
    project = models.OneToOneField(
        "db.Project", related_name="majelan_page_status_settings", on_delete=models.CASCADE
    )
    # page status -> state id, or None for no change
    state_mapping = models.JSONField(default=dict)

    class Meta:
        db_table = "majelan_page_status_settings"
