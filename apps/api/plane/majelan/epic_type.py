# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction
from django.db.models import Q
from rest_framework.serializers import ValidationError

from plane.db.models import Issue, IssueActivity, IssueType, Project
from plane.db.models.issue_type import ProjectIssueType

EPIC_TYPE_NAME = "Epic"
NOT_EPIC = Q(type__isnull=True) | Q(type__is_epic=False)
EPIC_PARENT_ERROR = {"error": "An epic cannot be the parent of an epic"}


def get_epic_type(project):
    # The soft-deletion manager filters IssueType only, so the link's deleted_at is checked here.
    return IssueType.objects.filter(
        is_epic=True, project_issue_types__project=project, project_issue_types__deleted_at__isnull=True
    ).first()


def ensure_epic_type(project):
    with transaction.atomic():
        # Row lock on the project: two concurrent enables must not create two Epic types.
        Project.objects.select_for_update().filter(pk=project.pk).first()
        epic_type = get_epic_type(project)
        if epic_type is None:
            epic_type = IssueType.objects.create(workspace=project.workspace, name=EPIC_TYPE_NAME, is_epic=True)
            ProjectIssueType.objects.create(project=project, workspace=project.workspace, issue_type=epic_type, level=1)
        if not project.is_issue_type_enabled:
            project.is_issue_type_enabled = True
            project.save(update_fields=["is_issue_type_enabled"])
    return epic_type


def epic_queryset(project):
    # Issue.objects, not issue_objects: archived and draft epics still block disabling.
    return Issue.objects.filter(project=project, type__is_epic=True)


def disable_epics(project):
    """Unlink and soft-delete the Epic type; refused (False) while the project has epics."""
    epic_type = get_epic_type(project)
    if epic_type is None:
        return True
    if epic_queryset(project).exists():
        return False
    # Queryset deletes: a plain soft delete, without the related-objects celery task.
    ProjectIssueType.objects.filter(project=project, issue_type=epic_type).delete()
    IssueType.objects.filter(id=epic_type.id).delete()
    return True


def has_epic_parent(data):
    # IssueCreateSerializer writes the parent from either key.
    parents = [data[key] for key in ("parent_id", "parent") if data.get(key)]
    return Issue.objects.filter(pk__in=parents, type__is_epic=True).exists()


def check_issue_update(instance, attrs, data):
    """Called by upstream IssueCreateSerializer.validate: an update keeps the type and the epic parent rule."""
    if instance is None:
        return
    if "type" in attrs and getattr(attrs["type"], "pk", None) != instance.type_id:
        raise ValidationError({"type": "Switch the type with PATCH issues/<id>/type/"})
    if instance.type_id and instance.type.is_epic and has_epic_parent(data):
        raise ValidationError(EPIC_PARENT_ERROR)


def track_type(requested_data, current_instance, issue_id, project_id, workspace_id, actor_id, issue_activities, epoch):
    """Upstream activity tracker for type_id."""
    # Only callers that report the old type_id are tracked; app issue serializers leave it out.
    if "type_id" not in current_instance:
        return
    old_id, new_id = (
        str(value) if value else None for value in (current_instance["type_id"], requested_data.get("type_id"))
    )
    if old_id == new_id:
        return
    # all_objects: a type unlinked since keeps its name in the history.
    names = {
        str(pk): name for pk, name in IssueType.all_objects.filter(pk__in=[old_id, new_id]).values_list("id", "name")
    }
    issue_activities.append(
        IssueActivity(
            issue_id=issue_id,
            actor_id=actor_id,
            verb="updated",
            old_value=names.get(old_id),
            new_value=names.get(new_id),
            field="type",
            project_id=project_id,
            workspace_id=workspace_id,
            comment="updated the type to",
            old_identifier=old_id,
            new_identifier=new_id,
            epoch=epoch,
        )
    )
