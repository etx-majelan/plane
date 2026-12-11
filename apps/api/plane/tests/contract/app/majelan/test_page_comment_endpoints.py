# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import Page, Project
from plane.majelan.pages.automation import page_status
from plane.majelan.pages.comments import QUOTE_MAX
from plane.majelan.pages.models import PageComment, PageCommentThread
from plane.majelan.pages.reviews import add_reviewer, mark_ready, review
from plane.tests.contract.app.majelan.test_github_endpoints import client_for
from plane.tests.contract.app.majelan.test_page_status_endpoints import P, make_page
from plane.tests.unit.majelan.pages.test_comment_notifications import make_user

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

HTML = "<p>Looks good</p>"


def threads_url(page, project, thread=None, comment=None):
    url = P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/comment-threads/"
    if thread:
        url += f"{thread}/"
    if comment:
        url += f"comments/{comment}/" if comment != "all" else "comments/"
    return url


def start(client, page, project, html=HTML, quote="a span"):
    response = client.post(threads_url(page, project), {"quote": quote, "comment_html": html}, format="json")
    assert response.status_code == status.HTTP_201_CREATED, response.data
    return response.data


@pytest.fixture
def page(project, create_user):
    return make_page("Plan", create_user, project)


@pytest.fixture
def member(project):
    return client_for(project, 15, "member")


def test_member_creates_a_thread(member, project, page):
    thread = start(member, page, project)
    assert thread["quote"] == "a span"
    assert [c["comment_html"] for c in thread["comments"]] == [HTML]
    assert thread["resolved_at"] is None
    assert member.get(threads_url(page, project)).data[0]["id"] == thread["id"]


def test_quote_is_truncated(member, project, page):
    assert len(start(member, page, project, quote="x" * 900)["quote"]) == QUOTE_MAX


