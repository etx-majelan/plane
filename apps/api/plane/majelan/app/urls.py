# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.app.urls.issue import urlpatterns as issue_urlpatterns
from plane.majelan.github import views as github
from plane.majelan.github.webhook import GithubWebhookEndpoint
from plane.majelan.slack import oauth as slack_oauth
from plane.majelan.slack import settings_views as slack_settings
from plane.majelan.slack import views as slack
from plane.majelan.slack.events import SlackEventsEndpoint
from plane.majelan.slack.urls import urlpatterns as slack_urlpatterns
from plane.majelan.pages import category_views as categories
from plane.majelan.pages import comment_views as comments
from plane.majelan.pages import views as pages
from plane.majelan.pages import work_item_views as page_work_items
from plane.majelan.api.urls import urlpatterns as v1_urlpatterns

from . import epics
from .discovery import EpicDiscoveryEndpoint, EpicTargetMonthEndpoint
from .issue_type import IssueTypeEndpoint
from .move import IssueMoveEndpoint
from .labels import WorkspaceLabelEndpoint, WorkspaceLabelsEndpoint
from .project_label import WorkspaceProjectLabelEndpoint
from .session import SessionMixin
from .workflow_rules import WorkflowRuleEndpoint, WorkflowRulesEndpoint
from .workspace_automations import WorkspaceAutomationsEndpoint
from .workspace_estimates import WorkspaceEstimateEndpoint
from .workspace_states import WorkspaceStateEndpoint, WorkspaceStatesEndpoint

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


P = "workspaces/<str:slug>/projects/<uuid:project_id>/"
ASSETS = "assets/v2/" + P
W = "workspaces/<str:slug>/majelan/slack/"

# upstream app route -> (epic route the web calls, view class replacing upstream's or None)
EPIC_ROUTES = {
    P + "issues/": (P + "epics/", epics.EpicViewSet),
    P + "issues-detail/": (P + "epics-detail/", epics.EpicDetailListEndpoint),
    P + "v2/issues/": (P + "v2/epics/", epics.EpicPaginatedViewSet),
    P + "issues/list/": (P + "epics/list/", epics.EpicListEndpoint),
    P + "issues/<uuid:pk>/": (P + "epics/<uuid:pk>/", epics.EpicViewSet),
    P + "issues/<uuid:issue_id>/history/": (P + "epics/<uuid:issue_id>/history/", epics.EpicActivityEndpoint),
    P + "issues/<uuid:issue_id>/comments/": (P + "epics/<uuid:issue_id>/comments/", None),
    P + "issues/<uuid:issue_id>/comments/<uuid:pk>/": (P + "epics/<uuid:issue_id>/comments/<uuid:pk>/", None),
    P + "issues/<uuid:issue_id>/reactions/": (P + "epics/<uuid:issue_id>/reactions/", None),
    P + "issues/<uuid:issue_id>/reactions/<str:reaction_code>/": (
        P + "epics/<uuid:issue_id>/reactions/<str:reaction_code>/",
        None,
    ),
    P + "issues/<uuid:issue_id>/issue-relation/": (P + "epics/<uuid:issue_id>/issue-relation/", None),
    P + "issues/<uuid:issue_id>/remove-relation/": (P + "epics/<uuid:issue_id>/remove-relation/", None),
    P + "issues/<uuid:issue_id>/sub-issues/": (P + "epics/<uuid:issue_id>/issues/", epics.EpicIssuesEndpoint),
    P + "issues/<uuid:issue_id>/issue-links/": (P + "epics/<uuid:issue_id>/links/", None),
    P + "issues/<uuid:issue_id>/issue-links/<uuid:pk>/": (P + "epics/<uuid:issue_id>/links/<uuid:pk>/", None),
    P + "issues/<uuid:issue_id>/subscribe/": (P + "epics/<uuid:issue_id>/subscribe/", None),
    P + "issues/<uuid:pk>/archive/": (P + "epics/<uuid:pk>/archive/", epics.EpicArchiveViewSet),
    P + "work-items/<uuid:work_item_id>/description-versions/": (
        P + "epics/<uuid:work_item_id>/description-versions/",
        None,
    ),
    P + "work-items/<uuid:work_item_id>/description-versions/<uuid:pk>/": (
        P + "epics/<uuid:work_item_id>/description-versions/<uuid:pk>/",
        None,
    ),
    ASSETS + "issues/<uuid:issue_id>/attachments/": (ASSETS + "epics/<uuid:issue_id>/attachments/", None),
    ASSETS + "issues/<uuid:issue_id>/attachments/<uuid:pk>/": (
        ASSETS + "epics/<uuid:issue_id>/attachments/<uuid:pk>/",
        None,
    ),
}


