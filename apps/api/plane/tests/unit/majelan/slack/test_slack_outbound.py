# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import Issue, IssueActivity, IssueComment, ProjectMember, User
from plane.majelan.slack.models import (
    SlackEvent,
    SlackPostedMessage,
    SlackProjectNotification,
    SlackThreadLink,
    SlackUserConnection,
)
from plane.majelan.slack.reply import NO_ACCESS, NO_ACCOUNT, NOT_FOUND
from plane.majelan.slack.tasks import process_slack_event
from plane.majelan.slack.tokens import encrypt
from plane.tests.unit.majelan.slack.payloads import CHANNEL, TEAM, message, slack_user
from plane.tests.unit.majelan.slack.test_slack_create import act

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.urls("plane.majelan.slack.urls"),
    pytest.mark.usefixtures("celery_eager"),
]
ROOT = "100.000"
POSTED = "300.000"
NOTIFY = "C9"


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.MagicMock()
    client.chat_postMessage.return_value = {"ts": POSTED}
    client.users_info.side_effect = lambda user: slack_user(create_user.email)
    factory = mocker.MagicMock(return_value=client)
    for module in ("outbound", "sync", "tasks", "interactive", "reply"):
        mocker.patch(f"plane.majelan.slack.{module}.WebClient", factory)
    client.factory = factory
    return client


@pytest.fixture
def item(project):
    return Issue.objects.create(project=project, workspace=project.workspace, name="Fix the login")


@pytest.fixture
def teammate(project):
    user = User.objects.create(email="bob@plane.so", username="bob", display_name="bob")
    ProjectMember.objects.create(project=project, member=user, role=15, is_active=True)
    return user


def thread_link(item, sync=True, thread_ts=ROOT):
    return SlackThreadLink.objects.create(
        issue=item, project=item.project, team_id=TEAM, channel_id=CHANNEL, thread_ts=thread_ts, sync=sync
    )


def connection(item, user, slack_id="U1", token="", dm=False):
    return SlackUserConnection.objects.create(
        workspace=item.workspace,
        user=user,
        slack_user_id=slack_id,
        user_token_enc=encrypt(token) if token else "",
        dm_notifications=dm,
    )


def notifications(item, **flags):
    events = {"on_created": False, "on_state_change": False, "on_comment": False, "on_done_or_cancelled": False}
    return SlackProjectNotification.objects.create(
        workspace=item.workspace, project=item.project, channel_id=NOTIFY, channel_name="ops", **{**events, **flags}
    )


def record(kind, item, actor, requested, current=None):
    issue_activity(
        type=kind,
        requested_data=json.dumps(requested),
        current_instance=json.dumps(current) if current is not None else None,
        issue_id=str(item.id),
        actor_id=str(actor.id),
        project_id=str(item.project_id),
        epoch=0,
    )


def move(item, actor, old, new):
    record("issue.activity.updated", item, actor, {"state_id": str(new.id)}, {"state_id": str(old.id)})


def comment_on(item, actor, html="<p>Still broken</p>", **extra):
    comment = IssueComment.objects.create(
        issue=item, project=item.project, actor=actor, comment_html=html, created_by=actor, **extra
    )
    record("comment.activity.created", item, actor, {"id": str(comment.id), "comment_html": html})
    return comment


def posts(slack, channel):
    return [c.kwargs for c in slack.chat_postMessage.call_args_list if c.kwargs["channel"] == channel]


def test_plane_comment_posted_in_synced_thread(slack, item, create_user):
    thread_link(item)
    thread_link(item, sync=False, thread_ts="110.000")
    comment_on(item, create_user)
    (post,) = slack.chat_postMessage.call_args_list
    assert post.kwargs == {
        "channel": CHANNEL,
        "thread_ts": ROOT,
        "text": "Still broken",
        "username": create_user.display_name,
    }
    assert SlackPostedMessage.objects.filter(channel_id=CHANNEL, ts=POSTED).exists()


def test_slack_comment_not_echoed(slack, item, create_user):
    thread_link(item)
    notifications(item, on_comment=True)
    comment_on(item, create_user, external_source="slack", external_id=f"{CHANNEL}:150.000")
    slack.chat_postMessage.assert_not_called()
    slack.factory.assert_not_called()


def test_comment_posted_as_user_when_connected(slack, item, create_user):
    thread_link(item)
    connection(item, create_user, token="xoxp-user")
    comment_on(item, create_user)
    slack.factory.assert_called_once_with(token="xoxp-user")
    assert slack.chat_postMessage.call_args.kwargs == {"channel": CHANNEL, "thread_ts": ROOT, "text": "Still broken"}


