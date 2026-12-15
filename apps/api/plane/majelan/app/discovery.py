# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue
from plane.majelan.discovery import status, turn_off, turn_on
from plane.majelan import epic_month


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


class EpicTargetMonthEndpoint(EpicDiscoveryEndpoint):
    """The epic's target month (INFRA-127), with the quarter and the monthly cycle it falls in"""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id, issue_id):
        return Response(epic_month.status(self.epic(slug, project_id, issue_id)))

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, issue_id):
        month = request.data.get("month")
        if month is not None and not epic_month.is_month(month):
            return Response({"month": "Expected YYYY-MM or null"}, status=400)
        return Response(epic_month.set_month(self.epic(slug, project_id, issue_id), month))
