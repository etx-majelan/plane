# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of Workspace settings > Integrations > Slack"""

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Project, ProjectMember
from plane.majelan.slack.config import enabled, oauth
from plane.majelan.slack.models import SlackInstallation, SlackProjectNotification, SlackUserConnection
from plane.majelan.slack.oauth import ADMIN, has_role, revoke
from plane.majelan.slack.views import _project, config_for, not_found, visible_channels

EVENTS = ("on_created", "on_state_change", "on_comment", "on_done_or_cancelled")


def _notification(row: SlackProjectNotification) -> dict:
    return {
        "id": str(row.id),
        "project": _project(row.project),
        "channel_id": row.channel_id,
        "channel_name": row.channel_name,
        **{event: getattr(row, event) for event in EVENTS},
    }


def _administered(user):
    """Project ids where user is an active project admin, as the project-level channel routes require"""
    return ProjectMember.objects.filter(member=user, is_active=True, role__gte=ROLE.ADMIN.value).values("project_id")


def _events(data) -> dict:
    return {event: bool(data[event]) for event in EVENTS if event in data}


class WorkspaceSlackEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        if not enabled(slug):
            return not_found()
        installation = SlackInstallation.objects.filter(workspace__slug=slug).first()
        connection = SlackUserConnection.objects.filter(workspace__slug=slug, user=request.user).first()
        return Response(
            {
                "installed": installation is not None,
                "team_name": installation.team_name if installation else None,
                "can_install": oauth() is not None and has_role(request.user, slug, ADMIN),
                "connection": (
                    {"slack_user_id": connection.slack_user_id, "dm_notifications": connection.dm_notifications}
                    if connection
                    else None
                ),
            }
        )

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def delete(self, request, slug):
        if not enabled(slug):
            return not_found()
        installations = SlackInstallation.objects.filter(workspace__slug=slug)
        connections = SlackUserConnection.objects.filter(workspace__slug=slug)
        for token_enc in [
            *installations.values_list("bot_token_enc", flat=True),
            *connections.values_list("user_token_enc", flat=True),
        ]:
            revoke(token_enc)
        # Hard delete: a soft-deleted row would keep the encrypted tokens
        connections.delete(soft=False)
        installations.delete(soft=False)
        # The env bot token may still post, so the channel mappings go with the install
        SlackProjectNotification.objects.filter(workspace__slug=slug).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SlackConnectionEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug):
        connection = SlackUserConnection.objects.filter(workspace__slug=slug, user=request.user).first()
        if not enabled(slug) or connection is None:
            return not_found()
        connection.dm_notifications = bool(request.data.get("dm_notifications"))
        connection.save(update_fields=["dm_notifications", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def delete(self, request, slug):
        if not enabled(slug):
            return not_found()
        connections = SlackUserConnection.objects.filter(workspace__slug=slug, user=request.user)
        for token_enc in connections.values_list("user_token_enc", flat=True):
            revoke(token_enc)
        connections.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkspaceChannelsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def get(self, request, slug):
        config = config_for(slug)
        if config is None:
            return not_found()
        return Response(visible_channels(config, slug, request.user))


class ProjectNotificationsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def get(self, request, slug):
        if not enabled(slug):
            return not_found()
        rows = (
            SlackProjectNotification.objects.select_related("project")
            .filter(workspace__slug=slug, project_id__in=_administered(request.user))
            .order_by("project__name")
        )
        projects = (
            Project.objects.filter(workspace__slug=slug, archived_at__isnull=True, id__in=_administered(request.user))
            .exclude(id__in=rows.values("project_id"))
            .order_by("name")
        )
        return Response(
            {
                "notifications": [_notification(row) for row in rows],
                "available_projects": [_project(project) for project in projects],
            }
        )

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug):
        config = config_for(slug)
        if config is None:
            return not_found()
        project = Project.objects.filter(
            pk=request.data.get("project_id"),
            workspace__slug=slug,
            archived_at__isnull=True,
            id__in=_administered(request.user),
        ).first()
        if project is None:
            return Response({"error": "Unknown project"}, status=status.HTTP_400_BAD_REQUEST)
        if SlackProjectNotification.objects.filter(project=project).exists():
            return Response({"error": "This project already posts to a channel"}, status=status.HTTP_409_CONFLICT)
        # The name and the right to post there come from Slack's list, never from the client
        channel_id = request.data.get("channel_id")
        channel = next((c for c in visible_channels(config, slug, request.user) if c["id"] == channel_id), None)
        if channel is None:
            return Response({"error": "Unknown channel"}, status=status.HTTP_400_BAD_REQUEST)
        row = SlackProjectNotification.objects.create(
            workspace=project.workspace,
            project=project,
            channel_id=channel_id,
            channel_name=channel["name"][:255],
            **_events(request.data),
        )
        return Response(_notification(row), status=status.HTTP_201_CREATED)


class ProjectNotificationEndpoint(BaseAPIView):
    def _row(self, request, slug, notification_id):
        return (
            SlackProjectNotification.objects.select_related("project")
            .filter(pk=notification_id, workspace__slug=slug, project_id__in=_administered(request.user))
            .first()
        )

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug, notification_id):
        row = self._row(request, slug, notification_id)
        if not enabled(slug) or row is None:
            return not_found()
        events = _events(request.data)
        for event, value in events.items():
            setattr(row, event, value)
        row.save(update_fields=[*events, "updated_at"])
        return Response(_notification(row))

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def delete(self, request, slug, notification_id):
        row = self._row(request, slug, notification_id)
        if not enabled(slug) or row is None:
            return not_found()
        row.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
