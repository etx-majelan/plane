# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.db import InterfaceError, OperationalError
from django.utils import timezone

from plane.db.models import Issue, IssueComment
from plane.majelan.slack.events import is_trigger
from plane.majelan.slack.models import SlackEvent, SlackInstallation, SlackThreadLink
from plane.majelan.slack.sync import catch_up
from plane.majelan.slack.tasks import process_slack_event
from plane.majelan.slack.tokens import encrypt
from plane.tests.unit.majelan.slack.payloads import CHANNEL, TEAM, message, slack_user

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("celery_eager")]
ROOT = "100.000"


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.MagicMock()
    for module in ("tasks", "sync"):
        mocker.patch(f"plane.majelan.slack.{module}.WebClient", return_value=client)
    client.users_info.side_effect = lambda user: slack_user(create_user.email, name=f"Name {user}")
    return client


@pytest.fixture
def activity(mocker):
    return mocker.patch("plane.majelan.slack.sync.issue_activity")


@pytest.fixture
def item(project):
    return Issue.objects.create(project=project, workspace=project.workspace, name="Fix the login")


def thread_link(item, sync=True, **extra):
    return SlackThreadLink.objects.create(
        issue=item, project=item.project, team_id=TEAM, channel_id=CHANNEL, thread_ts=ROOT, sync=sync, **extra
    )


def reply(ts="150.000", text="Still broken", user="U2", event_id="Ev9"):
    event = {"type": "message", "channel": CHANNEL, "thread_ts": ROOT, **message(ts, text, user=user)}
    return {"type": "event_callback", "team_id": TEAM, "event_id": event_id, "event": event}


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def _run(envelope):
        row = SlackEvent.objects.create(event_id=envelope["event_id"], type="message", payload=envelope)
        with django_capture_on_commit_callbacks(execute=True):
            process_slack_event(str(row.pk))
        row.refresh_from_db()
        return row

    return _run


def test_only_threaded_human_replies_are_triggers():
    event = reply()["event"]
    assert is_trigger(event)
    assert not is_trigger({**event, "thread_ts": None})
    assert not is_trigger({**event, "ts": ROOT})
    assert not is_trigger({**event, "subtype": "message_changed"})
    assert not is_trigger({**event, "bot_id": "B1"})
    assert not is_trigger({**event, "channel": "D1"})
    assert is_trigger({**event, "subtype": "thread_broadcast"})


def test_reply_in_synced_thread_becomes_comment(slack, activity, item, run, create_user):
    link = thread_link(item)
    row = run(reply(text="Still <@U3> broken"))
    comment = IssueComment.objects.get()
    assert (comment.issue, comment.actor, comment.created_by) == (item, create_user, create_user)
    assert (comment.external_source, comment.external_id) == ("slack", f"{CHANNEL}:150.000")
    assert comment.comment_html == "<p>Still @Name U3 broken</p>"
    kwargs = activity.delay.call_args.kwargs
    assert (kwargs["type"], kwargs["actor_id"], kwargs["notification"]) == (
        "comment.activity.created",
        str(create_user.id),
        True,
    )
    assert row.error == ""
    # Only the catch-up moves the cursor, so replies missed while the database was down stay reachable
    link.refresh_from_db()
    assert link.last_synced_ts == ""


def test_unsynced_thread_ignored(slack, activity, item, run):
    thread_link(item, sync=False)
    run(reply())
    assert not IssueComment.objects.exists()
    activity.delay.assert_not_called()


def test_same_ts_imported_once(slack, activity, item, run):
    thread_link(item)
    run(reply(event_id="Ev1"))
    run(reply(event_id="Ev2"))
    assert IssueComment.objects.count() == 1


def test_stranger_posts_as_installer_with_prefix(slack, activity, item, run, create_user):
    thread_link(item)
    SlackInstallation.objects.create(
        workspace=item.workspace, team_id=TEAM, bot_token_enc=encrypt("xoxb-installed"), installed_by=create_user
    )
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com", name="Grace")
    run(reply(text="From outside"))
    comment = IssueComment.objects.get()
    assert comment.actor == create_user
    assert comment.comment_html == "<p><strong>Grace on Slack</strong>: From outside</p>"


def test_deleted_issue_is_skipped(slack, activity, item, run):
    thread_link(item)
    item.delete()
    row = run(reply())
    assert not IssueComment.all_objects.exists()
    assert row.error == ""


def test_catch_up_imports_missed_replies(slack, activity, item, create_user):
    link = thread_link(item, last_synced_ts="120.000")
    IssueComment.objects.create(
        issue=item,
        project=item.project,
        comment_html="<p>known</p>",
        external_source="slack",
        external_id=f"{CHANNEL}:120.000",
    )
    stale = thread_link(
        Issue.objects.create(project=item.project, workspace=item.workspace, name="Old"), last_synced_ts="1.000"
    )
    SlackThreadLink.objects.filter(pk=stale.pk).update(updated_at=timezone.now() - timedelta(days=15))
    slack.conversations_replies.return_value = {
        "messages": [
            message(ROOT, "root", thread_ts=ROOT),
            message("120.000", "known", thread_ts=ROOT),
            message("130.000", "bot", thread_ts=ROOT, bot_id="B1"),
            message("140.000", "edited", thread_ts=ROOT, subtype="message_changed"),
            message("150.000", "missed", thread_ts=ROOT),
            message("160.000", "missed too", thread_ts=ROOT),
        ]
    }
    catch_up()
    slack.conversations_replies.assert_called_once_with(channel=CHANNEL, ts=ROOT, oldest="120.000", limit=200)
    assert sorted(IssueComment.objects.values_list("external_id", flat=True)) == [
        f"{CHANNEL}:120.000",
        f"{CHANNEL}:150.000",
        f"{CHANNEL}:160.000",
    ]
    link.refresh_from_db()
    assert link.last_synced_ts == "160.000"


def test_catch_up_survives_a_failing_thread(slack, activity, item):
    thread_link(item)
    thread_link(Issue.objects.create(project=item.project, workspace=item.workspace, name="Other"))
    slack.conversations_replies.side_effect = [
        RuntimeError("not_in_channel"),
        {"messages": [message("150.000", "reply", thread_ts=ROOT)]},
    ]
    catch_up()
    assert IssueComment.objects.count() == 1


@pytest.mark.parametrize("error", [OperationalError, InterfaceError])
def test_catch_up_returns_quietly_when_the_database_is_stopped(slack, mocker, error):
    mocker.patch("plane.majelan.slack.sync.synced_links", side_effect=error)
    logged = mocker.patch("plane.majelan.slack.sync.log_exception")
    catch_up()
    logged.assert_not_called()
    slack.conversations_replies.assert_not_called()
