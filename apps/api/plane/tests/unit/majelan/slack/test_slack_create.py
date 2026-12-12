# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from django.core.cache import cache
from django.db import OperationalError
from slack_sdk.errors import SlackApiError

from plane.db.models import IntakeIssue, Issue, IssueLink, Label, ProjectMember
from plane.majelan.slack.create import NO_ACCESS, NO_ACCOUNT
from plane.majelan.slack.interactive import OFFLINE_COPY
from plane.majelan.slack.models import SlackThreadLink, SlackWorkItemSource
from plane.tests.unit.majelan.slack.payloads import CHANNEL, TEAM, slack_user

# Mounted alone so the tests do not depend on how app/urls.py includes the module
pytestmark = [
    pytest.mark.django_db,
    pytest.mark.urls("plane.majelan.slack.urls"),
    pytest.mark.usefixtures("celery_eager"),
]
COMMAND, ACTION, OPTIONS = "/majelan/slack/command/", "/majelan/slack/action/", "/majelan/slack/options/"
PERMALINK = "https://slack.example/archives/C1/p100"


def sign(body, ts, secret=b"s3cret"):
    return "v0=" + hmac.new(secret, b"v0:" + str(ts).encode() + b":" + body, hashlib.sha256).hexdigest()


def post(client, path, form, signature=None):
    body = urlencode(form).encode()
    ts = int(time.time())
    headers = {"HTTP_X_SLACK_REQUEST_TIMESTAMP": str(ts), "HTTP_X_SLACK_SIGNATURE": signature or sign(body, ts)}
    return client.post(path, data=body, content_type="application/x-www-form-urlencoded", **headers)


def act(client, payload, path=ACTION):
    return post(client, path, {"payload": json.dumps(payload)})


def command():
    return {"command": "/plane", "team_id": TEAM, "channel_id": CHANNEL, "user_id": "U1", "trigger_id": "trig"}


def shortcut(text="Fix the <@U9> login"):
    return {
        "type": "message_action",
        "callback_id": "issue_shortcut",
        "trigger_id": "trig",
        "team": {"id": TEAM},
        "user": {"id": "U1"},
        "channel": {"id": CHANNEL, "name": "general"},
        "message": {"ts": "100.000", "text": text, "user": "U2"},
    }


def meta(source="shortcut", project=None):
    base = {"team": TEAM, "channel": CHANNEL, "user": "U1", "source": source, "project": project}
    if source == "shortcut":
        base.update(channel_name="general", ts="100.000", thread_ts="100.000", author="U2", permalink=None)
    return base


def selected(value):
    return {"type": "static_select", "selected_option": {"value": value} if value else None}


def change(project, action_id="project", value=None, add_as=None, source="shortcut"):
    values = {"project": {"project": selected(str(project.id))}}
    if add_as:
        values["add_as"] = {"add_as": selected(add_as)}
    view = {
        "id": "V1",
        "hash": "h1",
        "callback_id": "create_work_item",
        "private_metadata": json.dumps(meta(source)),
        "state": {"values": values},
    }
    action = {"action_id": action_id, "selected_option": {"value": value or str(project.id)}}
    return {"type": "block_actions", "team": {"id": TEAM}, "user": {"id": "U1"}, "view": view, "actions": [action]}


def submission(project, source="shortcut", **fields):
    values = {
        "project": {"project": selected(str(project.id))},
        "title": {"title": {"type": "plain_text_input", "value": fields.pop("title", "Fix the login")}},
        "description": {"description": {"type": "plain_text_input", "value": fields.pop("description", None)}},
    }
    for action_id, value in fields.items():
        if isinstance(value, list):
            options = [{"value": v} for v in value]
            values[f"{action_id}-{project.id}"] = {action_id: {"type": "multi", "selected_options": options}}
        else:
            values[f"{action_id}-{project.id}"] = {action_id: selected(value)}
    view = {
        "id": "V1",
        "callback_id": "create_work_item",
        "private_metadata": json.dumps(meta(source, str(project.id))),
        "state": {"values": values},
    }
    return {"type": "view_submission", "team": {"id": TEAM}, "user": {"id": "U1"}, "view": view}


