# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone
from slack_sdk.errors import SlackApiError

from plane.db.models import Issue, IssueLink, ProjectMember
from plane.majelan.slack.models import SlackChannelLink, SlackEvent, SlackWorkItemSource
from plane.majelan.slack.tasks import process_slack_event, purge_slack_events, requeue_unprocessed_events
from plane.tests.unit.majelan.slack.payloads import CHANNEL, mention, message, reaction, slack_user

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("celery_eager")]
PERMALINK = "https://slack.example/archives/C1/p100"


@pytest.fixture
def slack(mocker, create_user):
    client = mocker.patch("plane.majelan.slack.tasks.WebClient").return_value
    client.users_info.side_effect = lambda user: slack_user(create_user.email, name=f"Name {user}")
    client.conversations_info.return_value = {"channel": {"name": "general"}}
    client.chat_getPermalink.return_value = {"permalink": PERMALINK}
    client.conversations_history.return_value = {"messages": [message("100.000", "Fix the login\nmore detail")]}
    return client


@pytest.fixture
def linked(project):
    return SlackChannelLink.objects.create(
        workspace=project.workspace, project=project, channel_id=CHANNEL, channel_name="general"
    )


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def _run(envelope):
        row, _ = SlackEvent.objects.get_or_create(
            event_id=envelope["event_id"], defaults={"type": envelope["event"]["type"], "payload": envelope}
        )
        with django_capture_on_commit_callbacks(execute=True):
            process_slack_event(str(row.pk))
        row.refresh_from_db()
        return row

    return _run


def ephemerals(slack):
    return [c.kwargs["text"] for c in slack.chat_postEphemeral.call_args_list]


def test_reaction_creates_item_in_linked_project(slack, linked, run, create_user, states):
    row = run(reaction())
    issue = Issue.objects.get()
    assert issue.name == "Fix the login"
    assert issue.created_by == create_user
    assert issue.state.default
    link = IssueLink.objects.get(issue=issue)
    assert (link.title, link.url) == ("Slack thread", PERMALINK)
    (post,) = slack.chat_postMessage.call_args_list
    assert "MJP-" in post.kwargs["text"] and post.kwargs["thread_ts"] == "100.000"
    assert row.processed_at and row.error == ""
    assert SlackWorkItemSource.objects.get().issue == issue


def test_description_ends_with_the_slack_footer(slack, linked, run):
    run(reaction())
    html = Issue.objects.get().description_html
    # Plane's sanitizer adds rel attributes to links.
    assert "<p>From Slack: #general, posted by Name U2. <a" in html and html.endswith(f"{PERMALINK}</a></p>")


def test_footer_survives_a_failed_channel_lookup(slack, run, create_user, other_project):
    ProjectMember.objects.create(project=other_project, member=create_user, role=15, is_active=True)
    slack.conversations_info.side_effect = SlackApiError("nope", {"error": "channel_not_found"})
    slack.conversations_replies.return_value = {"messages": [message("100.000", "root")]}
    run(mention("<@UBOT> oth Elsewhere"))
    assert "<p>From Slack, posted by Name U2. " in Issue.objects.get().description_html


def test_reaction_on_thread_reply(slack, linked, run):
    slack.conversations_history.return_value = {"messages": [message("90.000", "parent")]}
    slack.conversations_replies.return_value = {
        "messages": [message("90.000", "parent"), message("100.000", "the reply", thread_ts="90.000")]
    }
    run(reaction(ts="100.000"))
    assert "limit" not in slack.conversations_replies.call_args.kwargs
    assert Issue.objects.get().name == "the reply"
    assert SlackWorkItemSource.objects.get().message_ts == "100.000"
    assert slack.chat_postMessage.call_args.kwargs["thread_ts"] == "90.000"


def test_mention_builds_description_from_thread(slack, linked, run):
    slack.conversations_replies.return_value = {
        "messages": [
            message("100.000", "first"),
            message("110.000", "bot noise", bot_id="B1"),
            message("120.000", "second"),
            message("200.000", "<@UBOT> do it"),
        ]
    }
    run(mention("<@UBOT> do it"))
    issue = Issue.objects.get()
    assert issue.name == "do it"
    assert issue.description_html.count("<p>") == 3  # two messages and the footer
    assert "first" in issue.description_html and "second" in issue.description_html
    assert "bot noise" not in issue.description_html and "do it" not in issue.description_html


def test_mention_identifier_targets_other_project(slack, linked, run, create_user, other_project):
    ProjectMember.objects.create(project=other_project, member=create_user, role=15, is_active=True)
    slack.conversations_replies.return_value = {"messages": [message("100.000", "root")]}
    run(mention("<@UBOT> oth Elsewhere"))
    issue = Issue.objects.get()
    assert issue.project == other_project and issue.name == "Elsewhere"
    assert len(ephemerals(slack)) == 1 and "OTH-" in ephemerals(slack)[0]
    assert slack.reactions_add.call_args.kwargs["name"] == "white_check_mark"
    slack.chat_postMessage.assert_not_called()


