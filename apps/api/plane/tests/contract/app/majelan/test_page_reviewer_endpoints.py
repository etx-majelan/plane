# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from django.utils import timezone

from plane.db.models import Page, ProjectMember
from plane.majelan.pages.comments import create_thread
from plane.tests.contract.app.majelan.test_github_endpoints import client_for
from plane.tests.contract.app.majelan.test_page_status_endpoints import make_page, status_url

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

P = "/api/workspaces/{slug}/projects/{pid}/pages/{page}/"


def url(page, project, tail):
    return P.format(slug=project.workspace.slug, pid=project.id, page=page.id) + tail


def act(client, page, project, action, **extra):
    return client.post(url(page, project, "review/"), {"action": action, **extra}, format="json")


def add(client, page, project, user):
    return client.post(url(page, project, "reviewers/"), {"reviewer_id": str(user.id)}, format="json")


def user_of(client):
    return client.handler._force_user


def test_add_list_remove_reviewer(session_client, project, states, create_user):
    member = client_for(project, 15, "rev")
    reviewer = user_of(member)
    page = make_page("Plan", create_user, project)
    response = add(session_client, page, project, reviewer)
    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == "draft"
    assert response.data["can_force"] is True
    assert [(r["id"], r["state"], r["active"]) for r in response.data["reviewers"]] == [
        (str(reviewer.id), "pending", True)
    ]
    assert session_client.get(url(page, project, "reviewers/")).data["reviewers"][0]["display_name"]
    response = session_client.delete(url(page, project, f"reviewers/{reviewer.id}/"))
    assert response.status_code == status.HTTP_200_OK
    assert response.data["reviewers"] == []


