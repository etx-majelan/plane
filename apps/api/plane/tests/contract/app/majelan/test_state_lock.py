# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The state of a work item the GitHub connector drives is locked against changes by hand (INFRA-123)"""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueLabel, Label, ProjectMember, State, User, WorkspaceMember
from plane.db.models.api import APIToken
from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GitProjectSettings
from plane.majelan.state_lock import state_lock
from plane.tests.contract.app.majelan.test_github_endpoints import client_for, dev_url
from plane.tests.unit.majelan.github import payloads
from plane.tests.unit.majelan.github.conftest import gh, github_env, paginate, private_key_pem  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

APP = "/api/workspaces/{slug}/projects/{pid}/issues/{id}/"
V1 = "/api/v1/workspaces/{slug}/projects/{pid}/work-items/{id}/"


@pytest.fixture
def in_review(project, states):
    """A started state after In Progress, mapped to review_requested"""
    state = State.objects.create(name="In review", project=project, workspace=project.workspace, group="started")
    State.objects.filter(id=state.id).update(sequence=states["started"].sequence + 1000)
    GitProjectSettings.objects.create(project=project, state_mapping={"review_requested": str(state.id)})
    return state


@pytest.fixture
def issue(project, states):
    """MJP-1, labelled so that an update passes the required label check"""
    workspace = project.workspace
    issue = Issue.objects.create(name="Add export", workspace=workspace, project=project, state=states["backlog"])
    label = Label.objects.create(name="Feature", project=project, workspace=workspace)
    IssueLabel.objects.create(issue=issue, label=label, project=project, workspace=workspace)
    return issue


@pytest.fixture
def member(project):
    return client_for(project, 15, "member")


def handle(action, minute, **pr):
    payload = payloads.pull_request(title="MJP-1 Add export", updated_at=f"2026-12-07T10:{minute:02d}:00Z", **pr)
    HANDLERS["pull_request"](get_config(), {"action": action, "pull_request": payload, "repository": payloads.repo()})


def to_review(issue):
    handle("opened", 0)
    handle("review_requested", 1)
    issue.refresh_from_db()


def move(api, issue, state, **extra):
    url = APP.format(slug=issue.workspace.slug, pid=issue.project_id, id=issue.id)
    return api.patch(url, {"state_id": str(state.id), **extra}, format="json")


def test_member_cannot_move_back_while_in_review(member, session_client, issue, states, in_review):
    to_review(issue)
    assert (issue.state_id, state_lock(issue)) == (in_review.id, "github")

    response = move(member, issue, states["started"])

    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.content
    assert "GitHub drives it" in response.json()["state_id"][0]
    assert response.json()["state_lock"] == ["github"]
    issue.refresh_from_db()
    assert issue.state_id == in_review.id
    assert session_client.get(dev_url(issue)).json()["state_lock"] == "github"


def test_member_refused_in_public_api(project, issue, states, in_review):
    to_review(issue)
    user = User.objects.create(email="bot@plane.so", username="bot", first_name="X", last_name="X")
    WorkspaceMember.objects.create(workspace=project.workspace, member=user, role=15)
    ProjectMember.objects.create(project=project, member=user, role=15, is_active=True)
    api = APIClient()
    api.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=user, label="t", token="member-token").token)

    url = V1.format(slug=issue.workspace.slug, pid=issue.project_id, id=issue.id)
    response = api.patch(url, {"state": str(states["started"].id)}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.content
    assert "GitHub drives it" in response.json()["state"][0]


def test_admin_overrides(session_client, issue, states, in_review):
    to_review(issue)

    assert move(session_client, issue, states["started"]).status_code == status.HTTP_204_NO_CONTENT
    issue.refresh_from_db()
    assert issue.state_id == states["started"].id


def test_connector_still_moves_forward(issue, states, in_review, paginate):  # noqa: F811
    to_review(issue)

    handle("closed", 2, state="closed", merged=True, merge_commit_sha="m" * 40)

    issue.refresh_from_db()
    assert issue.state_id == states["completed"].id


def test_other_edits_keep_the_locked_state(member, issue, in_review):
    to_review(issue)

    assert move(member, issue, in_review, priority="high").status_code == status.HTTP_204_NO_CONTENT


def test_free_without_pull_request_or_before_review(member, issue, states, in_review):
    assert move(member, issue, states["started"]).status_code == status.HTTP_204_NO_CONTENT
    handle("opened", 0)
    issue.refresh_from_db()
    assert state_lock(issue) is None
    assert move(member, issue, states["unstarted"]).status_code == status.HTTP_204_NO_CONTENT


def test_closed_pull_request_frees_the_state(member, issue, states, in_review):
    to_review(issue)

    handle("closed", 2, state="closed")

    assert state_lock(issue) is None
    assert move(member, issue, states["started"]).status_code == status.HTTP_204_NO_CONTENT


def test_key_dropped_from_title_frees_the_state(member, issue, states, in_review):
    to_review(issue)

    HANDLERS["pull_request"](
        get_config(),
        {
            "action": "edited",
            "pull_request": payloads.pull_request(title="Add export", updated_at="2026-12-07T10:02:00Z"),
            "repository": payloads.repo(),
        },
    )

    assert state_lock(issue) is None
    assert move(member, issue, states["started"]).status_code == status.HTTP_204_NO_CONTENT
