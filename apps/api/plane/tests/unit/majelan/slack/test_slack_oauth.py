# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

from urllib.parse import parse_qs, urlparse

import pytest
from rest_framework.test import APIClient

from plane.db.models import ProjectMember, User, WorkspaceMember
from plane.majelan.slack.models import SlackInstallation, SlackProjectNotification, SlackUserConnection
from plane.majelan.slack.tokens import decrypt, encrypt

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

SETTINGS = "/api/workspaces/test-workspace/majelan/slack/"
NOTIFICATIONS = SETTINGS + "project-notifications/"
ACCESS = {
    "access_token": "xoxb-new",
    "bot_user_id": "UBOT",
    "team": {"id": "T1", "name": "majelanX"},
    "authed_user": {"id": "U1", "access_token": "xoxp-user"},
}


@pytest.fixture(autouse=True)
def oauth_env(monkeypatch, settings):
    monkeypatch.setenv("SLACK_CLIENT_ID", "cid")
    monkeypatch.setenv("SLACK_CLIENT_SECRET", "csecret")
    settings.WEB_URL = "https://plane.example"


@pytest.fixture
def slack_api(mocker):
    """Slack's OAuth and channel calls; the admin sees #general only"""
    access = mocker.patch("slack_sdk.WebClient.oauth_v2_access", return_value=ACCESS)
    revoke = mocker.patch("slack_sdk.WebClient.auth_revoke")
    mocker.patch(
        "slack_sdk.WebClient.conversations_list",
        return_value={"channels": [{"id": "C1", "name": "general", "is_private": False}]},
    )
    mocker.patch("plane.majelan.slack.views.slack_user_id", return_value="UADMIN")
    return access, revoke


def member_client(workspace, role=15):
    member = User.objects.create(email=f"m{role}@plane.so", username=f"m{role}", first_name="M", last_name="M")
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=role)
    client = APIClient()
    client.force_authenticate(user=member)
    return client


def start(client, kind="team"):
    response = client.get(f"/api/majelan/slack/{kind}/auth/?workspace=test-workspace")
    assert response.status_code == 302
    return parse_qs(urlparse(response["Location"]).query)


def callback(client, query, kind="team"):
    response = client.get(f"/api/majelan/slack/{kind}/auth/callback/", {"state": query["state"][0], "code": "c"})
    assert response.status_code == 302
    return response["Location"]


def test_start_sends_scopes_and_redirect_uri(session_client, workspace):
    team = start(session_client)
    assert "commands" in team["scope"][0].split(",") and "user_scope" not in team
    assert team["redirect_uri"] == ["https://plane.example/api/majelan/slack/team/auth/callback/"]
    user = start(session_client, "user")
    assert "identify" in user["user_scope"][0].split(",") and "scope" not in user


def test_state_bound_to_user(session_client, workspace, slack_api):
    query = start(session_client)
    other = member_client(workspace, role=20)
    assert callback(other, query).endswith("?slack_error=bad_state")
    # A team state cannot finish the personal flow
    assert "slack_error=bad_state" in callback(session_client, query, "user")
    tampered = {"state": [query["state"][0] + "x"]}
    assert callback(session_client, tampered) == "https://plane.example/?slack_error=bad_state"
    assert not SlackInstallation.objects.exists()
    slack_api[0].assert_not_called()


def test_denied_returns_the_error(session_client, workspace, slack_api):
    query = start(session_client)
    response = session_client.get(
        "/api/majelan/slack/team/auth/callback/", {"state": query["state"][0], "error": "access_denied"}
    )
    page = "https://plane.example/test-workspace/settings/integrations/slack"
    assert response["Location"] == page + "?slack_error=access_denied"


def test_team_callback_stores_installation(session_client, workspace, create_user, slack_api):
    location = callback(session_client, start(session_client))
    assert location == "https://plane.example/test-workspace/settings/integrations/slack"
    installation = SlackInstallation.objects.get(workspace=workspace)
    assert (installation.team_id, installation.team_name, installation.bot_user_id) == ("T1", "majelanX", "UBOT")
    assert decrypt(installation.bot_token_enc) == "xoxb-new"
    assert installation.installed_by == create_user
    assert slack_api[0].call_args.kwargs["redirect_uri"].endswith("/team/auth/callback/")
    data = session_client.get(SETTINGS).data
    assert data == {"installed": True, "team_name": "majelanX", "can_install": True, "connection": None}


def test_user_callback_stores_connection(workspace, slack_api):
    client = member_client(workspace)
    callback(client, start(client, "user"), "user")
    connection = SlackUserConnection.objects.get()
    assert connection.slack_user_id == "U1" and decrypt(connection.user_token_enc) == "xoxp-user"
    assert client.patch(SETTINGS + "connection/", {"dm_notifications": True}, format="json").status_code == 204
    data = client.get(SETTINGS).data
    assert data["connection"] == {"slack_user_id": "U1", "dm_notifications": True}
    assert data["can_install"] is False


def test_user_callback_refuses_another_team(workspace, slack_api):
    SlackInstallation.objects.create(workspace=workspace, team_id="T9", bot_token_enc=encrypt("xoxb-a"))
    client = member_client(workspace)
    assert callback(client, start(client, "user"), "user").endswith("slack_error=wrong_team")
    assert not SlackUserConnection.objects.exists()


