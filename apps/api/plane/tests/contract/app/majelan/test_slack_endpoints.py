# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import ProjectMember, User, WorkspaceMember
from plane.majelan.slack.models import SlackChannelLink
from plane.tests.unit.majelan.slack.conftest import other_project, project, slack_env  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

CHANNELS = "/api/workspaces/{slug}/projects/{pid}/slack/channels/"
CHANNEL = CHANNELS + "{link}/"
AVAILABLE = "/api/workspaces/{slug}/projects/{pid}/slack/available-channels/"


def url(template, project, **kwargs):
    return template.format(slug=project.workspace.slug, pid=project.id, **kwargs)


@pytest.fixture
def web(mocker):
    """The Slack client of the views: three channels, the admin is in the private one only when listed"""
    client = mocker.patch("plane.majelan.slack.views.WebClient").return_value
    client.conversations_list.return_value = {
        "channels": [
            {"id": "C1", "name": "general", "is_private": False, "is_member": True},
            {"id": "C2", "name": "secret", "is_private": True, "is_member": True},
            {"id": "C3", "name": "hidden", "is_private": True, "is_member": True},
        ]
    }
    client.conversations_members.side_effect = lambda channel, **_: {
        "members": ["UADMIN"] if channel == "C2" else ["UOTHER"]
    }
    mocker.patch("plane.majelan.slack.views.slack_user_id", return_value="UADMIN")
    return client


def make_link(project, channel_id="C1", name="general"):
    return SlackChannelLink.objects.create(
        workspace=project.workspace, project=project, channel_id=channel_id, channel_name=name
    )


def test_admin_lists_links_and_unlinks(session_client, project):
    link = make_link(project)
    response = session_client.get(url(CHANNELS, project))
    assert response.data == [{"id": str(link.id), "channel_id": "C1", "channel_name": "general"}]
    assert session_client.delete(url(CHANNEL, project, link=link.id)).status_code == status.HTTP_204_NO_CONTENT
    assert not SlackChannelLink.objects.filter(project=project).exists()


def test_link_creates_then_is_idempotent(session_client, project, web):
    body = {"channel_id": "C1", "channel_name": "general"}
    assert session_client.post(url(CHANNELS, project), body).status_code == status.HTTP_201_CREATED
    assert session_client.post(url(CHANNELS, project), body).status_code == status.HTTP_200_OK
    assert SlackChannelLink.objects.filter(project=project).count() == 1


def test_link_to_other_project_channel_conflicts(session_client, project, other_project, web):
    make_link(other_project)
    response = session_client.post(url(CHANNELS, project), {"channel_id": "C1", "channel_name": "general"})
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["project"] == {
        "id": str(other_project.id),
        "identifier": other_project.identifier,
        "name": other_project.name,
    }


def test_link_rejects_a_channel_the_admin_cannot_see(session_client, project, web):
    response = session_client.post(url(CHANNELS, project), {"channel_id": "C3", "channel_name": "hidden"})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    response = session_client.post(url(CHANNELS, project), {"channel_id": "C404", "channel_name": "nope"})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not SlackChannelLink.objects.exists()


def test_link_stores_the_name_slack_reports(session_client, project, web):
    response = session_client.post(url(CHANNELS, project), {"channel_id": "C1", "channel_name": "fake"})
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["channel_name"] == "general"
    assert SlackChannelLink.objects.get().channel_name == "general"


def test_member_is_forbidden(project):
    member = User.objects.create(email="m@plane.so", username="m", first_name="M", last_name="M")
    WorkspaceMember.objects.create(workspace=project.workspace, member=member, role=15)
    ProjectMember.objects.create(project=project, member=member, role=15, is_active=True)
    api = APIClient()
    api.force_authenticate(user=member)
    assert api.get(url(CHANNELS, project)).status_code == status.HTTP_403_FORBIDDEN
    assert api.post(url(CHANNELS, project), {}).status_code == status.HTTP_403_FORBIDDEN
    assert api.get(url(AVAILABLE, project)).status_code == status.HTTP_403_FORBIDDEN


def test_available_channels_hide_private_channels_of_others(session_client, project, other_project, web):
    make_link(other_project, "C1", "old-name")
    response = session_client.get(url(AVAILABLE, project))
    assert [c["id"] for c in response.data] == ["C1", "C2"]
    assert response.data[0]["project"]["identifier"] == other_project.identifier
    assert response.data[1]["project"] is None
    assert SlackChannelLink.objects.get(channel_id="C1").channel_name == "general"


def test_available_channels_are_cached(session_client, project, web):
    session_client.get(url(AVAILABLE, project))
    session_client.get(url(AVAILABLE, project))
    assert web.conversations_list.call_count == 1


@pytest.mark.parametrize("name", ["GET", "POST"])
def test_off_without_env(session_client, project, monkeypatch, name):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN")
    call = getattr(session_client, name.lower())
    assert call(url(CHANNELS, project)).status_code == status.HTTP_404_NOT_FOUND
    assert session_client.get(url(AVAILABLE, project)).status_code == status.HTTP_404_NOT_FOUND


def test_off_for_another_workspace_slug(session_client, project, monkeypatch):
    monkeypatch.setenv("MX_SLACK_WORKSPACE_SLUG", "elsewhere")
    assert session_client.get(url(CHANNELS, project)).status_code == status.HTTP_404_NOT_FOUND
