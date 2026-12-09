# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import patch

import pytest
from rest_framework import status

from plane.db.models import EmailNotificationLog, Notification, Page, ProjectMember, User, WorkspaceMember
from plane.majelan.pages.comments import add_comment, create_thread
from plane.majelan.pages.notifications import page_comment_notifications, recipients
from plane.tests.contract.app.majelan.test_github_endpoints import client_for
from plane.tests.contract.app.majelan.test_page_status_endpoints import make_page

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def mention(user):
    return f'<p><mention-component entity_name="user_mention" entity_identifier="{user.id}"></mention-component></p>'


def make_user(project, name, role=15, active=True):
    user = User.objects.create(email=f"{name}@plane.so", username=name, first_name=name, last_name="X")
    WorkspaceMember.objects.create(workspace=project.workspace, member=user, role=role)
    ProjectMember.objects.create(project=project, member=user, role=role, is_active=active)
    return user


@pytest.fixture
def owner(create_user):
    return create_user


@pytest.fixture
def page(project, owner):
    return make_page("Plan", owner, project)


@pytest.fixture
def actor(project):
    return make_user(project, "actor")


def thread_of(page, project, actor, html="<p>hi</p>"):
    thread = create_thread(page, project.id, actor, "the quote", html)
    return thread, thread.comments.first()


def run(comment, verb, old_html=None):
    page_comment_notifications(str(comment.id), verb, old_html)


def test_mention_creates_one_notification_with_the_data_shape(project, page, actor):
    bob = make_user(project, "bob")
    thread, comment = thread_of(page, project, actor, mention(bob))
    run(comment, "created")
    row = Notification.objects.get(receiver=bob)
    assert row.sender == "in_app:page_comments:mentioned"
    assert (row.entity_name, row.entity_identifier, row.project_id) == ("page", page.id, project.id)
    assert row.triggered_by_id == actor.id
    assert row.data == {
        "page": {"id": str(page.id), "name": "Plan", "project_id": str(project.id)},
        "page_comment": {
            "thread_id": str(thread.id),
            "comment_id": str(comment.id),
            "quote": "the quote",
            "verb": "mentioned",
        },
    }
    assert row.message_html == comment.comment_html
    assert row.message_stripped == comment.comment_stripped
    assert not EmailNotificationLog.objects.exists()


def test_reply_notifies_earlier_authors_and_mention_wins(project, page, actor):
    ann, bob = make_user(project, "ann"), make_user(project, "bob")
    thread, first = thread_of(page, project, ann)
    add_comment(thread, bob, "<p>me too</p>", "replied")
    reply = add_comment(thread, actor, mention(bob), "replied")
    assert recipients(reply, "replied", None) == {str(ann.id): "replied", str(bob.id): "mentioned"}
    run(reply, "replied")
    senders = dict(Notification.objects.values_list("receiver_id", "sender"))
    assert senders == {ann.id: "in_app:page_comments:replied", bob.id: "in_app:page_comments:mentioned"}


def test_new_thread_notifies_the_page_owner(project, page, owner, actor):
    _, comment = thread_of(page, project, actor)
    assert recipients(comment, "created", None) == {str(owner.id): "created"}
    run(comment, "created")
    assert Notification.objects.get().sender == "in_app:page_comments:created"


def test_actor_is_never_notified(project, page, owner, actor):
    page.owned_by = actor
    page.save()
    thread, comment = thread_of(page, project, actor, mention(actor))
    assert recipients(comment, "created", None) == {}
    reply = add_comment(thread, actor, "<p>again</p>", "replied")
    assert recipients(reply, "replied", None) == {}


def test_private_page_notifies_only_its_owner(project, owner, actor):
    page = make_page("Secret", owner, project, access=Page.PRIVATE_ACCESS)
    bob = make_user(project, "bob")
    _, comment = thread_of(page, project, actor, mention(bob) + mention(owner))
    assert recipients(comment, "created", None) == {str(owner.id): "mentioned"}
    run(comment, "created")
    assert list(Notification.objects.values_list("receiver_id", flat=True)) == [owner.id]


def test_guest_needs_guest_view_all_features_and_a_public_page(project, page, owner, actor):
    guest = make_user(project, "guest", role=5)
    _, comment = thread_of(page, project, actor, mention(guest))
    assert recipients(comment, "created", None) == {str(owner.id): "created"}
    project.guest_view_all_features = True
    project.save()
    assert recipients(comment, "created", None)[str(guest.id)] == "mentioned"
    page.access = Page.PRIVATE_ACCESS
    page.save()
    assert str(guest.id) not in recipients(comment, "created", None)


def test_non_members_and_inactive_members_are_dropped(project, page, actor):
    gone = make_user(project, "gone", active=False)
    stranger = User.objects.create(email="s@plane.so", username="stranger")
    _, comment = thread_of(page, project, actor, mention(gone) + mention(stranger))
    assert str(gone.id) not in recipients(comment, "created", None)
    assert str(stranger.id) not in recipients(comment, "created", None)


def test_edit_notifies_only_new_mentions(project, page, owner, actor):
    ann, bob = make_user(project, "ann"), make_user(project, "bob")
    old = mention(ann)
    _, comment = thread_of(page, project, actor, old + mention(bob))
    assert recipients(comment, "edited", old) == {str(bob.id): "mentioned"}
    run(comment, "edited", old)
    assert list(Notification.objects.values_list("receiver_id", flat=True)) == [bob.id]


def test_queue_runs_the_task_on_commit(project, page, actor, django_capture_on_commit_callbacks):
    with patch("plane.majelan.pages.notifications.page_comment_notifications.delay") as delay:
        with django_capture_on_commit_callbacks(execute=True):
            thread, comment = thread_of(page, project, actor)
    delay.assert_called_once_with(str(comment.id), "created", None)


def test_list_and_unread_count_return_page_rows(project, page, owner, actor):
    _, comment = thread_of(page, project, actor)
    run(comment, "created")
    api = client_for(project, 15, "reader")
    api.force_authenticate(user=owner)
    slug = project.workspace.slug
    listed = api.get(f"/api/workspaces/{slug}/users/notifications/")
    assert listed.status_code == status.HTTP_200_OK
    assert [n["entity_name"] for n in listed.data] == ["page"]
    count = api.get(f"/api/workspaces/{slug}/users/notifications/unread/")
    assert count.data["total_unread_notifications_count"] == 1


def test_only_mentioned_recipients_get_a_slack_dm(project, page, actor):
    bob = make_user(project, "bob")
    thread, comment = thread_of(page, project, actor, mention(bob))
    with patch("plane.majelan.pages.notifications.send_mention_dms") as dms:
        run(comment, "created")
    dms.assert_called_once()
    assert dms.call_args.args[1] == [str(bob.id)]


def test_invalid_mention_ids_are_dropped(project, page, owner, actor):
    bad = '<mention-component entity_name="user_mention" entity_identifier="not-a-uuid"></mention-component>'
    _, comment = thread_of(page, project, actor, f"<p>{bad}</p>" + mention(owner))
    assert recipients(comment, "created", None) == {str(owner.id): "mentioned"}
