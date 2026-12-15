# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from .epics import EpicDetailEndpoint, EpicIssuesEndpoint, EpicListCreateEndpoint
from .features import ProjectFeaturesEndpoint, WorkspaceFeaturesEndpoint
from .initiative_labels import (
    InitiativeLabelDetailEndpoint,
    InitiativeLabelListCreateEndpoint,
    InitiativeLabelsEndpoint,
)
from .initiative_links import InitiativeProjectsEndpoint, InitiativeWorkItemsEndpoint
from .initiatives import InitiativeDetailEndpoint, InitiativeListCreateEndpoint
from .pages import PageArchiveEndpoint, PageDetailEndpoint, PageListCreateEndpoint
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
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/",
        EpicListCreateEndpoint.as_view(http_method_names=["get", "post"]),
        name="project-epics",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/<uuid:epic_id>/",
        EpicDetailEndpoint.as_view(http_method_names=["get", "patch", "delete"]),
        name="project-epic-detail",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/<uuid:epic_id>/issues/",
        EpicIssuesEndpoint.as_view(http_method_names=["get", "post"]),
        name="project-epic-issues",
    ),
    path(
        "workspaces/<str:slug>/initiatives/",
        InitiativeListCreateEndpoint.as_view(http_method_names=["get", "post"]),
        name="initiatives",
    ),
    path(
        "workspaces/<str:slug>/initiatives/labels/",
        InitiativeLabelListCreateEndpoint.as_view(http_method_names=["get", "post"]),
        name="initiative-labels",
    ),
    path(
        "workspaces/<str:slug>/initiatives/labels/<uuid:label_id>/",
        InitiativeLabelDetailEndpoint.as_view(http_method_names=["get", "patch", "delete"]),
        name="initiative-label-detail",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:initiative_id>/",
        InitiativeDetailEndpoint.as_view(http_method_names=["get", "patch", "delete"]),
        name="initiative-detail",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:initiative_id>/projects/",
        InitiativeProjectsEndpoint.as_view(http_method_names=["get", "post", "delete"]),
        name="initiative-projects",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:initiative_id>/work-items/",
        InitiativeWorkItemsEndpoint.as_view(http_method_names=["get", "post", "delete"]),
        name="initiative-work-items",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:initiative_id>/epics/",
        InitiativeWorkItemsEndpoint.as_view(
            http_method_names=["get", "post", "delete"], body_key="epic_ids", epics_only=True
        ),
        name="initiative-epics",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:initiative_id>/labels/",
        InitiativeLabelsEndpoint.as_view(http_method_names=["get", "post", "delete"]),
        name="initiative-label-links",
    ),
]

# The same pages at workspace and at project scope
for scope, name in (("", "workspace"), ("projects/<uuid:project_id>/", "project")):
    prefix = f"workspaces/<str:slug>/{scope}pages/"
    urlpatterns += [
        path(prefix, PageListCreateEndpoint.as_view(http_method_names=["get", "post"]), name=f"{name}-pages"),
        path(
            f"{prefix}<uuid:page_id>/",
            PageDetailEndpoint.as_view(http_method_names=["get", "put", "delete"]),
            name=f"{name}-page-detail",
        ),
        path(
            f"{prefix}<uuid:page_id>/archive/",
            PageArchiveEndpoint.as_view(http_method_names=["post", "delete"]),
            name=f"{name}-page-archive",
        ),
    ]
