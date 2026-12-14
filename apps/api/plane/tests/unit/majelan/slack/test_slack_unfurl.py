# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
from datetime import timedelta

import pytest
from django.utils import timezone

from plane.db.models import (
    Cycle,
    CycleIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueLabel,
    Label,
    Module,
    Page,
    ProjectMember,
    ProjectPage,
    User,
)
from plane.majelan.slack.events import is_trigger
from plane.majelan.slack.models import SlackEvent
from plane.majelan.slack.reply import NOT_FOUND
from plane.majelan.slack.tasks import process_slack_event
from plane.majelan.slack.unfurl import NO_ACCESS, parse
from plane.tests.unit.majelan.slack.payloads import CHANNEL, TEAM, slack_user
from plane.tests.unit.majelan.slack.test_slack_create import act

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.urls("plane.majelan.slack.urls"),
    pytest.mark.usefixtures("celery_eager"),
]
WEB = "https://plane.example"
SHARED = "500.000"


@pytest.fixture(autouse=True)
def web_url(settings):
    settings.WEB_URL = WEB


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.MagicMock()
    client.users_info.side_effect = lambda user: slack_user(create_user.email)
    for module in ("tasks", "interactive", "unfurl"):
        mocker.patch(f"plane.majelan.slack.{module}.WebClient", return_value=client)
    return client


@pytest.fixture
def item(project, states):
    issue = Issue.objects.create(
        project=project, workspace=project.workspace, name="Fix the login", state=states["backlog"]
    )
    label = Label.objects.create(project=project, workspace=project.workspace, name="Bug")
    IssueLabel.objects.create(issue=issue, label=label, project=project, workspace=project.workspace)
    return issue


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def _run(*urls):
        event = {
            "type": "link_shared",
            "user": "U1",
            "channel": CHANNEL,
            "message_ts": SHARED,
            "links": [{"domain": "plane.example", "url": u} for u in urls],
        }
        envelope = {"type": "event_callback", "team_id": TEAM, "event_id": f"Ev{len(urls)}", "event": event}
        row = SlackEvent.objects.create(event_id=envelope["event_id"], type="link_shared", payload=envelope)
        with django_capture_on_commit_callbacks(execute=True):
            process_slack_event(str(row.pk))

    return _run


def guest(project, email="guest@plane.so"):
    user = User.objects.create(email=email, username=email.split("@")[0])
    ProjectMember.objects.create(project=project, member=user, role=5, is_active=True)
    return user


def browse(issue):
    return f"{WEB}/test-workspace/browse/{issue.project.identifier}-{issue.sequence_id}/"


def unfurled(slack):
    return slack.chat_unfurl.call_args.kwargs["unfurls"]


def buttons(blocks):
    return [(e["text"]["text"], e.get("action_id")) for b in blocks if b["type"] == "actions" for e in b["elements"]]


def click(item, action_id, container=None):
    return {
        "type": "block_actions",
        "trigger_id": "trig",
        "team": {"id": TEAM},
        "user": {"id": "U1"},
        "channel": {"id": CHANNEL},
        "container": container
        or {
            "type": "message_attachment",
            "channel_id": CHANNEL,
            "message_ts": SHARED,
            "is_app_unfurl": True,
            "app_unfurl_url": browse(item),
        },
        "actions": [{"action_id": action_id, "value": str(item.id)}],
    }


def test_parse_urls():
    pid, oid = "1b2e3c4d-0000-4000-8000-000000000001", "1b2e3c4d-0000-4000-8000-000000000002"
    base = f"{WEB}/ws/projects/{pid}"
    assert parse(f"{WEB}/ws/browse/MJP-12/") == ("work_item", {"slug": "ws", "identifier": "MJP", "sequence": "12"})
    assert parse(f"{base}/issues/{oid}") == ("work_item", {"slug": "ws", "project": pid, "id": oid})
    assert parse(f"{base}/cycles/{oid}/") == ("cycle", {"slug": "ws", "project": pid, "id": oid})
    assert parse(f"{base}/modules/{oid}") == ("module", {"slug": "ws", "project": pid, "id": oid})
    assert parse(f"{base}/pages/{oid}") == ("page", {"slug": "ws", "project": pid, "id": oid})
    assert parse(f"{base}/issues")[0] == parse(f"{base}/cycles/")[0] == parse(base)[0] == "project"
    assert parse("https://evil.example/ws/browse/MJP-12/") is None
    assert parse(f"{WEB}/ws/settings/") is None
    assert is_trigger({"type": "link_shared", "user": "U1", "channel": CHANNEL})