def test_member_cannot_install(workspace):
    client = member_client(workspace)
    assert client.get("/api/majelan/slack/team/auth/?workspace=test-workspace").status_code == 403
    assert client.delete(SETTINGS).status_code == 403
    assert client.get(NOTIFICATIONS).status_code == 403
    assert client.get(SETTINGS + "channels/").status_code == 403


def test_settings_answer_before_any_bot_token(session_client, workspace, monkeypatch):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN")
    data = session_client.get(SETTINGS).data
    assert data == {"installed": False, "team_name": None, "can_install": True, "connection": None}
    monkeypatch.setenv("MX_SLACK_WORKSPACE_SLUG", "elsewhere")
    assert session_client.get(SETTINGS).status_code == 404


def test_uninstall_deletes_tokens(session_client, workspace, create_user, slack_api):
    SlackInstallation.objects.create(workspace=workspace, team_id="T1", bot_token_enc=encrypt("xoxb-a"))
    SlackUserConnection.objects.create(
        workspace=workspace, user=create_user, slack_user_id="U1", user_token_enc=encrypt("xoxp-a")
    )
    assert session_client.delete(SETTINGS).status_code == 204
    assert slack_api[1].call_count == 2
    assert not SlackInstallation.all_objects.exists()
    assert not SlackUserConnection.all_objects.exists()


def test_disconnect_deletes_the_token(session_client, workspace, create_user, slack_api):
    SlackUserConnection.objects.create(
        workspace=workspace, user=create_user, slack_user_id="U1", user_token_enc=encrypt("xoxp-a")
    )
    assert session_client.delete(SETTINGS + "connection/").status_code == 204
    assert not SlackUserConnection.all_objects.exists()


def test_workspace_channels(session_client, workspace, slack_api):
    response = session_client.get(SETTINGS + "channels/")
    assert response.data == [{"id": "C1", "name": "general", "is_private": False}]


def test_one_channel_per_project(session_client, project, other_project, slack_api):
    body = {"project_id": str(project.id), "channel_id": "C1", "channel_name": "fake", "on_comment": False}
    response = session_client.post(NOTIFICATIONS, body, format="json")
    assert response.status_code == 201
    assert response.data["channel_name"] == "general" and response.data["on_comment"] is False
    assert session_client.post(NOTIFICATIONS, body).status_code == 409
    hidden = {"project_id": str(other_project.id), "channel_id": "C404", "channel_name": "x"}
    assert session_client.post(NOTIFICATIONS, hidden).status_code == 400
    data = session_client.get(NOTIFICATIONS).data
    assert [n["project"]["id"] for n in data["notifications"]] == [str(project.id)]
    assert data["available_projects"] == []


def test_notifications_skip_projects_the_admin_does_not_administer(
    session_client, project, other_project, create_user, slack_api
):
    # other_project is private and the workspace admin is not a member of it
    body = {"project_id": str(other_project.id), "channel_id": "C1"}
    assert session_client.post(NOTIFICATIONS, body, format="json").status_code == 400
    SlackProjectNotification.objects.create(
        workspace=other_project.workspace, project=other_project, channel_id="C1", channel_name="general"
    )
    member = ProjectMember.objects.create(project=other_project, member=create_user, role=15, is_active=True)
    data = session_client.get(NOTIFICATIONS).data
    assert data == {"notifications": [], "available_projects": [_project_dict(project)]}
    member.role = 20
    member.save()
    data = session_client.get(NOTIFICATIONS).data
    assert [n["project"]["id"] for n in data["notifications"]] == [str(other_project.id)]


def _project_dict(project):
    return {"id": str(project.id), "identifier": project.identifier, "name": project.name}


def test_uninstall_keeps_the_env_token_and_drops_channel_posts(session_client, project, slack_api):
    SlackInstallation.objects.create(workspace=project.workspace, team_id="T1", bot_token_enc=encrypt("xoxb-test"))
    SlackProjectNotification.objects.create(
        workspace=project.workspace, project=project, channel_id="C1", channel_name="general"
    )
    assert session_client.delete(SETTINGS).status_code == 204
    # Revoking MX_SLACK_BOT_TOKEN would also kill the env fallback
    slack_api[1].assert_not_called()
    assert not SlackProjectNotification.objects.exists()


def test_patch_changes_events_only(session_client, project):
    row = SlackProjectNotification.objects.create(
        workspace=project.workspace, project=project, channel_id="C1", channel_name="general"
    )
    body = {"channel_id": "C2", "channel_name": "other", "on_state_change": False}
    response = session_client.patch(f"{NOTIFICATIONS}{row.id}/", body, format="json")
    assert response.status_code == 200
    row.refresh_from_db()
    assert (row.channel_id, row.channel_name, row.on_state_change, row.on_created) == ("C1", "general", False, True)
    assert session_client.delete(f"{NOTIFICATIONS}{row.id}/").status_code == 204
    assert not SlackProjectNotification.objects.exists()


def test_patch_and_delete_skip_projects_the_admin_does_not_administer(session_client, other_project):
    row = SlackProjectNotification.objects.create(
        workspace=other_project.workspace, project=other_project, channel_id="C1", channel_name="general"
    )
    assert session_client.patch(f"{NOTIFICATIONS}{row.id}/", {"on_created": False}, format="json").status_code == 404
    assert session_client.delete(f"{NOTIFICATIONS}{row.id}/").status_code == 404
    row.refresh_from_db()
    assert row.on_created is True