def test_guest_cannot_be_added(session_client, project, states, create_user):
    guest = user_of(client_for(project, 5, "guest"))
    page = make_page("Plan", create_user, project)
    response = add(session_client, page, project, guest)
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    response = session_client.post(url(page, project, "reviewers/"), {"reviewer_id": "nope"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_guest_and_unknown_action(session_client, project, states, create_user):
    guest = client_for(project, 5, "guest")
    page = make_page("Plan", create_user, project)
    assert guest.get(url(page, project, "reviewers/")).status_code == status.HTTP_403_FORBIDDEN
    assert act(session_client, page, project, "bogus").status_code == status.HTTP_400_BAD_REQUEST


def test_review_flow_over_http(session_client, project, states, create_user):
    c1, c2 = client_for(project, 15, "r1"), client_for(project, 15, "r2")
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(c1))
    add(session_client, page, project, user_of(c2))
    assert act(session_client, page, project, "ready").data["status"] == "in_review"
    assert act(c1, page, project, "request_changes").data["status"] == "changes_requested"
    assert act(session_client, page, project, "re_request").data["status"] == "in_review"
    assert act(c1, page, project, "approve").data["status"] == "in_review"
    response = act(c2, page, project, "approve")
    assert response.data["status"] == "approved"
    assert {r["state"] for r in response.data["reviewers"]} == {"approved"}
    # a non reviewer, a wrong state
    assert act(session_client, page, project, "approve").status_code == status.HTTP_403_FORBIDDEN
    assert act(c1, page, project, "approve").status_code == status.HTTP_400_BAD_REQUEST
    assert act(session_client, page, project, "draft").data["status"] == "draft"


def test_member_patch_status_with_reviewers_forbidden(project, states, create_user):
    member = client_for(project, 15, "m")
    page = make_page("Plan", create_user, project)
    add(member, page, project, user_of(client_for(project, 15, "r1")))
    response = member.patch(status_url(page, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert member.get(status_url(page, project)).data["status"] == "draft"
    response = member.patch(status_url(page, project), {"status": "draft"}, format="json")
    assert response.status_code == status.HTTP_200_OK


def test_admin_patch_approved_forces(session_client, project, states, create_user):
    admin_user = ProjectMember.objects.get(project=project, member=create_user)
    assert admin_user.role == 20
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(client_for(project, 15, "r1")))
    response = session_client.patch(status_url(page, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == "approved"
    detail = session_client.get(url(page, project, "reviewers/")).data
    assert detail["forced_by"] == str(create_user.id) and detail["can_force"] is True
    response = session_client.patch(status_url(page, project), {"status": "in_review"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_force_approved_blocked_by_open_thread(session_client, project, states, create_user):
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(client_for(project, 15, "r1")))
    create_thread(page, project.id, create_user, "q", "<p>hi</p>")
    response = act(session_client, page, project, "force_approved")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["open_threads"] == 1
    assert act(session_client, page, project, "force_rejected").data["status"] == "rejected"


def test_approval_held_by_open_thread_is_flagged(session_client, project, states, create_user):
    c1 = client_for(project, 15, "r1")
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(c1))
    act(session_client, page, project, "ready")
    create_thread(page, project.id, create_user, "q", "<p>hi</p>")
    response = act(c1, page, project, "approve")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == "in_review" and response.data["held_by_threads"] is True


def test_inactive_reviewer_listed_and_removable(session_client, project, states, create_user):
    c1 = client_for(project, 15, "r1")
    reviewer = user_of(c1)
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, reviewer)
    ProjectMember.objects.filter(project=project, member=reviewer).update(is_active=False)
    rows = session_client.get(url(page, project, "reviewers/")).data["reviewers"]
    assert [(r["id"], r["active"]) for r in rows] == [(str(reviewer.id), False)]
    assert session_client.delete(url(page, project, f"reviewers/{reviewer.id}/")).data["reviewers"] == []


def test_edited_since_approval_flag(session_client, project, states, create_user):
    c1 = client_for(project, 15, "r1")
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(c1))
    act(session_client, page, project, "ready")
    assert act(c1, page, project, "approve").data["reviewers"][0]["edited_since_approval"] is False
    Page.objects.filter(pk=page.pk).update(description_stripped="changed")
    detail = session_client.get(url(page, project, "reviewers/")).data
    assert detail["reviewers"][0]["edited_since_approval"] is True


def test_archived_and_hidden_pages(session_client, project, states, create_user):
    archived = make_page("Old", create_user, project, archived_at=timezone.now().date())
    assert act(session_client, archived, project, "ready").status_code == status.HTTP_400_BAD_REQUEST
    other = client_for(project, 15, "o")
    private = make_page("P", create_user, project, access=Page.PRIVATE_ACCESS)
    assert other.get(url(private, project, "reviewers/")).status_code == status.HTTP_404_NOT_FOUND


def test_draft_after_removing_reviewers_clears_ready(session_client, project, states, create_user):
    reviewer = user_of(client_for(project, 15, "r1"))
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, reviewer)
    act(session_client, page, project, "ready")
    session_client.delete(url(page, project, f"reviewers/{reviewer.id}/"))
    response = session_client.patch(status_url(page, project), {"status": "draft"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert add(session_client, page, project, reviewer).data["status"] == "draft"


def test_held_by_threads_only_when_in_review(session_client, project, states, create_user):
    c1 = client_for(project, 15, "r1")
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(c1))
    act(session_client, page, project, "ready")
    create_thread(page, project.id, create_user, "q", "<p>hi</p>")
    act(c1, page, project, "approve")
    assert act(session_client, page, project, "force_rejected").data["held_by_threads"] is False


def test_approve_with_title_is_not_edited(session_client, project, states, create_user):
    c1 = client_for(project, 15, "r1")
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, user_of(c1))
    act(session_client, page, project, "ready")
    response = act(c1, page, project, "approve", title="New title")
    assert response.data["reviewers"][0]["edited_since_approval"] is False


def test_removing_changes_requested_is_limited(session_client, project, states, create_user):
    c1, other = client_for(project, 15, "r1"), client_for(project, 15, "other")
    reviewer = user_of(c1)
    page = make_page("Plan", create_user, project)
    add(session_client, page, project, reviewer)
    act(session_client, page, project, "ready")
    act(c1, page, project, "request_changes")
    gone = url(page, project, f"reviewers/{reviewer.id}/")
    assert other.delete(gone).status_code == status.HTTP_403_FORBIDDEN
    assert c1.delete(gone).status_code == status.HTTP_200_OK
    add(session_client, page, project, reviewer)
    act(c1, page, project, "request_changes")
    assert session_client.delete(gone).status_code == status.HTTP_200_OK


def test_private_page_refuses_other_reviewers(session_client, project, states, create_user):
    reviewer = user_of(client_for(project, 15, "r1"))
    page = make_page("Plan", create_user, project)
    Page.objects.filter(pk=page.pk).update(access=Page.PRIVATE_ACCESS)
    assert add(session_client, page, project, reviewer).status_code == status.HTTP_400_BAD_REQUEST
    assert add(session_client, page, project, create_user).status_code == status.HTTP_200_OK