def test_unfurl_work_item_card_buttons(slack, run, item, create_user):
    run(browse(item), "https://elsewhere.example/x")
    unfurls = unfurled(slack)
    assert list(unfurls) == [browse(item)]
    assert slack.chat_unfurl.call_args.kwargs["channel"] == CHANNEL
    assert slack.chat_unfurl.call_args.kwargs["ts"] == SHARED
    blocks = unfurls[browse(item)]["blocks"]
    assert "MJP-1" in json.dumps(blocks) and "Fix the login" in json.dumps(blocks)
    assert buttons(blocks) == [
        ("View in Plane", "view_in_plane"),
        ("Add me to Assignees", "add_me"),
        ("Edit", "edit"),
    ]


def test_no_unfurl_for_unreadable_project(slack, run, item, other_project, create_user):
    hidden = Issue.objects.create(project=other_project, workspace=other_project.workspace, name="Secret")
    cycle = Cycle.objects.create(name="Sprint", project=item.project, workspace=item.workspace, owned_by=create_user)
    cycle_url = f"{WEB}/test-workspace/projects/{item.project_id}/cycles/{cycle.id}/"
    run(browse(hidden), f"{WEB}/test-workspace/projects/{other_project.id}/issues")
    slack.chat_unfurl.assert_not_called()
    # A guest without all features sees neither the work items of others nor the cycles
    email = guest(item.project).email
    slack.users_info.side_effect = lambda user: slack_user(email)
    run(browse(item), cycle_url, "x")
    slack.chat_unfurl.assert_not_called()
    # Nor a Slack user without a Plane account
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    run(browse(item))
    slack.chat_unfurl.assert_not_called()


def test_page_preview_hides_private_content(slack, run, project, create_user):
    owner = guest(project, "owner@plane.so")

    def page(access, text):
        p = Page.objects.create(
            name=f"Page {access}",
            workspace=project.workspace,
            owned_by=owner,
            access=access,
            description_html=f"<p>{text}</p>",
        )
        ProjectPage.objects.create(project=project, page=p, workspace=project.workspace)
        return f"{WEB}/test-workspace/projects/{project.id}/pages/{p.id}"

    public, private = page(0, "x" * 150), page(1, "secret")
    run(public, private)
    unfurls = unfurled(slack)
    assert list(unfurls) == [public]
    assert "x" * 100 in json.dumps(unfurls[public]) and "x" * 101 not in json.dumps(unfurls[public])
    assert buttons(unfurls[public]["blocks"]) == [("View in Plane", "view_in_plane")]


def test_cycle_progress(slack, run, item, states, create_user):
    now = timezone.now()
    cycle = Cycle.objects.create(
        name="Sprint 1",
        project=item.project,
        workspace=item.workspace,
        owned_by=create_user,
        start_date=now - timedelta(days=1),
        end_date=now + timedelta(days=6),
    )
    done = Issue.objects.create(project=item.project, workspace=item.workspace, name="Done", state=states["completed"])
    for issue in (item, done):
        CycleIssue.objects.create(cycle=cycle, issue=issue, project=item.project, workspace=item.workspace)
    module = Module.objects.create(name="Auth", project=item.project, workspace=item.workspace, status="paused")
    project_url = f"{WEB}/test-workspace/projects/{item.project_id}"
    cycle_url, module_url = f"{project_url}/cycles/{cycle.id}/", f"{project_url}/modules/{module.id}/"
    run(cycle_url, module_url, f"{project_url}/issues")
    unfurls = unfurled(slack)
    cycle_card = json.dumps(unfurls[cycle_url])
    assert "Sprint 1" in cycle_card and "In Progress" in cycle_card and "1 of 2 done (50%)" in cycle_card
    assert "Paused" in json.dumps(unfurls[module_url]) and "0 of 0 done" in json.dumps(unfurls[module_url])
    assert buttons(unfurls[cycle_url]["blocks"]) == [("Create Work Item", "create_from_card")]
    project_card = unfurls[f"{project_url}/issues"]
    assert "*Members*\\n1" in json.dumps(project_card)
    assert buttons(project_card["blocks"]) == [
        ("View in Plane", "view_in_plane"),
        ("Create Work Item", "create_from_card"),
    ]


def test_create_from_card_preselects_project(client, slack, item):
    payload = click(item, "create_from_card")
    payload["actions"][0]["value"] = str(item.project_id)
    act(client, payload)
    view = slack.views_open.call_args.kwargs["view"]
    assert view["callback_id"] == "create_work_item"
    assert view["blocks"][0]["element"]["initial_option"]["value"] == str(item.project_id)