def epic_route(pattern):
    route, view_class = EPIC_ROUTES[str(pattern.pattern)]
    view = pattern.callback
    if view_class is not None:
        # Same methods and init kwargs as the upstream route, on the epic subclass.
        actions = getattr(view, "actions", None)
        if actions:
            # Verbs the subclass leaves out (EpicViewSet: PUT) are not routed at all.
            actions = {verb: action for verb, action in actions.items() if verb in view_class.http_method_names}
        view = view_class.as_view(actions, **view.initkwargs) if actions else view_class.as_view(**view.view_initkwargs)
    return path(route, view, name=f"epic-{pattern.name}")


urlpatterns = (
    [session_route(p) for p in v1_urlpatterns if p.name in SESSION_ROUTES]
    + [epic_route(p) for p in issue_urlpatterns if str(p.pattern) in EPIC_ROUTES]
    + [path(P + "issues/<uuid:issue_id>/type/", IssueTypeEndpoint.as_view(), name="issue-type")]
    + [path(P + "issues/<uuid:issue_id>/move/", IssueMoveEndpoint.as_view(), name="issue-move")]
    + [
        path(P + "workflow-rules/", WorkflowRulesEndpoint.as_view(), name="workflow-rules"),
        path(P + "workflow-rules/<uuid:rule_id>/", WorkflowRuleEndpoint.as_view(), name="workflow-rule"),
    ]
    + [path(P + "epics/<uuid:issue_id>/discovery/", EpicDiscoveryEndpoint.as_view(), name="epic-discovery")]
    + [path(P + "epics/<uuid:issue_id>/target-month/", EpicTargetMonthEndpoint.as_view(), name="epic-target-month")]
    + [
        path("workspaces/<str:slug>/majelan/labels/", WorkspaceLabelsEndpoint.as_view(), name="workspace-labels-edit"),
        path(
            "workspaces/<str:slug>/majelan/labels/<uuid:label_id>/",
            WorkspaceLabelEndpoint.as_view(),
            name="workspace-label-edit",
        ),
        path("workspaces/<str:slug>/majelan/states/", WorkspaceStatesEndpoint.as_view(), name="workspace-states"),
        path(
            "workspaces/<str:slug>/majelan/automations/",
            WorkspaceAutomationsEndpoint.as_view(),
            name="workspace-automations",
        ),
        path(
            "workspaces/<str:slug>/majelan/estimate/",
            WorkspaceEstimateEndpoint.as_view(),
            name="workspace-estimate-imposed",
        ),
        path(
            "workspaces/<str:slug>/majelan/states/<uuid:state_id>/",
            WorkspaceStateEndpoint.as_view(),
            name="workspace-state",
        ),
        path(
            "workspaces/<str:slug>/majelan/project-label/",
            WorkspaceProjectLabelEndpoint.as_view(),
            name="workspace-project-label",
        ),
    ]
    + [path("majelan/github/webhook/", GithubWebhookEndpoint.as_view(), name="majelan-github-webhook")]
    + [path("majelan/slack/events/", SlackEventsEndpoint.as_view(), name="majelan-slack-events")]
    + slack_urlpatterns
    + [
        path(
            P + "issues/<uuid:issue_id>/development/", github.DevelopmentEndpoint.as_view(), name="github-development"
        ),
        path(
            P + "issues/<uuid:issue_id>/development/branches/",
            github.BranchEndpoint.as_view(),
            name="github-branches",
        ),
        path("workspaces/<str:slug>/github/repositories/", github.RepositoriesEndpoint.as_view(), name="github-repos"),
        path(P + "github/", github.ProjectSettingsEndpoint.as_view(), name="github-project-settings"),
        path(P + "slack/channels/", slack.ChannelsEndpoint.as_view(), name="slack-channels"),
        path(P + "slack/channels/<uuid:link_id>/", slack.ChannelEndpoint.as_view(), name="slack-channel"),
        path(P + "slack/available-channels/", slack.AvailableChannelsEndpoint.as_view(), name="slack-available"),
    ]
    + [
        path(
            f"majelan/slack/{kind}/auth/",
            slack_oauth.OAuthStartEndpoint.as_view(kind=kind),
            name=f"majelan-slack-{kind}-auth",
        )
        for kind in slack_oauth.KINDS
    ]
    + [
        path(
            f"majelan/slack/{kind}/auth/callback/",
            slack_oauth.OAuthCallbackEndpoint.as_view(kind=kind),
            name=f"majelan-slack-{kind}-callback",
        )
        for kind in slack_oauth.KINDS
    ]
    + [
        path(W + "", slack_settings.WorkspaceSlackEndpoint.as_view(), name="slack-workspace"),
        path(W + "connection/", slack_settings.SlackConnectionEndpoint.as_view(), name="slack-connection"),
        path(W + "channels/", slack_settings.WorkspaceChannelsEndpoint.as_view(), name="slack-workspace-channels"),
        path(
            W + "project-notifications/",
            slack_settings.ProjectNotificationsEndpoint.as_view(),
            name="slack-project-notifications",
        ),
        path(
            W + "project-notifications/<uuid:notification_id>/",
            slack_settings.ProjectNotificationEndpoint.as_view(),
            name="slack-project-notification",
        ),
    ]
    + [
        path(P + "pages/<uuid:page_id>/status/", pages.PageStatusEndpoint.as_view(), name="page-status"),
        path(P + "pages/<uuid:page_id>/reviewers/", pages.PageReviewersEndpoint.as_view(), name="page-reviewers"),
        path(
            P + "pages/<uuid:page_id>/reviewers/<uuid:user_id>/",
            pages.PageReviewerEndpoint.as_view(),
            name="page-reviewer",
        ),
        path(P + "pages/<uuid:page_id>/review/", pages.PageReviewEndpoint.as_view(), name="page-review"),
        path(
            P + "pages/<uuid:page_id>/work-items/",
            page_work_items.PageWorkItemsEndpoint.as_view(),
            name="page-work-items",
        ),
        path(
            P + "pages/<uuid:page_id>/work-items/accept/",
            page_work_items.PageWorkItemsAcceptEndpoint.as_view(),
            name="page-work-items-accept",
        ),
        path(P + "issues/<uuid:issue_id>/pages/", pages.IssuePagesEndpoint.as_view(), name="issue-pages"),
        path(P + "page-status/", pages.PageStatusSettingsEndpoint.as_view(), name="page-status-settings"),
        path(P + "page-categories/", categories.PageCategoriesEndpoint.as_view(), name="page-categories"),
        path(
            P + "page-categories/<uuid:category_id>/",
            categories.PageCategoryEndpoint.as_view(),
            name="page-category",
        ),
        path(
            P + "pages/<uuid:page_id>/category/",
            categories.PageCategoryOfPageEndpoint.as_view(),
            name="page-category-of-page",
        ),
        path(P + "pages/<uuid:page_id>/comment-threads/", comments.PageThreadsEndpoint.as_view(), name="page-threads"),
        path(
            P + "pages/<uuid:page_id>/comment-threads/<uuid:thread_id>/",
            comments.PageThreadEndpoint.as_view(),
            name="page-thread",
        ),
        path(
            P + "pages/<uuid:page_id>/comment-threads/<uuid:thread_id>/comments/",
            comments.ThreadCommentsEndpoint.as_view(),
            name="page-thread-comments",
        ),
        path(
            P + "pages/<uuid:page_id>/comment-threads/<uuid:thread_id>/comments/<uuid:comment_id>/",
            comments.ThreadCommentEndpoint.as_view(),
            name="page-thread-comment",
        ),
    ]
)