def test_mirrored_comment_not_imported_back(slack, item, create_user, django_capture_on_commit_callbacks):
    thread_link(item)
    connection(item, create_user, token="xoxp-user")
    comment_on(item, create_user)
    # The user-token post comes back as a plain human message event, with no bot_id
    event = {"type": "message", "channel": CHANNEL, "thread_ts": ROOT, **message(POSTED, "Still broken", user="U1")}
    envelope = {"type": "event_callback", "team_id": TEAM, "event_id": "Ev1", "event": event}
    row = SlackEvent.objects.create(event_id="Ev1", type="message", payload=envelope)
    with django_capture_on_commit_callbacks(execute=True):
        process_slack_event(str(row.pk))
    assert IssueComment.objects.filter(issue=item).count() == 1


def test_comment_notification_has_reply_button(slack, item, create_user):
    notifications(item, on_comment=True)
    comment_on(item, create_user)
    (post,) = posts(slack, NOTIFY)
    assert "Still broken" in post["blocks"][0]["text"]["text"]
    assert post["blocks"][1]["elements"] == [
        {"type": "button", "text": {"type": "plain_text", "text": "Reply"}, "action_id": "reply", "value": str(item.id)}
    ]


def test_state_change_notification_channel(slack, item, create_user, states):
    thread_link(item)
    notifications(item, on_state_change=True)
    move(item, create_user, states["backlog"], states["started"])
    note = f"{create_user.display_name} changed state from Backlog to In Progress"
    assert posts(slack, CHANNEL)[0]["text"] == note
    assert posts(slack, NOTIFY)[0]["text"].startswith(note + " on <")


def test_done_notification_only_for_completed_or_cancelled(slack, item, create_user, states):
    notifications(item, on_done_or_cancelled=True)
    move(item, create_user, states["backlog"], states["started"])
    assert posts(slack, NOTIFY) == []
    move(item, create_user, states["started"], states["completed"])
    assert len(posts(slack, NOTIFY)) == 1


def test_assignment_dm_respects_toggle(slack, item, create_user, teammate):
    connection(item, teammate, slack_id="U7", dm=True)
    record("issue.activity.updated", item, create_user, {"assignee_ids": [str(teammate.id)]}, {"assignee_ids": []})
    (dm,) = posts(slack, "U7")
    assert dm["text"].startswith("You were assigned to <")
    SlackUserConnection.objects.filter(user=teammate).update(dm_notifications=False)
    record("issue.activity.updated", item, create_user, {"assignee_ids": []}, {"assignee_ids": [str(teammate.id)]})
    assert len(posts(slack, "U7")) == 1


def test_mention_dm(slack, item, create_user, teammate):
    connection(item, teammate, slack_id="U7", dm=True)
    connection(item, create_user, slack_id="U1", dm=True)
    mention = f'<mention-component entity_name="user_mention" entity_identifier="{teammate.id}"></mention-component>'
    self_mention = mention.replace(str(teammate.id), str(create_user.id))
    # Not a member of the project: the DM would leak the work item's title
    outsider = User.objects.create(email="eve@plane.so", username="eve")
    connection(item, outsider, slack_id="U8", dm=True)
    outsider_mention = mention.replace(str(teammate.id), str(outsider.id))
    comment_on(item, create_user, html=f"<p>{mention} {self_mention} {outsider_mention} look</p>")
    (dm,) = posts(slack, "U7")
    assert dm["text"].startswith(f"{create_user.display_name} mentioned you in a comment of <")
    assert [b["text"]["text"] for b in dm["blocks"][1]["elements"]] == ["View Work Item", "Reply"]
    assert posts(slack, "U1") == posts(slack, "U8") == []


def test_description_mention_dm_after_merged_edits(slack, item, create_user, teammate):
    connection(item, teammate, slack_id="U7", dm=True)
    mention = f'<mention-component entity_name="user_mention" entity_identifier="{teammate.id}"></mention-component>'
    first, second = "<p>Draft</p>", f"<p>Draft {mention}</p>"
    record("issue.activity.updated", item, create_user, {"description_html": first}, {"description_html": "<p></p>"})
    # Autosave: the same actor's next edit only bumps the previous description activity
    record("issue.activity.updated", item, create_user, {"description_html": second}, {"description_html": first})
    assert IssueActivity.objects.filter(issue=item, field="description").count() == 1
    (dm,) = posts(slack, "U7")
    assert dm["text"].startswith(f"{create_user.display_name} mentioned you in the description of <")


