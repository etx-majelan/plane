# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction

from plane.db.models import Issue, IssueType, Project
from plane.db.models.issue_type import ProjectIssueType

EPIC_TYPE_NAME = "Epic"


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
            ProjectIssueType.objects.create(
                project=project, workspace=project.workspace, issue_type=epic_type, level=1
            )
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
