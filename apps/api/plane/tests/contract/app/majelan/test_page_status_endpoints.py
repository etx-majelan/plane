# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework import status

from plane.db.models import Issue, Page, ProjectPage, State
from plane.majelan.pages.automation import set_status
from plane.majelan.pages.models import PageCommentThread
from plane.tests.contract.app.majelan.test_github_endpoints import client_for

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

P = "/api/workspaces/{slug}/projects/{pid}/"


def status_url(page, project):
    return P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/status/"


def pages_url(issue):
    return P.format(slug=issue.workspace.slug, pid=issue.project_id) + f"issues/{issue.id}/pages/"


def mapping_url(project):
    return P.format(slug=project.workspace.slug, pid=project.id) + "page-status/"


def make_page(name, owner, project, body="<p></p>", **kwargs):
    page = Page.objects.create(workspace=project.workspace, name=name, owned_by=owner, description_html=body, **kwargs)
    ProjectPage.objects.create(project=project, page=page, workspace=project.workspace)
    return page


@pytest.fixture
def issue(project, states):
    return Issue.objects.create(name="Plan", workspace=project.workspace, project=project, state=states["backlog"])


def test_status_get_and_patch(session_client, project, states, issue, create_user):
    page = make_page(f"MJP-{issue.sequence_id} plan", create_user, project)
    response = session_client.get(status_url(page, project))
    assert response.status_code == status.HTTP_200_OK
    assert response.data == {
        "status": "draft",
        "work_items": [
            {
                "id": str(issue.id),
                "project_id": str(project.id),
                "sequence_id": issue.sequence_id,
                "name": "Plan",
                "state_id": str(states["backlog"].id),
            }
        ],
    }
    response = session_client.patch(status_url(page, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == "approved"
    assert response.data["work_items"][0]["state_id"] == str(states["completed"].id)


def test_status_follows_the_sent_title(session_client, project, states, issue, create_user):
    page = make_page("Plan", create_user, project)
    key = f"MJP-{issue.sequence_id}"
    assert session_client.get(status_url(page, project)).data["work_items"] == []
    response = session_client.get(status_url(page, project), {"title": f"{key} plan"})
    assert [item["id"] for item in response.data["work_items"]] == [str(issue.id)]
    response = session_client.patch(status_url(page, project), {"status": "approved", "title": key}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["work_items"][0]["state_id"] == str(states["completed"].id)
    response = session_client.patch(status_url(page, project), {"status": "rejected", "title": 42}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_guest_gets_403(project, states, issue, create_user):
    guest = client_for(project, 5, "guest")
    page = make_page("Plan", create_user, project)
    assert guest.get(status_url(page, project)).status_code == status.HTTP_403_FORBIDDEN
    assert guest.get(pages_url(issue)).status_code == status.HTTP_403_FORBIDDEN
    assert guest.get(mapping_url(project)).status_code == status.HTTP_403_FORBIDDEN


def test_private_page_of_another_user(project, states, issue, create_user):
    member = client_for(project, 15, "member")
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project, access=Page.PRIVATE_ACCESS)
    assert member.get(status_url(page, project)).status_code == status.HTTP_404_NOT_FOUND
    assert member.get(pages_url(issue)).data == []


def test_archived_page_refuses_status(session_client, project, states, create_user):
    archived = make_page("Old", create_user, project, archived_at=timezone.now().date())
    response = session_client.patch(status_url(archived, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    locked = make_page("Locked", create_user, project, is_locked=True)
    response = session_client.patch(status_url(locked, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_200_OK


def test_unknown_status_is_400(session_client, project, states, create_user):
    page = make_page("Plan", create_user, project)
    response = session_client.patch(status_url(page, project), {"status": "done"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_mapping_patch_validates(session_client, project, other_project, states):
    member = client_for(project, 15, "member")
    url = mapping_url(project)
    assert member.patch(url, {"state_mapping": {}}, format="json").status_code == status.HTTP_403_FORBIDDEN
    response = session_client.patch(url, {"state_mapping": {"merged": None}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {"error": "state_mapping maps page statuses to state ids or null"}
    foreign = State.objects.create(name="X", project=other_project, workspace=other_project.workspace, group="started")
    response = session_client.patch(url, {"state_mapping": {"in_review": str(foreign.id)}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    review = State.objects.create(name="Waiting review", project=project, workspace=project.workspace, group="started")
    response = session_client.patch(url, {"state_mapping": {"in_review": str(review.id)}}, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert member.get(url).data["state_mapping"] == {
        "draft": str(states["started"].id),
        "in_review": str(review.id),
        "changes_requested": None,
        "approved": str(states["completed"].id),
        "rejected": str(states["cancelled"].id),
    }


def test_pages_section_lists_citations(session_client, project, states, issue, create_user):
    key = f"MJP-{issue.sequence_id}"
    cited = make_page("Roadmap", create_user, project, body=f"<p>See {key.lower()}.</p>")
    driving = make_page(f"{key} plan", create_user, project)
    make_page("Unrelated", create_user, project)
    set_status(driving, "in_review", create_user)
    with CaptureQueriesContext(connection) as queries:
        response = session_client.get(pages_url(issue))
    assert response.status_code == status.HTTP_200_OK
    scans = [query["sql"] for query in queries.captured_queries if '"pages"."description_html"' in query["sql"]]
    assert len(scans) == 1 and "DISTINCT" not in scans[0]
    assert response.data == [
        {"id": str(driving.id), "name": f"{key} plan", "status": "in_review", "drives": True},
        {"id": str(cited.id), "name": "Roadmap", "status": "draft", "drives": False},
    ]


def test_pages_section_ignores_longer_keys(session_client, project, states, issue, create_user):
    make_page("Roadmap", create_user, project, body=f"<p>MJP-{issue.sequence_id}0</p>")
    assert session_client.get(pages_url(issue)).data == []


def test_rename_moves_nothing(session_client, project, states, issue, create_user):
    page = make_page("Plan", create_user, project)
    url = P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/"
    response = session_client.patch(url, {"name": f"MJP-{issue.sequence_id} plan"}, format="json")
    assert response.status_code == status.HTTP_200_OK
    issue.refresh_from_db()
    assert issue.state_id == states["backlog"].id


def open_threads(page, project, count):
    for _ in range(count):
        PageCommentThread.objects.create(page=page, project=project, workspace=project.workspace, quote="q")


def test_approved_refused_with_open_threads(session_client, project, states, issue, create_user):
    page = make_page(f"MJP-{issue.sequence_id} plan", create_user, project)
    open_threads(page, project, 2)
    response = session_client.patch(status_url(page, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {"error": "Resolve the page's open discussions first", "open_threads": 2}
    assert session_client.get(status_url(page, project)).data["status"] == "draft"
    issue.refresh_from_db()
    assert issue.state_id == states["backlog"].id


def test_rejected_allowed_with_open_threads(session_client, project, states, create_user):
    page = make_page("Plan", create_user, project)
    open_threads(page, project, 1)
    response = session_client.patch(status_url(page, project), {"status": "rejected"}, format="json")
    assert response.status_code == status.HTTP_200_OK


def test_approved_after_resolving(session_client, project, states, create_user):
    page = make_page("Plan", create_user, project)
    open_threads(page, project, 1)
    PageCommentThread.objects.filter(page=page).update(resolved_at=timezone.now())
    response = session_client.patch(status_url(page, project), {"status": "approved"}, format="json")
    assert response.status_code == status.HTTP_200_OK
