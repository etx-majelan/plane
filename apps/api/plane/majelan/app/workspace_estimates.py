# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Workspace
from plane.majelan.workspace_estimates import set_estimate, validate, workspace_estimate


class WorkspaceEstimateEndpoint(BaseAPIView):
    """The estimate system and points imposed on every project; null until the workspace sets one"""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        return Response({"estimate": workspace_estimate(Workspace.objects.get(slug=slug).id)})

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        value = request.data.get("estimate") if isinstance(request.data, dict) else None
        error = validate(workspace.id, value)
        if error:
            return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            return Response({"estimate": set_estimate(workspace, value)})
