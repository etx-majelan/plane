# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import connection, transaction
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework.serializers import ValidationError

from plane.db.models import (
    CycleIssue,
    IntakeIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueLabel,
    IssueSequence,
    Label,
    ModuleIssue,
    Notification,
    ProjectMember,
    State,
    UserRecentVisit,
)
from plane.majelan.epic_type import get_epic_type
from plane.majelan.labels import LABEL_REQUIRED
from plane.utils.uuid import convert_uuid_to_integer

# Rows tied to the work item through a foreign key named "issue" follow it, except: the old sequence row stays in
# the old project (it reserves the number and is the old key's alias), cycles and modules belong to the old project.
STAYS = (Issue, IssueSequence)
DROPPED = (CycleIssue, ModuleIssue)


def key(issue):
    return f"{issue.project.identifier}-{issue.sequence_id}"


def target_state(issue, target):
    states = State.objects.filter(~Q(is_triage=True), project=target)
    return (
        (states.filter(name__iexact=issue.state.name).first() if issue.state_id else None)
        or states.filter(default=True).first()
        or states.first()
    )


def target_labels(issue, target):
    """Workspace labels stay, project labels map to the target's label of the same name, the others are dropped."""
    kept = []
    for label in Label.objects.filter(label_issue__issue=issue, label_issue__deleted_at__isnull=True).distinct():
        if label.project_id is None:
            kept.append(label)
            continue
        same_name = Label.objects.filter(project=target, name__iexact=label.name).first()
        if same_name is not None:
            kept.append(same_name)
    return kept


def move_issue(issue, target, actor):
    """Moves a work item to another project of its workspace; its old key keeps resolving to it (INFRA-133)."""
    source = issue.project
    if target.id == source.id:
        raise ValidationError({"project_id": ["The work item is already in this project"]})
    if target.workspace_id != source.workspace_id or target.archived_at is not None:
        raise ValidationError({"project_id": ["Pick an active project of the same workspace"]})
    # Sub-work item lists are scoped to the parent's project, so a cross-project link would hide the item there.
    if issue.parent_id or Issue.objects.filter(parent=issue).exists():
        raise ValidationError({"project_id": ["Remove the parent and sub-work item links first"]})
    if IntakeIssue.objects.filter(issue=issue, status__in=[-2, 0]).exists():
        raise ValidationError({"project_id": ["Accept or decline the intake request first"]})
    new_type = None
    if issue.type_id and issue.type.is_epic:
        new_type = get_epic_type(target)
        if new_type is None:
            raise ValidationError({"project_id": ["Epics are disabled in the target project"]})
    labels = target_labels(issue, target)
    if not labels:
        raise ValidationError({"label_ids": [LABEL_REQUIRED + " of the target project or of the workspace"]})
    old_key = key(issue)

    with transaction.atomic():
        # Same lock as Issue.save, so a concurrent create in the target cannot take the same number.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [convert_uuid_to_integer(target.id)])
        last = IssueSequence.objects.filter(project=target).aggregate(largest=Max("sequence"))["largest"]

        for rel in Issue._meta.related_objects:
            model = rel.related_model
            if rel.field.name != "issue" or model in STAYS or not hasattr(model, "project_id"):
                continue
            rows = model._base_manager.filter(issue=issue)
            if model in DROPPED:
                rows.delete()
            else:
                rows.update(project=target)
        IssueLabel._base_manager.filter(issue=issue).delete()
        IssueLabel.objects.bulk_create(
            [IssueLabel(issue=issue, label=label, project=target, workspace_id=target.workspace_id) for label in labels]
        )
        members = ProjectMember.objects.filter(project=target, is_active=True, role__gte=15).values("member_id")
        IssueAssignee._base_manager.filter(issue=issue).exclude(assignee_id__in=members).delete()
        Notification.objects.filter(entity_identifier=issue.id).update(project=target)
        UserRecentVisit.objects.filter(entity_identifier=issue.id).update(project=target)

        issue.project = target
        issue.sequence_id = (last or 0) + 1
        issue.state = target_state(issue, target)
        issue.type = new_type
        issue.estimate_point = None
        issue.save()
        IssueSequence.objects.create(issue=issue, sequence=issue.sequence_id, project=target)
        IssueActivity.objects.create(
            issue=issue,
            project=target,
            workspace_id=target.workspace_id,
            actor=actor,
            verb="updated",
            field="project",
            old_value=old_key,
            new_value=key(issue),
            comment=f"moved the work item from {old_key}",
            old_identifier=source.id,
            new_identifier=target.id,
            epoch=timezone.now().timestamp(),
        )
    return issue