def test_guest_reads_but_cannot_write(member, project, page):
    Project.objects.filter(pk=project.pk).update(guest_view_all_features=True)
    guest = client_for(project, 5, "guest")
    start(member, page, project)
    assert len(guest.get(threads_url(page, project)).data) == 1
    response = guest.post(threads_url(page, project), {"quote": "q", "comment_html": HTML}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_guest_without_guest_view_all_features_cannot_read(member, project, page):
    Project.objects.filter(pk=project.pk).update(guest_view_all_features=False)
    guest = client_for(project, 5, "guest")
    start(member, page, project)
    assert guest.get(threads_url(page, project)).status_code == status.HTTP_404_NOT_FOUND


def test_private_page_of_another_user(member, project, create_user):
    page = make_page("Secret", create_user, project, access=Page.PRIVATE_ACCESS)
    assert member.get(threads_url(page, project)).status_code == status.HTTP_404_NOT_FOUND
    response = member.post(threads_url(page, project), {"quote": "q", "comment_html": HTML}, format="json")
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_archived_page_is_read_only(member, project, page):
    thread = start(member, page, project)
    comment = thread["comments"][0]["id"]
    Page.objects.filter(pk=page.pk).update(archived_at=timezone.now())
    body = {"quote": "q", "comment_html": HTML}
    assert member.post(threads_url(page, project), body, format="json").status_code == 400
    assert member.patch(threads_url(page, project, thread["id"]), {"resolved": True}, format="json").status_code == 400
    assert member.post(threads_url(page, project, thread["id"], "all"), body, format="json").status_code == 400
    assert member.patch(threads_url(page, project, thread["id"], comment), body, format="json").status_code == 400
    assert member.delete(threads_url(page, project, thread["id"], comment)).status_code == 400
    assert member.delete(threads_url(page, project, thread["id"])).status_code == 400
    assert member.get(threads_url(page, project)).status_code == 200


@pytest.mark.parametrize("html", ["", "   ", "<p></p>", "<p> </p>", None, 3])
def test_empty_comment_is_refused(member, project, page, html):
    response = member.post(threads_url(page, project), {"quote": "q", "comment_html": html}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_reply_on_a_resolved_thread(member, project, page):
    thread = start(member, page, project)
    member.patch(threads_url(page, project, thread["id"]), {"resolved": True}, format="json")
    url = threads_url(page, project, thread["id"], "all")
    response = member.post(url, {"comment_html": "<p>Ok</p>"}, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    assert len(member.get(threads_url(page, project)).data[0]["comments"]) == 2


def test_resolve_and_reopen(member, project, page, create_user):
    author = client_for(project, 15, "author")
    thread = start(author, page, project)
    url = threads_url(page, project, thread["id"])
    other = member.patch(url, {"resolved": True}, format="json")
    assert other.status_code == status.HTTP_403_FORBIDDEN
    response = author.patch(url, {"resolved": True}, format="json")
    assert response.status_code == status.HTTP_200_OK and response.data["resolved_at"]
    assert response.data["resolved_by"]
    response = author.patch(url, {"resolved": False}, format="json")
    assert response.data["resolved_at"] is None and response.data["resolved_by"] is None
    admin = client_for(project, 20, "admin")
    assert admin.patch(url, {"resolved": True}, format="json").status_code == status.HTTP_200_OK
    assert author.patch(url, {"resolved": "yes"}, format="json").status_code == status.HTTP_400_BAD_REQUEST


def test_page_owner_resolves(project, create_user, session_client):
    page = make_page("Mine", create_user, project)
    thread = start(client_for(project, 15, "author"), page, project)
    response = session_client.patch(threads_url(page, project, thread["id"]), {"resolved": True}, format="json")
    assert response.status_code == status.HTTP_200_OK


def test_resolving_last_thread_approves_reviewed_page(project, create_user, session_client):
    page = make_page("Mine", create_user, project)
    reviewer = make_user(project, "rev")
    add_reviewer(page, project.id, create_user, reviewer.id)
    mark_ready(page, project.id, create_user)
    thread = start(client_for(project, 15, "author"), page, project)
    review(page, project.id, reviewer, approve=True)
    assert page_status(page) == "in_review"
    url = threads_url(page, project, thread["id"])
    assert session_client.patch(url, {"resolved": True}, format="json").status_code == status.HTTP_200_OK
    assert page_status(page) == "approved"


def test_edit_is_author_only(member, project, page):
    thread = start(member, page, project)
    url = threads_url(page, project, thread["id"], thread["comments"][0]["id"])
    response = member.patch(url, {"comment_html": "<p>Edited</p>"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["comment_html"] == "<p>Edited</p>" and response.data["edited_at"]
    other = client_for(project, 15, "other")
    assert other.patch(url, {"comment_html": "<p>X</p>"}, format="json").status_code == status.HTTP_403_FORBIDDEN
    assert member.patch(url, {"comment_html": "<p></p>"}, format="json").status_code == status.HTTP_400_BAD_REQUEST


def test_delete_first_comment_deletes_the_thread(member, project, page):
    thread = start(member, page, project)
    reply = member.post(threads_url(page, project, thread["id"], "all"), {"comment_html": "<p>Re</p>"}, format="json")
    # A reply goes alone, the thread stays
    assert member.delete(threads_url(page, project, thread["id"], reply.data["id"])).status_code == 204
    assert len(member.get(threads_url(page, project)).data[0]["comments"]) == 1
    assert member.delete(threads_url(page, project, thread["id"], thread["comments"][0]["id"])).status_code == 204
    assert member.get(threads_url(page, project)).data == []


def test_delete_someone_elses_comment(member, project, page):
    thread = start(member, page, project)
    url = threads_url(page, project, thread["id"], thread["comments"][0]["id"])
    assert client_for(project, 15, "other").delete(url).status_code == status.HTTP_403_FORBIDDEN
    assert client_for(project, 20, "admin").delete(url).status_code == status.HTTP_204_NO_CONTENT


def test_thread_of_another_page(member, project, page, create_user):
    other_page = make_page("Other", create_user, project)
    thread = start(member, other_page, project)
    assert member.patch(threads_url(page, project, thread["id"]), {"resolved": True}, format="json").status_code == 404
    assert member.delete(threads_url(page, project, thread["id"])).status_code == status.HTTP_404_NOT_FOUND
    url = threads_url(page, project, thread["id"], thread["comments"][0]["id"])
    assert member.delete(url).status_code == status.HTTP_404_NOT_FOUND


def test_notifications_are_queued_on_commit(member, project, page, django_capture_on_commit_callbacks):
    with patch("plane.majelan.pages.comments.queue_comment_notifications") as queue:
        with django_capture_on_commit_callbacks(execute=True):
            thread = start(member, page, project)
        first = thread["comments"][0]["id"]
        queue.assert_called_once_with(first, "created", None)
        queue.reset_mock()
        with django_capture_on_commit_callbacks(execute=True):
            reply = member.post(
                threads_url(page, project, thread["id"], "all"), {"comment_html": "<p>Re</p>"}, format="json"
            )
        queue.assert_called_once_with(reply.data["id"], "replied", None)
        queue.reset_mock()
        with django_capture_on_commit_callbacks(execute=True):
            member.patch(threads_url(page, project, thread["id"], first), {"comment_html": "<p>New</p>"}, format="json")
        queue.assert_called_once_with(first, "edited", HTML)


def test_list_queries_do_not_grow_with_threads(member, project, page, django_assert_max_num_queries):
    for _ in range(3):
        start(member, page, project)
    with django_assert_max_num_queries(8):
        assert len(member.get(threads_url(page, project)).data) == 3


def test_failed_first_comment_leaves_no_thread(member, project, page):
    body = {"quote": "q", "comment_html": HTML}
    with patch.object(PageComment, "save", side_effect=RuntimeError):
        response = member.post(threads_url(page, project), body, format="json")
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert not PageCommentThread.objects.filter(page=page).exists()


def test_mention_only_comment_is_accepted(member, project, page):
    html = '<p><mention-component entity_name="user_mention" entity_identifier="%s"></mention-component></p>'
    thread = start(member, page, project, html=html % page.owned_by_id)
    assert "mention-component" in thread["comments"][0]["comment_html"]
