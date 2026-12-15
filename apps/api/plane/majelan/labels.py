# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db.models import Q
from rest_framework.serializers import ValidationError

from plane.db.models import IssueLabel, Label, Project
from plane.db.models.state import StateGroup

LABEL_REQUIRED = "A work item needs at least one label"


def usable_labels_q(project_id):
    """Labels a work item of the project may carry: the project's own and the workspace's (project NULL)."""
    # A subquery: a join on the workspace's projects would return each label once per project
    workspace = Project.objects.filter(pk=project_id).values("workspace_id")
    return Q(project_id=project_id) | Q(project__isnull=True, workspace_id__in=workspace)


def usable_labels(project_id):
    return Label.objects.filter(usable_labels_q(project_id))


def fallback_label(project, name):
    """The label automatic creators put on an item given none: the project's, else the workspace's (created)."""
    label = Label.objects.filter(project=project, name__iexact=name).first()
    if label is None:
        label, _ = Label.objects.get_or_create(workspace_id=project.workspace_id, project=None, name=name)
    return label


def check_has_label(field, label_ids, sent, instance=None, state=None, is_draft=False, allow_triage=False):
    """Called by upstream issue serializers after their label filter: intake requests and drafts are exempt."""
    if allow_triage or is_draft or (instance is not None and instance.is_draft):
        return
    state = state or (instance.state if instance is not None else None)
    if state is not None and state.group == StateGroup.TRIAGE:
        return
    if sent:
        has_label = bool(label_ids)
    else:
        has_label = instance is not None and IssueLabel.objects.filter(issue_id=instance.id).exists()
    if not has_label:
        raise ValidationError({field: [LABEL_REQUIRED]})
