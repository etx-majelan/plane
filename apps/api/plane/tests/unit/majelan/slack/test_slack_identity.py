# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import MagicMock

import pytest

from plane.db.models import ProjectMember, User
from plane.majelan.slack import slack_client
from plane.majelan.slack.config import bot_token, get_config
from plane.majelan.slack.identity import can_write, plane_user
from plane.majelan.slack.models import SlackInstallation, SlackUserConnection
from plane.majelan.slack.tokens import decrypt, encrypt

pytestmark = pytest.mark.unit


def install(workspace, token="xoxb-installed"):
    return SlackInstallation.objects.create(workspace=workspace, team_id="T1", bot_token_enc=encrypt(token))


def test_encrypt_roundtrip():
    value = encrypt("xoxb-secret")
    assert value != "xoxb-secret"
    assert decrypt(value) == "xoxb-secret"


@pytest.mark.django_db
def test_bot_token_prefers_installation_then_env(workspace):
    assert bot_token() == "xoxb-test"
    install(workspace)
    assert bot_token() == "xoxb-installed"
    assert bot_token("other-workspace") == "xoxb-test"
    assert slack_client().token == "xoxb-installed"


@pytest.mark.django_db
def test_config_from_installation_without_env_token(workspace, monkeypatch):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN")
    assert get_config().bot_token == ""
    assert slack_client() is None
    install(workspace)
    config = get_config()
    assert config.bot_token == "xoxb-installed"
    assert config.signing_secret == b"s3cret"


@pytest.mark.django_db
def test_plane_user_prefers_connection(workspace, create_user):
    install(workspace)
    other = User.objects.create(email="other@plane.so", username="other", first_name="O", last_name="T")
    SlackUserConnection.objects.create(workspace=workspace, user=other, slack_user_id="U1")
    client = MagicMock()
    assert plane_user("T1", "U1", client) == other
    client.users_info.assert_not_called()
    # The same Slack id in another team is not this connection
    client.users_info.return_value = {"user": {"profile": {"email": create_user.email}}}
    assert plane_user("T2", "U1", client) == create_user


@pytest.mark.django_db
def test_plane_user_by_email_case_insensitive(create_user):
    client = MagicMock()
    client.users_info.return_value = {"user": {"profile": {"email": create_user.email.upper()}}}
    assert plane_user("T1", "U9", client) == create_user
    client.users_info.return_value = {"user": {"profile": {}}}
    assert plane_user("T1", "U9", client) is None


@pytest.mark.django_db
def test_guest_cannot_write(project, create_user):
    guest = User.objects.create(email="guest@plane.so", username="guest", first_name="G", last_name="U")
    ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
    assert can_write(create_user, project)
    assert not can_write(guest, project)
    assert not can_write(None, project)