def block_ids(view):
    return [b.get("block_id") for b in view["blocks"]]


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.MagicMock()
    for module in ("interactive", "create"):
        mocker.patch(f"plane.majelan.slack.{module}.WebClient", return_value=client)
    client.users_info.side_effect = lambda user: slack_user(create_user.email, name=f"Name {user}")
    client.chat_getPermalink.return_value = {"permalink": PERMALINK}
    return client


def opened(slack):
    return slack.views_open.call_args.kwargs["view"]


def updated(slack):
    return slack.views_update.call_args.kwargs["view"]


def test_shortcut_opens_modal_with_message_prefilled(client, slack, project):
    cache.set("majelan:slack:name:U9", "Bob")
    assert act(client, shortcut()).status_code == 200
    view = opened(slack)
    assert slack.views_open.call_args.kwargs["trigger_id"] == "trig"
    assert view["title"]["text"] == "Create a Work Item" and view["submit"]["text"] == "Create"
    assert block_ids(view) == ["project", "title", "description"]
    assert view["blocks"][0]["element"]["options"][0]["value"] == str(project.id)
    assert view["blocks"][2]["element"]["initial_value"] == "Fix the @Bob login"
    stored = json.loads(view["private_metadata"])
    assert stored["channel"] == CHANNEL and stored["ts"] == "100.000" and stored["source"] == "shortcut"


def test_project_change_updates_view(client, slack, project, states):
    Label.objects.create(project=project, workspace=project.workspace, name="bug")
    assert act(client, change(project)).status_code == 200
    assert slack.views_update.call_args.kwargs["view_id"] == "V1"
    view = updated(slack)
    suffix = f"-{project.id}"
    assert block_ids(view) == [
        "project",
        "title",
        "description",
        "labels" + suffix,
        "state" + suffix,
        "priority" + suffix,
        "assignees" + suffix,
        "thread_sync" + suffix,
    ]
    labels = {b["block_id"]: b["label"]["text"] for b in view["blocks"]}
    assert [labels[k + suffix] for k in ("labels", "state", "priority", "assignees", "thread_sync")] == [
        "Labels",
        "State",
        "Priority",
        "Assignees",
        "Thread Sync",
    ]
    priority = view["blocks"][5]["element"]["options"]
    assert [(o["text"]["text"], o["value"]) for o in priority][0] == ("Urgent", "urgent")
    assert json.loads(view["private_metadata"])["project"] == str(project.id)


def test_add_as_only_when_intake_on(client, slack, project, states):
    act(client, change(project))
    assert "add_as" not in block_ids(updated(slack))
    project.intake_view = True
    project.save()
    act(client, change(project))
    add_as = updated(slack)["blocks"][1]
    assert add_as["label"]["text"] == "Add as"
    assert [o["text"]["text"] for o in add_as["element"]["options"]] == ["Work Item", "Intake"]
    act(client, change(project, "add_as", "intake", add_as="intake"))
    assert block_ids(updated(slack)) == ["project", "add_as", "title", "description", f"priority-{project.id}"]


