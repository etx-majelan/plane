# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

from django.core.serializers.json import DjangoJSONEncoder
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue
from plane.majelan.api.epics import track
from plane.majelan.epic_type import EPIC_PARENT_ERROR, get_epic_type, has_epic_parent


class IssueTypeEndpoint(BaseAPIView):
    """Turns a work item into an epic and back: the only route that changes an item's type."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def patch(self, request, slug, project_id, issue_id):
        is_epic = request.data.get("is_epic") if isinstance(request.data, dict) else None
        if not isinstance(is_epic, bool):
            return Response({"error": "is_epic must be true or false"}, status=status.HTTP_400_BAD_REQUEST)
        issue = Issue.objects.select_related("type", "project").get(
            pk=issue_id, project_id=project_id, workspace__slug=slug
        )
        if is_epic != bool(issue.type and issue.type.is_epic):
            new_type = None
            if is_epic:
                new_type = get_epic_type(issue.project)
                if new_type is None:
                    return Response(
                        {"error": "Epics are disabled for this project"}, status=status.HTTP_400_BAD_REQUEST
                    )
                if (
                    has_epic_parent({"parent": issue.parent_id})
                    or Issue.objects.filter(parent=issue, type__is_epic=True).exists()
                ):
                    return Response(EPIC_PARENT_ERROR, status=status.HTTP_400_BAD_REQUEST)
            current_instance = json.dumps({"type_id": issue.type_id}, cls=DjangoJSONEncoder)
            issue.type = new_type
            issue.save()
            track(
                request, slug, project_id, issue.id, {"type_id": issue.type_id and str(issue.type_id)}, current_instance
            )
        return Response({"id": str(issue.id), "type_id": issue.type_id and str(issue.type_id), "is_epic": is_epic})
