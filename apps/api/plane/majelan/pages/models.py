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
        CHANGES_REQUESTED = "changes_requested"
        APPROVED = "approved"
        REJECTED = "rejected"

    page = models.OneToOneField("db.Page", related_name="majelan_status", on_delete=models.CASCADE)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.DRAFT)
    ready_by = models.ForeignKey(
        "db.User", related_name="majelan_pages_ready", null=True, blank=True, on_delete=models.SET_NULL
    )
    ready_at = models.DateTimeField(null=True, blank=True)
    forced_by = models.ForeignKey(
        "db.User", related_name="majelan_pages_forced", null=True, blank=True, on_delete=models.SET_NULL
    )
    forced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "majelan_page_statuses"


class PageReviewer(BaseModel):
    class State(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        CHANGES_REQUESTED = "changes_requested"

    page = models.ForeignKey("db.Page", related_name="majelan_reviewers", on_delete=models.CASCADE)
    reviewer = models.ForeignKey("db.User", related_name="majelan_page_reviews", on_delete=models.CASCADE)
    state = models.CharField(max_length=24, choices=State.choices, default=State.PENDING)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "majelan_page_reviewers"
        constraints = [
            models.UniqueConstraint(
                fields=["page", "reviewer"],
                condition=models.Q(deleted_at__isnull=True),
                name="majelan_page_reviewer_unique",
            )
        ]


class PageStatusSettings(BaseModel):
    project = models.OneToOneField("db.Project", related_name="majelan_page_status_settings", on_delete=models.CASCADE)
    # page status -> state id, or None for no change
    state_mapping = models.JSONField(default=dict)

    class Meta:
        db_table = "majelan_page_status_settings"


class PageCommentThread(BaseModel):
    """An inline comment thread anchored to a quoted span of a page"""

    page = models.ForeignKey("db.Page", related_name="majelan_comment_threads", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_comment_threads", on_delete=models.CASCADE)
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_comment_threads", on_delete=models.CASCADE)
    quote = models.TextField(blank=True, default="")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        "db.User", related_name="majelan_resolved_comment_threads", null=True, blank=True, on_delete=models.SET_NULL
    )

    @property
    def is_open(self):
        return self.resolved_at is None

    class Meta:
        db_table = "majelan_page_comment_threads"
        indexes = [models.Index(fields=["page", "deleted_at"], name="majelan_thread_page_deleted")]


class PageComment(BaseModel):
    thread = models.ForeignKey(PageCommentThread, related_name="comments", on_delete=models.CASCADE)
    comment_html = models.TextField(blank=True, default="")
    comment_stripped = models.TextField(blank=True, default="")
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "majelan_page_comments"


class PageCategory(BaseModel):
    """A category of a project's pages (INFRA-130): a list of its own, not parent pages"""

    project = models.ForeignKey("db.Project", related_name="majelan_page_categories", on_delete=models.CASCADE)
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_page_categories", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "majelan_page_categories"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"],
                condition=models.Q(deleted_at__isnull=True),
                name="majelan_page_category_unique_name",
            )
        ]


class PageCategoryPage(BaseModel):
    """The category of a page; a page without a row has none"""

    page = models.ForeignKey("db.Page", related_name="majelan_category_links", on_delete=models.CASCADE)
    category = models.ForeignKey(PageCategory, related_name="page_links", on_delete=models.CASCADE)

    class Meta:
        db_table = "majelan_page_category_pages"
        constraints = [
            models.UniqueConstraint(
                fields=["page"],
                condition=models.Q(deleted_at__isnull=True),
                name="majelan_page_category_page_unique",
            )
        ]
