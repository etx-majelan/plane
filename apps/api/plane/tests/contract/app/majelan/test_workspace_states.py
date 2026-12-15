# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from rest_framework import status

from plane.db.models import Issue, Project, State
from plane.majelan.github.automation import effective_mapping
from plane.majelan.github.models import GitProjectSettings
from plane.majelan.models import ProjectStateLink, WorkspaceState
from plane.tests.contract.api.majelan.conftest import celery_eager, other_project, project, states  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

WS = "/api/workspaces/{slug}/majelan/states/"


def ws_url(project, template=None):
    return WS.format(slug=project.workspace.slug) + (f"{template.id}/" if template else "")


def names(project):
    return list(State.objects.filter(project=project).order_by("sequence").values_list("name", flat=True))


def copy(template, project):
    return ProjectStateLink.objects.get(template=template, project=project).state


@pytest.fixture
def template(session_client, project, states, other_project):
    """Todo as first template state: links the project's Todo, creates one in the other project"""
    response = session_client.post(
        ws_url(project), {"name": "Todo", "color": "#111111", "group": "unstarted", "sequence": 25000}, format="json"
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    return WorkspaceState.objects.get(pk=response.json()["id"])


def test_create_links_or_copies_in_every_project(project, states, other_project, template):
    assert template.default
    assert copy(template, project) == states["unstarted"]
    states["unstarted"].refresh_from_db()
    assert states["unstarted"].color == "#111111" and states["unstarted"].default
    assert not State.objects.get(pk=states["backlog"].pk).default
    other = copy(template, other_project)
    assert (other.name, other.group, other.sequence, other.slug, other.default) == (
        "Todo",
        "unstarted",
        25000,
        "todo",
        True,
    )


def test_new_state_without_sequence_goes_last(session_client, project, other_project, template):
    sequences = []
    for name in ("Alpha", "Beta"):
        response = session_client.post(
            ws_url(project), {"name": name, "color": "#123456", "group": "started"}, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        new = WorkspaceState.objects.get(pk=response.json()["id"])
        assert copy(new, project).sequence == copy(new, other_project).sequence == new.sequence
        sequences.append(new.sequence)
    assert sequences == [40000, 55000]


def test_edits_propagate(session_client, project, other_project, template):
    response = session_client.post(
        ws_url(project), {"name": "Review", "color": "#222222", "group": "started", "sequence": 40000}, format="json"
    )
    review = WorkspaceState.objects.get(pk=response.json()["id"])
    assert not review.default

    response = session_client.patch(
        ws_url(project, review),
        {"name": "In review", "color": "#333333", "group": "completed", "sequence": 1000, "description": "D"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    for p in (project, other_project):
        state = copy(review, p)
        assert (state.name, state.slug, state.color, state.group, state.sequence, state.description) == (
            "In review",
            "in-review",
            "#333333",
            "completed",
            1000,
            "D",
        )

    assert session_client.patch(ws_url(project, review), {"default": True}, format="json").status_code == 200
    for p in (project, other_project):
        assert list(State.objects.filter(project=p, default=True)) == [copy(review, p)]
    assert not WorkspaceState.objects.get(pk=template.pk).default


def test_rename_onto_a_project_state_is_refused(session_client, project, states, template):
    response = session_client.patch(ws_url(project, template), {"name": "backlog"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "MJP" in response.json()["error"]
    assert WorkspaceState.objects.get(pk=template.pk).name == "Todo"
    assert copy(template, project).name == "Todo"


def test_link_with_a_group_change_on_a_used_state_is_refused(session_client, project, states, template):
    Issue.objects.create(name="I", project=project, workspace=project.workspace, state=states["started"])
    response = session_client.post(ws_url(project), {"name": "in progress", "color": "#1", "group": "completed"})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not WorkspaceState.objects.filter(name__iexact="in progress").exists()


def test_delete(session_client, project, other_project, template, celery_eager):
    response = session_client.post(ws_url(project), {"name": "Gone", "color": "#1", "group": "started"})
    gone = WorkspaceState.objects.get(pk=response.json()["id"])
    used = copy(gone, project)
    issue = Issue.objects.create(name="I", project=project, workspace=project.workspace, state=used)

    assert session_client.delete(ws_url(project, template)).status_code == 400  # the default one
    assert session_client.delete(ws_url(project, gone)).status_code == 400  # holds an item
    issue.delete(soft=False)
    assert session_client.delete(ws_url(project, gone)).status_code == 204
    assert not WorkspaceState.objects.filter(pk=gone.pk).exists()
    assert "Gone" not in names(project) + names(other_project)


def test_project_state_writes_are_refused_once_imposed(session_client, api_key_client, project, states, template):
    app = f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/states/"
    v1 = f"/api/v1/workspaces/{project.workspace.slug}/projects/{project.id}/states/"
    state = states["backlog"]
    for response in (
        session_client.post(app, {"name": "X", "color": "#1", "group": "started"}),
        session_client.patch(f"{app}{state.id}/", {"color": "#2"}),
        session_client.post(f"{app}{state.id}/mark-default/"),
        session_client.delete(f"{app}{state.id}/"),
        api_key_client.post(v1, {"name": "X", "color": "#1", "group": "started"}),
        api_key_client.patch(f"{v1}{state.id}/", {"color": "#2"}),
        api_key_client.delete(f"{v1}{state.id}/"),
    ):
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.content
        assert "Workspace settings" in response.json()["error"]
    assert session_client.get(app).status_code == 200


def test_project_state_writes_stay_open_without_template(session_client, project, states):
    app = f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/states/"
    assert session_client.patch(f"{app}{states['backlog'].id}/", {"color": "#2"}).status_code == 200


@pytest.mark.parametrize("prefix,client_name", [("/api/", "session_client"), ("/api/v1/", "api_key_client")])
def test_new_project_takes_the_template(request, project, template, celery_eager, prefix, client_name):
    client = request.getfixturevalue(client_name)
    response = client.post(
        f"{prefix}workspaces/{project.workspace.slug}/projects/", {"name": "New", "identifier": "NEW"}, format="json"
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    new = Project.objects.get(identifier="NEW")
    assert names(new) == ["Todo"]
    assert State.triage_objects.filter(project=new).exists()
    assert copy(template, new).default


def test_backfill(project, states, other_project, create_user):
    extra = State.objects.create(name="Parked", project=other_project, workspace=project.workspace, group="backlog")
    done = State.objects.create(name="done", project=other_project, workspace=project.workspace, group="completed")
    # The source project lists Merged before Done: the other project's deploy target must stay its Done
    State.objects.create(name="Merged", project=project, workspace=project.workspace, group="completed")
    State.objects.filter(project=project, name="Merged").update(sequence=500)
    assert effective_mapping(other_project)["production"] == str(done.id)
    args = ["workspace_states_backfill", "--workspace", project.workspace.slug, "--from-project", "MJP"]

    out = StringIO()
    call_command(*args, stdout=out)
    assert "Dry run" in out.getvalue() and "EXTRA (left in place) Parked" in out.getvalue()
    assert not WorkspaceState.objects.exists() and not ProjectStateLink.objects.exists()

    call_command(*args, "--apply", "--as-user", create_user.email, stdout=StringIO())
    templates = list(WorkspaceState.objects.order_by("sequence").values_list("name", flat=True))
    assert templates == names(project) == ["Merged", "Backlog", "Todo", "In Progress", "Done", "Cancelled"]
    assert set(names(other_project)) == set(templates) | {"Parked"}
    assert copy(WorkspaceState.objects.get(name="Done"), other_project) == done
    assert State.objects.get(pk=done.pk).name == "Done"
    assert State.objects.filter(pk=extra.pk).exists()
    backlog = WorkspaceState.objects.get(name="Backlog")
    assert backlog.default and backlog.created_by == create_user and copy(backlog, other_project).default
    assert effective_mapping(other_project)["production"] == str(done.id)
    assert GitProjectSettings.objects.filter(project=other_project).exists()
    assert not GitProjectSettings.objects.filter(project=project).exists()

    out = StringIO()
    call_command(*args, "--apply", stdout=out)
    assert out.getvalue().count("link 0, create 0, update 0") == 2
    assert "mapping stored" not in out.getvalue()


def test_backfill_stops_on_conflict(project, states, other_project):
    State.objects.create(name="todo", project=other_project, workspace=project.workspace, group="started")
    Issue.objects.create(
        name="I", project=other_project, workspace=project.workspace, state=State.objects.get(project=other_project)
    )
    with pytest.raises(CommandError):
        call_command(
            "workspace_states_backfill",
            "--workspace",
            project.workspace.slug,
            "--from-project",
            "MJP",
            "--apply",
            stdout=StringIO(),
        )
    assert not WorkspaceState.objects.exists()
