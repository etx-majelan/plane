# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue
from plane.majelan.discovery import status, turn_off, turn_on


class EpicDiscoveryEndpoint(BaseAPIView):
    """The epic's tech discovery toggle (INFRA-132): on files one Discovery item with an agent-drafted page"""

    def epic(self, slug, project_id, issue_id):
        return Issue.objects.get(pk=issue_id, project_id=project_id, workspace__slug=slug, type__is_epic=True)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id, issue_id):
        return Response(status(self.epic(slug, project_id, issue_id)))

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, issue_id):
        epic = self.epic(slug, project_id, issue_id)
        return Response(turn_on(epic, request.user) if request.data.get("enabled") else turn_off(epic))