def test_add_me_to_assignees(client, slack, item, create_user):
    assert act(client, click(item, "add_me")).status_code == 200
    assert list(IssueAssignee.objects.filter(issue=item).values_list("assignee_id", flat=True)) == [create_user.id]
    kwargs = slack.chat_unfurl.call_args.kwargs
    assert (kwargs["channel"], kwargs["ts"], list(kwargs["unfurls"])) == (CHANNEL, SHARED, [browse(item)])
    assert create_user.display_name in json.dumps(kwargs["unfurls"])


def test_add_me_refused_for_guest_and_deleted_item(client, slack, item):
    email = guest(item.project).email
    slack.users_info.side_effect = lambda user: slack_user(email)
    act(client, click(item, "add_me"))
    assert not IssueAssignee.objects.filter(issue=item).exists()
    assert slack.chat_postEphemeral.call_args.kwargs["text"] == NO_ACCESS
    act(client, click(item, "edit"))
    assert slack.views_open.call_args.kwargs["view"]["blocks"][0]["text"]["text"] == NO_ACCESS
    item.delete()
    act(client, click(item, "add_me"))
    assert slack.chat_postEphemeral.call_args.kwargs["text"] == NOT_FOUND
    slack.chat_unfurl.assert_not_called()


def test_edit_save_changes_updates_state(client, slack, item, states, create_user, django_capture_on_commit_callbacks):
    container = {"type": "message", "channel_id": CHANNEL, "message_ts": "300.000"}
    act(client, click(item, "edit", container))
    view = slack.views_open.call_args.kwargs["view"]
    assert (view["callback_id"], view["title"]["text"], view["submit"]["text"]) == (
        "edit_work_item",
        "Edit",
        "Save Changes",
    )
    by_id = {b["block_id"]: b["element"] for b in view["blocks"]}
    assert by_id["title"]["initial_value"] == "Fix the login"
    assert by_id["state"]["initial_option"]["value"] == str(states["backlog"].id)
    values = {
        "title": {"title": {"type": "plain_text_input", "value": "Fix the login page"}},
        "state": {"state": {"type": "static_select", "selected_option": {"value": str(states["started"].id)}}},
        "priority": {"priority": {"type": "static_select", "selected_option": {"value": "none"}}},
        "assignees": {"assignees": {"type": "multi_static_select", "selected_options": []}},
    }
    submission = {
        "type": "view_submission",
        "team": {"id": TEAM},
        "user": {"id": "U1"},
        "view": {
            "id": "V1",
            "callback_id": "edit_work_item",
            "private_metadata": view["private_metadata"],
            "state": {"values": values},
        },
    }
    with django_capture_on_commit_callbacks(execute=True):
        response = act(client, submission)
    assert response.status_code == 200 and not response.content
    item.refresh_from_db()
    assert (item.name, item.state_id) == ("Fix the login page", states["started"].id)
    # Only the changed fields reach the history, as from the web
    assert set(IssueActivity.objects.filter(issue=item).values_list("field", flat=True)) == {"name", "state"}
    kwargs = slack.chat_update.call_args.kwargs
    assert (kwargs["channel"], kwargs["ts"]) == (CHANNEL, "300.000") and "In Progress" in json.dumps(kwargs["blocks"])


def test_edit_keeps_assignees_the_modal_cannot_show(client, slack, item, create_user):
    hidden = guest(item.project)
    for user in (create_user, hidden):
        IssueAssignee.objects.create(issue=item, assignee=user, project=item.project, workspace=item.workspace)
    act(client, click(item, "edit", {"type": "message", "channel_id": CHANNEL, "message_ts": "300.000"}))
    view = slack.views_open.call_args.kwargs["view"]
    picked = {b["block_id"]: b["element"] for b in view["blocks"]}["assignees"]["initial_options"]
    assert [o["value"] for o in picked] == [str(create_user.id)]

    def save(assignees):
        values = {
            "title": {"title": {"type": "plain_text_input", "value": "Fix the login"}},
            "assignees": {
                "assignees": {"type": "multi_static_select", "selected_options": [{"value": a} for a in assignees]}
            },
        }
        view_ = {"id": "V1", "callback_id": "edit_work_item", "private_metadata": view["private_metadata"]}
        view_["state"] = {"values": values}
        act(client, {"type": "view_submission", "team": {"id": TEAM}, "user": {"id": "U1"}, "view": view_})
        return set(IssueAssignee.objects.filter(issue=item).values_list("assignee_id", flat=True))

    # Saved as pre-filled: the guest is not dropped
    assert save([str(create_user.id)]) == {create_user.id, hidden.id}
    # Changed: the pick applies; like the web, the serializer keeps active members only
    assert save([]) == set()