def test_submit_creates_work_item_with_fields(client, slack, project, states, create_user):
    label = Label.objects.create(project=project, workspace=project.workspace, name="bug")
    response = act(
        client,
        submission(
            project,
            description="Line 1\nLine <2>",
            labels=[str(label.id)],
            state=str(states["started"].id),
            priority="high",
            assignees=[str(create_user.id)],
            thread_sync=["on"],
        ),
    )
    assert response.status_code == 200 and not response.content
    issue = Issue.objects.get()
    assert (issue.name, issue.priority, issue.state_id) == ("Fix the login", "high", states["started"].id)
    assert list(issue.labels.all()) == [label] and list(issue.assignees.all()) == [create_user]
    assert issue.description_html.startswith("<p>Line 1</p><p>Line &lt;2&gt;</p>")
    assert "From Slack: #general, posted by Name U2" in issue.description_html
    assert IssueLink.objects.get(issue=issue).url == PERMALINK
    assert SlackWorkItemSource.objects.get(message_ts="100.000").issue == issue
    sync = SlackThreadLink.objects.get(issue=issue)
    assert (sync.sync, sync.team_id, sync.channel_id, sync.thread_ts) == (True, TEAM, CHANNEL, "100.000")
    # The catch-up starts after the source message instead of importing the whole thread
    assert sync.last_synced_ts == "100.000"
    posted = slack.chat_postMessage.call_args.kwargs
    assert posted["thread_ts"] == "100.000" and posted["text"].startswith("Created MJP-1 Fix the login <")


def test_submit_creates_intake_request(client, slack, project, states):
    project.intake_view = True
    project.save()
    # The bot is not in the command's channel: the confirmation goes to a DM
    slack.chat_postEphemeral.side_effect = SlackApiError("not_in_channel", {"ok": False, "error": "not_in_channel"})
    act(client, submission(project, source="command", add_as="intake", priority="urgent"))
    issue = IntakeIssue.objects.get().issue
    assert issue.state.group == "triage" and issue.priority == "urgent"
    assert not IssueLink.objects.exists() and not SlackThreadLink.objects.exists()
    dm = slack.chat_postMessage.call_args.kwargs
    assert dm["channel"] == "U1" and dm["text"].startswith("Created MJP-1")


def test_submit_without_title_answers_errors(client, slack, project):
    response = act(client, submission(project, title=" "))
    assert response.json() == {"response_action": "errors", "errors": {"title": "Enter a title."}}
    assert not Issue.objects.exists()


def test_stranger_gets_refusal(client, slack, project, create_user):
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    assert post(client, COMMAND, command()).json() == {"response_type": "ephemeral", "text": NO_ACCOUNT}
    slack.views_open.assert_not_called()
    act(client, shortcut())
    assert opened(slack)["blocks"][0]["text"]["text"] == NO_ACCOUNT
    act(client, submission(project))
    assert not Issue.objects.exists()


def test_guest_submission_is_refused(client, slack, project, create_user):
    ProjectMember.objects.filter(project=project, member=create_user).update(role=5)
    act(client, submission(project))
    assert not Issue.objects.exists()
    assert slack.chat_postEphemeral.call_args.kwargs["text"] == NO_ACCESS


def test_command_opens_modal(client, slack, project):
    assert post(client, COMMAND, command()).status_code == 200
    stored = json.loads(opened(slack)["private_metadata"])
    assert stored["source"] == "command" and stored["channel"] == CHANNEL


def test_offline_command_answers_ephemeral(client, slack, mocker):
    mocker.patch("plane.majelan.slack.interactive.plane_user", side_effect=OperationalError)
    assert post(client, COMMAND, command()).json() == {"response_type": "ephemeral", "text": OFFLINE_COPY}
    act(client, shortcut())
    assert opened(slack)["blocks"] == [{"type": "section", "text": {"type": "mrkdwn", "text": OFFLINE_COPY}}]


def test_options_filter_projects(client, slack, project):
    payload = {"type": "block_suggestion", "action_id": "project", "value": "majel", "view": change(project)["view"]}
    assert act(client, payload, OPTIONS).json()["options"][0]["value"] == str(project.id)


@pytest.mark.parametrize("path", [COMMAND, ACTION, OPTIONS])
def test_bad_signature_401(client, slack, path, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert post(client, path, command(), signature="v0=" + "0" * 64).status_code == 401
    slack.views_open.assert_not_called()


def test_404_when_off(client, monkeypatch):
    monkeypatch.delenv("MX_SLACK_SIGNING_SECRET")
    assert post(client, COMMAND, command()).status_code == 404
