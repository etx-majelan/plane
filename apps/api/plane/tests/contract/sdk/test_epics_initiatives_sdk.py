# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import importlib.metadata
import importlib.util
import sys
from types import SimpleNamespace
from unittest import mock

import pytest

from plane.db.models import DEFAULT_STATES, Issue, Label, Project, ProjectMember, State, StateGroup


def _load_sdk():
    """Import plane-sdk, whose top-level package is also named `plane`, without shadowing the Django app."""
    try:
        init = importlib.metadata.distribution("plane-sdk").locate_file("plane/__init__.py")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("plane-sdk is not installed (run with uv run --with plane-sdk==0.3.3)", allow_module_level=True)

    def pop_plane():
        names = [name for name in sys.modules if name == "plane" or name.startswith("plane.")]
        return {name: sys.modules.pop(name) for name in names}

    django_plane = pop_plane()
    try:
        spec = importlib.util.spec_from_file_location("plane", init, submodule_search_locations=[str(init.parent)])
        sys.modules["plane"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        m = sys.modules
        return SimpleNamespace(
            PlaneClient=module.PlaneClient,
            HttpError=m["plane.errors"].HttpError,
            AddEpicWorkItems=m["plane.models.epics"].AddEpicWorkItems,
            CreateEpic=m["plane.models.epics"].CreateEpic,
            UpdateEpic=m["plane.models.epics"].UpdateEpic,
            CreateInitiative=m["plane.models.initiatives"].CreateInitiative,
            UpdateInitiative=m["plane.models.initiatives"].UpdateInitiative,
            CreateInitiativeLabel=m["plane.models.initiatives"].CreateInitiativeLabel,
            CreatePage=m["plane.models.pages"].CreatePage,
            UpdatePage=m["plane.models.pages"].UpdatePage,
            ProjectFeature=m["plane.models.projects"].ProjectFeature,
            CreateWorkItemType=m["plane.models.work_item_types"].CreateWorkItemType,
        )
    finally:
        pop_plane()
        sys.modules.update(django_plane)


sdk = _load_sdk()


@pytest.fixture(autouse=True)
def no_side_effects(mock_celery):
    with mock.patch("plane.majelan.api.epics.base_host", return_value="http://testserver"):
        yield


@pytest.fixture
def project(workspace, create_user):
    project = Project.objects.create(name="SDK Project", identifier="SDK", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def states(project):
    return {
        s["group"]: State.objects.create(project=project, workspace=project.workspace, **s)
        for s in DEFAULT_STATES
        if s["group"] != StateGroup.TRIAGE.value and s["name"] != "Discovery"
    }


@pytest.fixture
def client(plane_server, api_token):
    return sdk.PlaneClient(base_url=plane_server.url, api_key=api_token.token)


def make_issue(project, state, name="W"):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state)


@pytest.mark.contract
@pytest.mark.django_db(transaction=True)
class TestPlaneSdk:
    def test_features(self, client, workspace, project):
        assert client.workspaces.get_features(workspace.slug).initiatives is False
        assert client.projects.get_features(workspace.slug, str(project.id)).epics is False

        updated = client.projects.update_features(workspace.slug, str(project.id), sdk.ProjectFeature(epics=True))

        assert updated.epics is True
        assert client.projects.get_features(workspace.slug, str(project.id)).epics is True

    def test_create_epic_work_item_type(self, client, workspace, project):
        created = client.work_item_types.create(workspace.slug, str(project.id), sdk.CreateWorkItemType(name="Epic"))

        assert created.is_epic is True
        listed = client.work_item_types.list(workspace.slug, str(project.id))
        assert [(t.id, t.is_epic) for t in listed if t.name == "Epic"] == [(created.id, True)]

    def test_epics(self, client, workspace, project, states, create_user):
        slug, pid = workspace.slug, str(project.id)
        client.projects.update_features(slug, pid, sdk.ProjectFeature(epics=True))
        label = Label.objects.create(name="L", project=project, workspace=workspace)
        state_id, user_id, label_id = str(states["started"].id), str(create_user.id), str(label.id)

        epic = client.epics.create(
            slug, pid, sdk.CreateEpic(name="E1", state_id=state_id, assignee_ids=[user_id], label_ids=[label_id])
        )

        assert (epic.name, epic.state, epic.assignees, epic.labels) == ("E1", state_id, [user_id], [label_id])
        assert client.epics.retrieve(slug, pid, epic.id).name == "E1"
        assert client.epics.update(slug, pid, epic.id, sdk.UpdateEpic(name="E2")).name == "E2"
        assert [e.id for e in client.epics.list(slug, pid).results] == [epic.id]

        child = make_issue(project, states["backlog"])
        added = client.epics.add_issues(slug, pid, epic.id, sdk.AddEpicWorkItems(work_item_ids=[str(child.id)]))
        assert [i.id for i in added] == [str(child.id)]
        assert [i.id for i in client.epics.list_issues(slug, pid, epic.id).results] == [str(child.id)]

        client.epics.delete(slug, pid, epic.id)
        assert client.epics.list(slug, pid).results == []
        with pytest.raises(sdk.HttpError) as error:
            client.epics.retrieve(slug, pid, epic.id)
        assert error.value.status_code == 404

    def test_initiatives(self, client, workspace, project, states):
        slug = workspace.slug
        initiative = client.initiatives.create(slug, sdk.CreateInitiative(name="I1", state="ACTIVE"))

        assert initiative.state.value == "ACTIVE"
        assert client.initiatives.retrieve(slug, initiative.id).name == "I1"
        assert client.initiatives.update(slug, initiative.id, sdk.UpdateInitiative(name="I2")).name == "I2"
        assert [i.id for i in client.initiatives.list(slug).results] == [initiative.id]

        pid = str(project.id)
        assert [p.id for p in client.initiatives.projects.add(slug, initiative.id, [pid])] == [pid]
        assert [p.id for p in client.initiatives.projects.list(slug, initiative.id).results] == [pid]
        client.initiatives.projects.remove(slug, initiative.id, [pid])
        assert client.initiatives.projects.list(slug, initiative.id).results == []

        item = str(make_issue(project, states["backlog"]).id)
        # The MCP removes before every add, so the first remove targets an unlinked id.
        client.initiatives.work_items.remove(slug, initiative.id, [item])
        assert [w.id for w in client.initiatives.work_items.add(slug, initiative.id, [item])] == [item]
        assert [w.id for w in client.initiatives.work_items.list(slug, initiative.id).results] == [item]
        client.initiatives.work_items.remove(slug, initiative.id, [item])
        assert client.initiatives.work_items.list(slug, initiative.id).results == []

        label = client.initiatives.labels.create(slug, sdk.CreateInitiativeLabel(name="Q1", color="#f00"))
        assert [lb.id for lb in client.initiatives.labels.list(slug).results] == [label.id]
        added = client.initiatives.labels.add_labels(slug, initiative.id, [label.id])
        assert [lb.id for lb in added] == [label.id]
        assert [lb.id for lb in client.initiatives.labels.list_labels(slug, initiative.id).results] == [label.id]
        client.initiatives.labels.remove_labels(slug, initiative.id, [label.id])
        assert client.initiatives.labels.list_labels(slug, initiative.id).results == []

        client.initiatives.delete(slug, initiative.id)
        assert client.initiatives.list(slug).results == []
