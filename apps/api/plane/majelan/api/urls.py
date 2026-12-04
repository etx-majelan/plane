# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from .features import ProjectFeaturesEndpoint, WorkspaceFeaturesEndpoint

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
]
