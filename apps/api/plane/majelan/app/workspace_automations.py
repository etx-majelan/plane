# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Workspace
from plane.majelan.github.automation import EVENTS
from plane.majelan.models import WorkspaceState
from plane.majelan.pages.automation import STATUSES
from plane.majelan.workspace_automations import (
    GITHUB,
    PAGES,
    workspace_value,
    automations,
    set_automations,
    set_mapping,
    validate_template_mapping,
)

MAPPINGS = {GITHUB: (EVENTS, "github_state_mapping"), PAGES: (STATUSES, "page_status_mapping")}


def settings(workspace) -> dict:
    return {
        "available": WorkspaceState.objects.filter(workspace=workspace).exists(),
        GITHUB: workspace_value(workspace.id, GITHUB),
        PAGES: workspace_value(workspace.id, PAGES),
        "automations": automations(workspace.id),
    }


def validate_automations(workspace, values) -> str | None:
    if not isinstance(values, dict):
        return "automations is an object"
    for name in ("archive_in", "close_in"):
        value = values.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 12:
            return f"{name} is a number of months from 0 to 12"
    close_state = values.get("close_state")
    if close_state is not None and not (
        isinstance(close_state, str)
        and WorkspaceState.objects.filter(workspace=workspace, id=close_state, group="cancelled").exists()
    ):
        return "close_state is a cancelled workspace state or null"
    return None


def bad_request(error: str) -> Response:
    return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceAutomationsEndpoint(BaseAPIView):
    """The state mappings and auto-archive/auto-close imposed on every project; null until the workspace sets one"""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        return Response(settings(Workspace.objects.get(slug=slug)))

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        if not WorkspaceState.objects.filter(workspace=workspace).exists():
            return bad_request("Set the workspace states first, in Workspace settings > States.")
        data = request.data if isinstance(request.data, dict) else {}
        for key, (keys, label) in MAPPINGS.items():
            if key in data:
                error = validate_template_mapping(workspace, data[key], keys, label)
                if error:
                    return bad_request(error)
        if "automations" in data:
            error = validate_automations(workspace, data["automations"])
            if error:
                return bad_request(error)
        with transaction.atomic():
            for key, (keys, _) in MAPPINGS.items():
                if key in data:
                    set_mapping(workspace, key, keys, data[key])
            if "automations" in data:
                set_automations(workspace, data["automations"])
        return Response(settings(workspace))
