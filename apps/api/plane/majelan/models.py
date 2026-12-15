# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from plane.db.models.base import BaseModel


class InitiativeState(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PLANNED = "PLANNED", "Planned"
    ACTIVE = "ACTIVE", "Active"
    COMPLETED = "COMPLETED", "Completed"
    CLOSED = "CLOSED", "Closed"


class Initiative(BaseModel):
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_initiatives", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    description = models.JSONField(default=dict)
    description_html = models.TextField(default="<p></p>")
    description_stripped = models.TextField(null=True, blank=True)
    description_binary = models.BinaryField(null=True)
    logo_props = models.JSONField(default=dict)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    state = models.CharField(max_length=20, choices=InitiativeState.choices, default=InitiativeState.DRAFT)
    lead = models.ForeignKey(
        "db.User", related_name="majelan_led_initiatives", on_delete=models.SET_NULL, null=True, blank=True
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.FloatField(default=65535)
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__isnull=True) | Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="majelan_initiative_end_date_after_start_date",
            ),
            models.UniqueConstraint(
                fields=["workspace", "external_source", "external_id"],
                condition=Q(external_id__isnull=False, deleted_at__isnull=True),
                name="majelan_initiative_unique_external_id_when_deleted_at_null",
            ),
        ]
        verbose_name = "Initiative"
        verbose_name_plural = "Initiatives"
        db_table = "majelan_initiatives"
        ordering = ("-created_at",)

    def __str__(self):
        return self.name


class InitiativeProject(BaseModel):
    initiative = models.ForeignKey(Initiative, related_name="initiative_projects", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_initiative_projects", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "project"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_initiative_project_unique_when_deleted_at_null",
            )
        ]
        db_table = "majelan_initiative_projects"
        ordering = ("-created_at",)


class InitiativeWorkItem(BaseModel):
    initiative = models.ForeignKey(Initiative, related_name="initiative_work_items", on_delete=models.CASCADE)
    issue = models.ForeignKey("db.Issue", related_name="majelan_initiative_work_items", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "issue"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_initiative_work_item_unique_when_deleted_at_null",
            )
        ]
        db_table = "majelan_initiative_work_items"
        ordering = ("-created_at",)


class InitiativeLabel(BaseModel):
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_initiative_labels", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=255, blank=True)
    sort_order = models.FloatField(default=65535)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_initiative_label_unique_name_when_deleted_at_null",
            )
        ]
        db_table = "majelan_initiative_labels"
        ordering = ("sort_order",)

    def __str__(self):
        return self.name


class InitiativeLabelAssociation(BaseModel):
    initiative = models.ForeignKey(Initiative, related_name="label_associations", on_delete=models.CASCADE)
    label = models.ForeignKey(InitiativeLabel, related_name="initiative_associations", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "label"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_initiative_label_assoc_unique_when_deleted_at_null",
            )
        ]
        db_table = "majelan_initiative_label_associations"
        ordering = ("-created_at",)


class WorkspaceProjectLabel(BaseModel):
    """The word the web app shows instead of "project" in a workspace (INFRA-134); no row means Projects."""

    workspace = models.OneToOneField("db.Workspace", related_name="majelan_project_label", on_delete=models.CASCADE)
    # {"en": {"one": "Product", "other": "Products"}, "fr": {...}}; a missing language keeps its default word
    label = models.JSONField(default=dict)

    class Meta:
        db_table = "majelan_workspace_project_labels"


class ForkSetting(BaseModel):
    """A fork setting or toggle stored as JSON per scope and key; read and write it with plane.majelan.fork_settings"""

    # Scope: workspace alone, a project of it, or a work item (project left null)
    workspace = models.ForeignKey("db.Workspace", related_name="majelan_fork_settings", on_delete=models.CASCADE)
    project = models.ForeignKey(
        "db.Project", related_name="majelan_fork_settings", on_delete=models.CASCADE, null=True, blank=True
    )
    issue = models.ForeignKey(
        "db.Issue", related_name="majelan_fork_settings", on_delete=models.CASCADE, null=True, blank=True
    )
    key = models.CharField(max_length=100)
    value = models.JSONField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(project__isnull=True) | Q(issue__isnull=True),
                name="majelan_fork_setting_one_scope",
            ),
            models.UniqueConstraint(
                fields=["workspace", "key"],
                condition=Q(project__isnull=True, issue__isnull=True, deleted_at__isnull=True),
                name="majelan_fork_setting_unique_workspace_key",
            ),
            models.UniqueConstraint(
                fields=["project", "key"],
                condition=Q(project__isnull=False, deleted_at__isnull=True),
                name="majelan_fork_setting_unique_project_key",
            ),
            models.UniqueConstraint(
                fields=["issue", "key"],
                condition=Q(issue__isnull=False, deleted_at__isnull=True),
                name="majelan_fork_setting_unique_issue_key",
            ),
        ]
        db_table = "majelan_fork_settings"


class WorkspaceState(BaseModel):
    """A state of the workspace template (INFRA-125): every project holds a linked copy, kept in sync"""

    workspace = models.ForeignKey("db.Workspace", related_name="majelan_states", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=255)
    group = models.CharField(max_length=20)  # a db.StateGroup value other than triage
    sequence = models.FloatField(default=65535)
    default = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "workspace",
                condition=Q(deleted_at__isnull=True),
                name="majelan_workspace_state_unique_name",
            )
        ]
        db_table = "majelan_workspace_states"
        ordering = ("sequence",)


class ProjectStateLink(BaseModel):
    """Ties a project's State row to its template state; (template, project) resolves a template state per project"""

    template = models.ForeignKey(WorkspaceState, related_name="links", on_delete=models.CASCADE)
    project = models.ForeignKey("db.Project", related_name="majelan_state_links", on_delete=models.CASCADE)
    state = models.OneToOneField("db.State", related_name="majelan_template_link", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["template", "project"],
                condition=Q(deleted_at__isnull=True),
                name="majelan_project_state_link_unique_template_project",
            )
        ]
        db_table = "majelan_project_state_links"


# Registers the GitHub integration, page status and Slack models under this app.
from plane.majelan.github.models import *  # noqa: E402, F401, F403
from plane.majelan.pages.models import *  # noqa: E402, F401, F403
from plane.majelan.slack.models import *  # noqa: E402, F401, F403
