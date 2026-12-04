# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue, IssueType, State
from plane.db.models.issue_type import ProjectIssueType
from plane.majelan.epic_type import EPIC_TYPE_NAME, disable_epics, ensure_epic_type, epic_queryset, get_epic_type
from plane.tests.factories import ProjectFactory, WorkspaceFactory


@pytest.mark.unit
@pytest.mark.django_db
class TestEpicType:
    def test_ensure_epic_type_is_idempotent(self):
        project = ProjectFactory(identifier="EP1")

        first = ensure_epic_type(project)
        second = ensure_epic_type(project)

        assert first.id == second.id
        types = IssueType.objects.filter(workspace=project.workspace, name=EPIC_TYPE_NAME)
        assert types.count() == 1
        assert types.get().is_epic
        project.refresh_from_db()
        assert project.is_issue_type_enabled

    def test_epic_type_is_per_project(self):
        workspace = WorkspaceFactory()
        one = ProjectFactory(workspace=workspace, identifier="EP1")
        two = ProjectFactory(workspace=workspace, identifier="EP2")

        assert ensure_epic_type(one).id != ensure_epic_type(two).id
        assert IssueType.objects.filter(workspace=workspace, is_epic=True).count() == 2

    def test_get_epic_type_none_when_off(self):
        assert get_epic_type(ProjectFactory(identifier="EP1")) is None

    def test_disable_epics_removes_the_type(self):
        project = ProjectFactory(identifier="EP1")
        epic_type = ensure_epic_type(project)

        assert disable_epics(project) is True
        assert get_epic_type(project) is None
        assert not IssueType.objects.filter(id=epic_type.id).exists()
        assert not ProjectIssueType.objects.filter(project=project).exists()

    def test_disable_epics_refused_while_epics_exist(self):
        project = ProjectFactory(identifier="EP1")
        epic_type = ensure_epic_type(project)
        state = State.objects.create(name="Todo", project=project, workspace=project.workspace, group="backlog")
        Issue.objects.create(name="E", workspace=project.workspace, project=project, state=state, type=epic_type)

        assert list(epic_queryset(project).values_list("name", flat=True)) == ["E"]
        assert disable_epics(project) is False
        assert get_epic_type(project) == epic_type
