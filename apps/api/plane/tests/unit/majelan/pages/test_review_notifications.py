# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import patch

import pytest

from plane.db.models import EmailNotificationLog, Notification, Page
from plane.majelan.pages.review_notifications import page_review_notifications, queue_review_notifications
from plane.tests.contract.app.majelan.test_page_status_endpoints import make_page
from plane.tests.unit.majelan.pages.test_comment_notifications import make_user

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def owner(create_user):
    return create_user


@pytest.fixture
def page(project, owner):
    return make_page("Plan", owner, project)


def run(page, project, actor, notify):
    page_review_notifications(str(page.id), str(project.id), str(actor.id), [[v, str(u)] for v, u in notify])


def test_review_requested_rows(project, page, owner):
    r1 = make_user(project, "r1")
    run(page, project, owner, [("review_requested", r1.id)])
    row = Notification.objects.get()
    assert row.receiver == r1 and row.triggered_by == owner
    assert row.sender == "in_app:page_reviews:review_requested"
    assert (row.entity_name, row.entity_identifier, row.project_id) == ("page", page.id, project.id)
    assert row.data == {
        "page": {"id": str(page.id), "name": "Plan", "project_id": str(project.id)},
        "page_review": {"verb": "review_requested"},
    }
    assert not EmailNotificationLog.objects.exists()


def test_actor_never_notified(project, page, owner):
    run(page, project, owner, [("approved", owner.id)])
    assert not Notification.objects.exists()


def test_receiver_without_access_skipped(project, owner):
    other = make_user(project, "other")
    private = make_page("Secret", owner, project, access=Page.PRIVATE_ACCESS)
    run(private, project, owner, [("review_requested", other.id)])
    assert not Notification.objects.exists()


def test_queue_skips_empty_notify(project, page, owner, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        queue_review_notifications(page, project.id, owner, [])
    assert callbacks == []


def test_queue_enqueues_on_commit_only(project, page, owner, django_capture_on_commit_callbacks):
    r1 = make_user(project, "r1")
    with patch.object(page_review_notifications, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            queue_review_notifications(page, project.id, owner, [("review_requested", r1.id)])
            delay.assert_not_called()
        assert len(callbacks) == 1
        callbacks[0]()
    delay.assert_called_once_with(str(page.id), str(project.id), str(owner.id), [["review_requested", str(r1.id)]])
