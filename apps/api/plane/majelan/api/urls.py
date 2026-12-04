# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from .features import ProjectFeaturesEndpoint, WorkspaceFeaturesEndpoint
from .work_item_types import WorkItemTypeDetailEndpoint, WorkItemTypeListCreateEndpoint

urlpatterns = [
    path(
        "workspaces/<str:slug>/features/",
        WorkspaceFeaturesEndpoint.as_view(http_method_names=["get", "patch"]),
        name="workspace-features",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/features/",
        ProjectFeaturesEndpoint.as_view(http_method_names=["get", "patch"]),
        name="project-features",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-item-types/",
        WorkItemTypeListCreateEndpoint.as_view(http_method_names=["get", "post"]),
        name="project-work-item-types",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-item-types/<uuid:type_id>/",
        WorkItemTypeDetailEndpoint.as_view(http_method_names=["get", "patch", "delete"]),
        name="project-work-item-type-detail",
    ),
]
