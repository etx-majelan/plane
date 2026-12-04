# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.api.views.base import BaseAPIView
from plane.app.permissions import ROLE, ProjectEntityPermission, allow_permission
from plane.db.models import Project
from plane.majelan.epic_type import disable_epics, ensure_epic_type, get_epic_type

# What this server offers, fixed: the SDK reads these flags to decide which calls to make.
WORKSPACE_FEATURES = {
    "project_grouping": False,
    "initiatives": True,
    "teams": False,
    "customers": False,
    "wiki": False,
    "pi": False,
    "work_item_types": False,
    "releases": False,
    "states_owned_by_workspace": False,
}

# Project feature flag -> Project field
PROJECT_FEATURE_FIELDS = {
    "work_item_types": "is_issue_type_enabled",
    "modules": "module_view",
    "cycles": "cycle_view",
    "views": "issue_views_view",
    "pages": "page_view",
    "intakes": "intake_view",
}

BODY_ERROR = {"error": "Request body must be a JSON object."}


class WorkspaceFeaturesEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        return Response(WORKSPACE_FEATURES, status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug):
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        for key, value in request.data.items():
            # Identity, not equality: 1 == True and an unknown key would match None.
            if key not in WORKSPACE_FEATURES or value is not WORKSPACE_FEATURES[key]:
                return Response(
                    {"error": f"{key} cannot be changed on this server"}, status=status.HTTP_400_BAD_REQUEST
                )
        return Response(WORKSPACE_FEATURES, status=status.HTTP_200_OK)


class ProjectFeaturesEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]

    def features(self, project):
        data = {flag: getattr(project, field) for flag, field in PROJECT_FEATURE_FIELDS.items()}
        data["epics"] = get_epic_type(project) is not None
        return data

    def get(self, request, slug, project_id):
        project = Project.objects.get(workspace__slug=slug, pk=project_id)
        return Response(self.features(project), status=status.HTTP_200_OK)

    # Project settings are admin-only upstream (ProjectBasePermission).
    @allow_permission([ROLE.ADMIN])
    def patch(self, request, slug, project_id):
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        for key in [*PROJECT_FEATURE_FIELDS, "epics"]:
            if key in request.data and not isinstance(request.data[key], bool):
                return Response({"error": f"{key} must be true or false"}, status=status.HTTP_400_BAD_REQUEST)
        project = Project.objects.get(workspace__slug=slug, pk=project_id)
        epics_on = request.data.get("epics", get_epic_type(project) is not None)
        if "work_item_types" in request.data and not request.data["work_item_types"] and epics_on:
            return Response(
                {"error": "Turn epics off before turning work item types off"}, status=status.HTTP_400_BAD_REQUEST
            )
        # Refuse before touching anything else, so a refused request changes nothing.
        if "epics" in request.data and not request.data["epics"] and not disable_epics(project):
            return Response(
                {"error": "Convert or delete this project's epics before turning epics off"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        changed = {
            field: request.data[flag] for flag, field in PROJECT_FEATURE_FIELDS.items() if flag in request.data
        }
        if changed:
            for field, value in changed.items():
                setattr(project, field, value)
            project.save(update_fields=list(changed))
        # After the plain flags, so enabling epics keeps work item types on.
        if request.data.get("epics"):
            ensure_epic_type(project)
        return Response(self.features(project), status=status.HTTP_200_OK)
