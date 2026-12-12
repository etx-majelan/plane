# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest
from django.db import OperationalError

from plane.db.models import Issue, IssueAssignee, Project, ProjectMember
from plane.majelan.slack.interactive import OFFLINE_COPY
from plane.majelan.slack.link import NO_ACCESS, NO_ACCOUNT, NOT_FOUND
from plane.majelan.slack.models import SlackThreadLink
from plane.tests.unit.majelan.slack.payloads import CHANNEL, TEAM, slack_user
from plane.tests.unit.majelan.slack.test_slack_create import OPTIONS, act

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.urls("plane.majelan.slack.urls"),
    pytest.mark.usefixtures("celery_eager"),
]


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.MagicMock()
    for module in ("interactive", "link"):
        mocker.patch(f"plane.majelan.slack.{module}.WebClient", return_value=client)
    client.users_info.side_effect = lambda user: slack_user(create_user.email)
    return client


def issue(project, name, **extra):
    return Issue.objects.create(project=project, workspace=project.workspace, name=name, **extra)


def shortcut(thread_ts=None):
    message = {"ts": "200.000", "text": "See this", "user": "U2"}
    if thread_ts:
        message["thread_ts"] = thread_ts
    return {
        "type": "message_action",
        "callback_id": "link_work_item",
        "trigger_id": "trig",
        "team": {"id": TEAM},
        "user": {"id": "U1"},
        "channel": {"id": CHANNEL, "name": "general"},
        "message": message,
    }


def meta():
    return {"team": TEAM, "channel": CHANNEL, "user": "U1", "ts": "200.000", "thread_ts": "100.000"}


def search(query):
    view = {"id": "V1", "callback_id": "link_work_item", "private_metadata": json.dumps(meta())}
    return {"type": "block_suggestion", "action_id": "work_item", "value": query, "view": view}


def submission(work_item):
    selected = {"type": "external_select", "selected_option": {"value": str(work_item.id)} if work_item else None}
    view = {
        "id": "V1",
        "callback_id": "link_work_item",
        "private_metadata": json.dumps(meta()),
        "state": {"values": {"work_item": {"work_item": selected}}},
    }
    return {"type": "view_submission", "team": {"id": TEAM}, "user": {"id": "U1"}, "view": view}


def labels(response):
    return [o["text"]["text"] for o in response.json()["options"]]


def test_shortcut_opens_link_modal(client, slack, project):
    assert act(client, shortcut(thread_ts="100.000")).status_code == 200
    view = slack.views_open.call_args.kwargs["view"]
    assert (view["callback_id"], view["title"]["text"], view["submit"]["text"]) == (
        "link_work_item",
        "Link Work Item",
        "Link",
    )
    element = view["blocks"][0]["element"]
    assert (element["type"], element["action_id"], element["min_query_length"]) == ("external_select", "work_item", 1)
    stored = json.loads(view["private_metadata"])
    assert (stored["channel"], stored["thread_ts"], stored["user"]) == (CHANNEL, "100.000", "U1")


def test_shortcut_refuses_stranger_and_answers_offline(client, slack, project, mocker):
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    act(client, shortcut())
    view = slack.views_open.call_args.kwargs["view"]
    assert view["title"]["text"] == "Link Work Item" and view["blocks"][0]["text"]["text"] == NO_ACCOUNT
    mocker.patch("plane.majelan.slack.interactive.plane_user", side_effect=OperationalError)
    act(client, shortcut())
    assert slack.views_open.call_args.kwargs["view"]["blocks"][0]["text"]["text"] == OFFLINE_COPY


def test_search_by_key_and_title(client, slack, project, create_user):
    issue(project, "Fix the login")
    issue(project, "Write the docs")
    second = Project.objects.create(name="Second", identifier="SEC", workspace=project.workspace)
    ProjectMember.objects.create(project=second, member=create_user, role=20, is_active=True)
    issue(second, "Unrelated")
    assert labels(act(client, search("login"), OPTIONS)) == ["MJP-1 Fix the login"]
    # The key narrows to its project although SEC-1 has the same sequence id
    assert labels(act(client, search("mjp-1"), OPTIONS)) == ["MJP-1 Fix the login"]
    assert labels(act(client, search("2"), OPTIONS)) == ["MJP-2 Write the docs"]


def test_search_hides_projects_user_cannot_read(client, slack, project, other_project):
    issue(project, "Fix the login")
    issue(other_project, "Fix the secret login")
    assert labels(act(client, search("login"), OPTIONS)) == ["MJP-1 Fix the login"]
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    assert labels(act(client, search("login"), OPTIONS)) == []


def test_link_posts_card_in_thread(client, slack, project, states, create_user):
    item = issue(project, "Fix <the> login", state=states["started"], priority="high")
    IssueAssignee.objects.create(issue=item, assignee=create_user, project=project, workspace=project.workspace)
    response = act(client, submission(item))
    assert response.status_code == 200 and not response.content
    link = SlackThreadLink.objects.get()
    assert (link.issue, link.channel_id, link.thread_ts, link.team_id, link.sync) == (
        item,
        CHANNEL,
        "100.000",
        TEAM,
        False,
    )
    posted = slack.chat_postMessage.call_args.kwargs
    assert (posted["channel"], posted["thread_ts"]) == (CHANNEL, "100.000")
    card = json.dumps(posted["blocks"])
    assert "MJP-1" in card and "Fix &lt;the&gt; login" in card and "In Progress" in card and "High" in card
    assert create_user.display_name in card
    buttons = [e for b in posted["blocks"] if b["type"] == "actions" for e in b["elements"]]
    assert [(b["text"]["text"], b.get("action_id")) for b in buttons] == [
        ("View in Plane", "view_in_plane"),
        ("Add me to Assignees", "add_me"),
        ("Edit", "edit"),
    ]
    assert buttons[0]["url"].endswith("/browse/MJP-1/") and buttons[1]["value"] == str(item.id)


def test_relink_keeps_existing_sync(client, slack, project):
    item = issue(project, "Fix the login")
    SlackThreadLink.objects.create(
        issue=item, project=project, team_id=TEAM, channel_id=CHANNEL, thread_ts="100.000", sync=True
    )
    act(client, submission(item))
    assert SlackThreadLink.objects.get().sync is True
    slack.chat_postMessage.assert_called_once()


def test_link_refused_without_access(client, slack, project, other_project):
    item = issue(other_project, "Secret")
    act(client, submission(item))
    assert not SlackThreadLink.objects.exists()
    slack.chat_postMessage.assert_not_called()
    assert slack.chat_postEphemeral.call_args.kwargs["text"] == NOT_FOUND


def test_link_refused_to_a_guest_who_can_only_read(client, slack, project, create_user):
    ProjectMember.objects.filter(project=project, member=create_user).update(role=5)
    project.guest_view_all_features = True
    project.save()
    act(client, submission(issue(project, "Fix the login")))
    assert not SlackThreadLink.objects.exists()
    slack.chat_postMessage.assert_not_called()
    assert slack.chat_postEphemeral.call_args.kwargs["text"] == NO_ACCESS


def test_submit_without_selection_answers_errors(client, slack, project):
    response = act(client, submission(None))
    assert response.json() == {"response_action": "errors", "errors": {"work_item": "Choose a work item."}}