def test_mention_word_not_identifier(slack, linked, run, project):
    slack.conversations_replies.return_value = {"messages": [message("100.000", "root")]}
    run(mention("<@UBOT> Bug in the login"))
    issue = Issue.objects.get()
    assert issue.project == project and issue.name == "Bug in the login"


def test_second_trigger_replies_existing(slack, linked, run):
    run(reaction(event_id="Ev1"))
    run(reaction(event_id="Ev9"))
    issue = Issue.objects.get()
    (text,) = ephemerals(slack)
    assert f"MJP-{issue.sequence_id}" in text and "already" in text
    assert slack.chat_postMessage.call_count == 1


def test_deleted_item_allows_new_one(slack, linked, run):
    run(reaction(event_id="Ev1"))
    Issue.objects.get().delete()
    run(reaction(event_id="Ev9"))
    assert Issue.objects.count() == 1
    assert Issue.all_objects.count() == 2
    source = SlackWorkItemSource.objects.get()
    assert source.issue == Issue.objects.get()


def test_guest_creates_nothing(slack, linked, run, create_user, project):
    ProjectMember.objects.filter(member=create_user).update(role=5)
    run(reaction())
    assert not Issue.objects.exists()
    assert len(ephemerals(slack)) == 1


def test_unknown_email_creates_nothing(slack, linked, run):
    slack.users_info.side_effect = lambda user: slack_user("nobody@example.com")
    run(reaction())
    assert not Issue.objects.exists()
    assert "No Plane account" in ephemerals(slack)[0]


def test_unlinked_channel_creates_nothing(slack, run):
    run(reaction())
    assert not Issue.objects.exists()
    assert "not linked" in ephemerals(slack)[0]


def test_mention_outside_thread_usage_hint(slack, linked, run):
    run(mention("<@UBOT> hello", thread_ts=None))
    assert not Issue.objects.exists()
    assert len(ephemerals(slack)) == 1


def test_reply_failure_keeps_item(slack, linked, run):
    slack.chat_postMessage.side_effect = SlackApiError("boom", {"error": "channel_not_found"})
    row = run(reaction())
    assert Issue.objects.count() == 1
    assert row.processed_at and row.error == ""


def test_processing_twice_posts_once(slack, linked, run, django_capture_on_commit_callbacks):
    row = run(reaction())
    with django_capture_on_commit_callbacks(execute=True):
        process_slack_event(str(row.pk))
    assert Issue.objects.count() == 1
    assert slack.conversations_history.call_count == 1
    assert slack.chat_postMessage.call_count == 1
    assert not slack.chat_postEphemeral.called


def test_channel_linked_to_archived_project_creates_nothing(slack, linked, run, project):
    project.archived_at = timezone.now()
    project.save()
    run(reaction())
    assert not Issue.objects.exists()
    assert "not linked" in ephemerals(slack)[0]


def test_error_is_stored_and_reported(slack, linked, run):
    slack.conversations_history.side_effect = RuntimeError("down")
    row = run(reaction())
    assert row.processed_at and "down" in row.error
    assert len(ephemerals(slack)) == 1


def test_purge_slack_events():
    old = SlackEvent.objects.create(event_id="old", type="app_mention", payload={})
    SlackEvent.objects.create(event_id="new", type="app_mention", payload={})
    SlackEvent.objects.filter(pk=old.pk).update(created_at=timezone.now() - timezone.timedelta(days=31))
    purge_slack_events()
    assert list(SlackEvent.objects.values_list("event_id", flat=True)) == ["new"]


def test_sweeper_requeues_only_old_unprocessed_events(mocker):
    delay = mocker.patch("plane.majelan.slack.tasks.process_slack_event.delay")
    now = timezone.now()
    ids = {}
    for name, age, done in [
        ("stuck", 10, False),
        ("fresh", 1, False),
        ("done", 10, True),
        ("ancient", 60 * 24 * 40, False),
    ]:
        row = SlackEvent.objects.create(
            event_id=name, type="reaction_added", payload={}, processed_at=now if done else None
        )
        SlackEvent.objects.filter(pk=row.pk).update(created_at=now - timedelta(minutes=age))
        ids[name] = str(row.pk)
    requeue_unprocessed_events()
    delay.assert_called_once_with(ids["stuck"])


def test_sweeper_does_nothing_when_off(mocker, monkeypatch):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN")
    delay = mocker.patch("plane.majelan.slack.tasks.process_slack_event.delay")
    requeue_unprocessed_events()
    delay.assert_not_called()