def test_comment_edit_mention_dm(slack, item, create_user, teammate):
    connection(item, teammate, slack_id="U7", dm=True)
    comment = comment_on(item, create_user)
    mention = f'<mention-component entity_name="user_mention" entity_identifier="{teammate.id}"></mention-component>'
    current = {"id": str(comment.id), "comment_html": "<p>x</p>"}
    record("comment.activity.updated", item, create_user, {"comment_html": f"<p>{mention} broken</p>"}, current)
    (dm,) = posts(slack, "U7")
    assert dm["text"].startswith(f"{create_user.display_name} mentioned you in a comment of <")


def test_long_comment_still_reaches_the_channel(slack, item, create_user):
    notifications(item, on_comment=True)
    comment_on(item, create_user, html=f"<p>{'a & b ' * 600}</p>")
    (post,) = posts(slack, NOTIFY)
    assert len(post["blocks"][0]["text"]["text"]) <= 3000


def test_created_notification_posts_card(slack, item, create_user):
    notifications(item, on_created=True)
    Issue.objects.filter(pk=item.pk).update(created_by=create_user)
    record("issue.activity.created", item, create_user, {"name": item.name})
    (post,) = posts(slack, NOTIFY)
    assert post["text"].startswith(f"{create_user.display_name} created <")
    assert post["blocks"][-1]["elements"][0]["text"]["text"] == "View in Plane"


def test_activities_saved_when_slack_queue_fails(mocker, item, create_user, states):
    mocker.patch("plane.majelan.slack.outbound.on_activities.delay", side_effect=RuntimeError("broker down"))
    notify = mocker.patch("plane.bgtasks.issue_activities_task.notifications")
    issue_activity(
        type="issue.activity.updated",
        requested_data=json.dumps({"state_id": str(states["started"].id)}),
        current_instance=json.dumps({"state_id": str(states["backlog"].id)}),
        issue_id=str(item.id),
        actor_id=str(create_user.id),
        project_id=str(item.project_id),
        epoch=0,
        notification=True,
    )
    assert IssueActivity.objects.filter(issue=item, field="state").exists()
    notify.delay.assert_called_once()


def click(item, user="U1"):
    return {
        "type": "block_actions",
        "trigger_id": "trig",
        "team": {"id": TEAM},
        "user": {"id": user},
        "channel": {"id": NOTIFY},
        "actions": [{"action_id": "reply", "value": str(item.id)}],
    }


def submission(item, text="Looks good"):
    view = {
        "id": "V1",
        "callback_id": "reply_comment",
        "private_metadata": json.dumps({"team": TEAM, "user": "U1", "issue": str(item.id)}),
        "state": {"values": {"comment": {"comment": {"type": "plain_text_input", "value": text}}}},
    }
    return {"type": "view_submission", "team": {"id": TEAM}, "user": {"id": "U1"}, "view": view}


def test_reply_button_creates_comment_as_user(client, slack, item, create_user):
    assert act(client, click(item)).status_code == 200
    view = slack.views_open.call_args.kwargs["view"]
    assert (view["callback_id"], view["title"]["text"]) == ("reply_comment", "Reply")
    assert act(client, submission(item)).status_code == 200
    comment = IssueComment.objects.get(issue=item)
    assert (comment.actor, comment.created_by, comment.comment_html) == (create_user, create_user, "<p>Looks good</p>")


def test_reply_refused_for_non_member(client, slack, item, create_user):
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    act(client, click(item))
    assert slack.views_open.call_args.kwargs["view"]["blocks"][0]["text"]["text"] == NO_ACCOUNT
    guest = User.objects.create(email="guest@plane.so", username="guest")
    ProjectMember.objects.create(project=item.project, member=guest, role=5, is_active=True)
    slack.users_info.side_effect = lambda user: slack_user(guest.email)
    act(client, click(item))
    assert slack.views_open.call_args.kwargs["view"]["blocks"][0]["text"]["text"] == NO_ACCESS
    act(client, submission(item))
    assert not IssueComment.objects.exists()
    assert slack.chat_postMessage.call_args.kwargs == {"channel": "U1", "text": NO_ACCESS}


def test_reply_on_deleted_work_item(client, slack, item):
    item.delete()
    act(client, submission(item))
    assert not IssueComment.all_objects.exists()
    assert slack.chat_postMessage.call_args.kwargs == {"channel": "U1", "text": NOT_FOUND}
