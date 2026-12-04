# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.majelan.api.urls import urlpatterns as v1_urlpatterns

from .session import SessionMixin

# v1 route name -> (session route, or None to keep the v1 one; as_view overrides)
SESSION_ROUTES = {
    "workspace-features": (None, {}),
    "project-features": (None, {}),
    "project-epics": (
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics-progress/",
        {"http_method_names": ["get"]},
    ),
    "initiatives": (None, {}),
    "initiative-labels": (None, {}),
    "initiative-label-detail": (None, {}),
    "initiative-detail": (None, {}),
    "initiative-projects": (None, {}),
    "initiative-work-items": (None, {}),
    "initiative-epics": (None, {}),
    "initiative-label-links": (None, {}),
}


def session_route(pattern):
    route, overrides = SESSION_ROUTES[pattern.name]
    view = pattern.callback
    session_class = type(f"Session{view.view_class.__name__}", (SessionMixin, view.view_class), {})
    return path(
        route or str(pattern.pattern),
        session_class.as_view(**{**view.view_initkwargs, **overrides}),
        name=f"session-{pattern.name}",
    )


urlpatterns = [session_route(p) for p in v1_urlpatterns if p.name in SESSION_ROUTES]
