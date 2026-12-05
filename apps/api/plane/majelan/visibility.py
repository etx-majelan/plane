# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.api.views.issue import visible_issue_q
from plane.db.models import Issue, Project, ProjectMember


def visible_projects(user, workspace_slug):
    # Membership only, as ProjectEntityPermission: public projects not joined are excluded.
    return Project.objects.filter(
        workspace__slug=workspace_slug,
        id__in=ProjectMember.objects.filter(member=user, is_active=True).values("project_id"),
    )


def visible_issues(user, workspace_slug):
    return Issue.issue_objects.filter(project__in=visible_projects(user, workspace_slug)).filter(visible_issue_q(user))
