# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, Project, ProjectMember
from plane.majelan.move import key, move_issue


class IssueMoveEndpoint(BaseAPIView):
    """Moves a work item to another project; its old key stays an alias (INFRA-133)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, issue_id):
        issue = Issue.objects.select_related("project", "state", "type").get(
            pk=issue_id, project_id=project_id, workspace__slug=slug
        )
        target = Project.objects.filter(pk=request.data.get("project_id"), workspace__slug=slug).first()
        if (
            target is None
            or not ProjectMember.objects.filter(
                project=target, member=request.user, is_active=True, role__gte=ROLE.MEMBER.value
            ).exists()
        ):
            return Response({"error": "You must be a member of the target project"}, status=status.HTTP_400_BAD_REQUEST)
        old_key = key(issue)
        move_issue(issue, target, request.user)
        return Response({"id": str(issue.id), "project_id": str(target.id), "key": key(issue), "old_key": old_key})
