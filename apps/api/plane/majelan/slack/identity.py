# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Which Plane user a Slack user acts as, and what they may do"""

from plane.db.models import ProjectMember, User
from plane.majelan.slack.models import SlackInstallation, SlackUserConnection

MIN_ROLE = 15


def plane_user(team_id: str, slack_user_id: str, client) -> User | None:
    """The user of the personal connection in that Slack team, else the active account with the Slack email"""
    workspaces = SlackInstallation.objects.filter(team_id=team_id).values("workspace_id")
    connection = (
        SlackUserConnection.objects.filter(
            workspace_id__in=workspaces, slack_user_id=slack_user_id, user__is_active=True
        )
        .select_related("user")
        .first()
    )
    if connection:
        return connection.user
    email = client.users_info(user=slack_user_id)["user"].get("profile", {}).get("email") or ""
    return User.objects.filter(email__iexact=email, is_active=True).first() if email else None


def can_write(user, project) -> bool:
    """Active project member with at least the member role, as the web requires to create or comment"""
    if user is None:
        return False
    return ProjectMember.objects.filter(project=project, member=user, is_active=True, role__gte=MIN_ROLE).exists()
