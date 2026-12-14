# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import pytest
from rest_framework import status

from plane.db.models import (
    Cycle,
    CycleIssue,
    Issue,
    IssueComment,
    IssueLabel,
    IssueLink,
    IssueSequence,
    Label,
    ProjectMember,
    State,
)
from plane.majelan.epic_type import ensure_epic_type
from plane.majelan.github.keys import resolve_keys
from plane.tests.contract.api.majelan.conftest import other_project  # noqa: F401

from .conftest import make_issue

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

MOVE = "/api/workspaces/{slug}/projects/{pid}/issues/{issue}/move/"
BROWSE = "/api/workspaces/{slug}/work-items/{key}/"


@pytest.fixture
def target(other_project, create_user):
    ProjectMember.objects.create(project=other_project, member=create_user, role=20, is_active=True)
    State.objects.create(project=other_project, workspace=other_project.workspace, name="Todo", group="unstarted")
    State.objects.create(
        project=other_project, workspace=other_project.workspace, name="Backlog", group="backlog", default=True
    )
    Label.objects.create(project=other_project, workspace=other_project.workspace, name="Fixture")
    make_issue(other_project, State.objects.get(project=other_project, name="Backlog"))  # OTH-1
    return other_project


def move(client, issue, target):
    url = MOVE.format(slug=issue.workspace.slug, pid=issue.project_id, issue=issue.id)
    return client.post(url, {"project_id": str(target.id)}, format="json")


def test_move_gives_a_new_key_and_keeps_the_old_one(session_client, mock_celery, create_user, project, states, target):
    make_issue(project, states["backlog"])  # MJP-1
    item = make_issue(project, states["unstarted"])  # MJP-2, the old project's highest number
    IssueComment.objects.create(issue=item, project=project, workspace=project.workspace, comment_html="<p>c</p>")
    IssueLink.objects.create(issue=item, project=project, workspace=project.workspace, url="https://example.com")
    cycle = Cycle.objects.create(name="C", project=project, workspace=project.workspace, owned_by=create_user)
    CycleIssue.objects.create(cycle=cycle, issue=item, project=project, workspace=project.workspace)

    response = move(session_client, item, target)

    assert response.status_code == status.HTTP_200_OK, response.content
    assert response.json()["key"] == "OTH-2" and response.json()["old_key"] == "MJP-2"
    item.refresh_from_db()
    assert (item.project_id, item.sequence_id, item.state.name) == (target.id, 2, "Todo")
    assert list(IssueLabel.objects.filter(issue=item).values_list("label__project_id", flat=True)) == [target.id]
    assert IssueComment.objects.get(issue=item).project_id == target.id
    assert IssueLink.objects.get(issue=item).project_id == target.id
    assert not CycleIssue.objects.filter(issue=item).exists()
    assert resolve_keys(item.workspace.slug, ["MJP-2", "OTH-2"]) == {"MJP-2": item, "OTH-2": item}

    # The old number stays reserved
    assert make_issue(project, states["backlog"]).sequence_id == 3

    # The old key opens the moved item
    response = session_client.get(BROWSE.format(slug=item.workspace.slug, key="MJP-2"))
    assert response.status_code == status.HTTP_200_OK, response.content
    assert (response.json()["id"], response.json()["project_id"]) == (str(item.id), str(target.id))


def test_old_key_checks_membership_of_the_new_project(session_client, mock_celery, project, states, target):
    item = make_issue(project, states["backlog"])
    assert move(session_client, item, target).status_code == status.HTTP_200_OK
    ProjectMember.objects.filter(project=target).update(is_active=False)

    response = session_client.get(BROWSE.format(slug=item.workspace.slug, key="MJP-1"))
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_refused_without_target_membership(session_client, mock_celery, project, states, other_project):
    item = make_issue(project, states["backlog"])
    assert move(session_client, item, other_project).status_code == status.HTTP_400_BAD_REQUEST
    item.refresh_from_db()
    assert item.project_id == project.id


def test_refused_when_no_label_survives(session_client, mock_celery, project, states, target):
    item = make_issue(project, states["backlog"])
    Label.objects.filter(project=target).delete()
    assert move(session_client, item, target).status_code == status.HTTP_400_BAD_REQUEST
    assert not IssueSequence.objects.filter(issue=item, project=target).exists()


def test_epic_needs_epics_in_the_target(session_client, mock_celery, project, states, target):
    item = make_issue(project, states["backlog"], type=ensure_epic_type(project))
    assert move(session_client, item, target).status_code == status.HTTP_400_BAD_REQUEST

    epic_type = ensure_epic_type(target)
    assert move(session_client, item, target).status_code == status.HTTP_200_OK
    assert Issue.objects.get(pk=item.id).type_id == epic_type.id


def test_move_back_keeps_the_first_key(session_client, mock_celery, project, states, target):
    item = make_issue(project, states["backlog"])  # MJP-1
    assert move(session_client, item, target).status_code == status.HTTP_200_OK
    item.refresh_from_db()
    assert move(session_client, item, project).status_code == status.HTTP_200_OK
    item.refresh_from_db()
    assert item.sequence_id == 2
    assert resolve_keys(item.workspace.slug, ["MJP-1", "OTH-2", "MJP-2"]) == {
        "MJP-1": item,
        "OTH-2": item,
        "MJP-2": item,
    }


def test_refused_with_parent_or_children(session_client, mock_celery, project, states, target):
    parent = make_issue(project, states["backlog"])
    child = make_issue(project, states["backlog"], parent=parent)
    assert move(session_client, child, target).status_code == status.HTTP_400_BAD_REQUEST
    assert move(session_client, parent, target).status_code == status.HTTP_400_BAD_REQUEST
