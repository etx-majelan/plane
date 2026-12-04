# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import datetime

import pytest
from django.db import IntegrityError, transaction

from plane.db.models import Issue, State
from plane.majelan.models import Initiative, InitiativeLabel, InitiativeState, InitiativeWorkItem
from plane.tests.factories import ProjectFactory, WorkspaceFactory


@pytest.mark.unit
@pytest.mark.django_db
class TestInitiativeModels:
    def test_default_state_is_draft(self):
        initiative = Initiative.objects.create(workspace=WorkspaceFactory(), name="I")

        assert initiative.state == InitiativeState.DRAFT == "DRAFT"

    def test_end_before_start_rejected(self):
        with pytest.raises(IntegrityError):
            Initiative.objects.create(
                workspace=WorkspaceFactory(),
                name="I",
                start_date=datetime.date(2026, 12, 4),
                end_date=datetime.date(2026, 12, 3),
            )

    def test_duplicate_live_link_rejected(self):
        initiative, issue = self._initiative_and_issue()
        InitiativeWorkItem.objects.create(initiative=initiative, issue=issue)

        with pytest.raises(IntegrityError), transaction.atomic():
            InitiativeWorkItem.objects.create(initiative=initiative, issue=issue)

    def test_relink_after_soft_delete_allowed(self):
        initiative, issue = self._initiative_and_issue()
        InitiativeWorkItem.objects.create(initiative=initiative, issue=issue).delete()

        InitiativeWorkItem.objects.create(initiative=initiative, issue=issue)

        assert InitiativeWorkItem.objects.filter(initiative=initiative, issue=issue).count() == 1
        assert InitiativeWorkItem.all_objects.filter(initiative=initiative, issue=issue).count() == 2

    def test_label_name_unique_per_workspace(self):
        workspace = WorkspaceFactory()
        InitiativeLabel.objects.create(workspace=workspace, name="Q1")
        InitiativeLabel.objects.create(workspace=WorkspaceFactory(), name="Q1")

        with pytest.raises(IntegrityError), transaction.atomic():
            InitiativeLabel.objects.create(workspace=workspace, name="Q1")

    @staticmethod
    def _initiative_and_issue():
        project = ProjectFactory(identifier="IN1")
        state = State.objects.create(name="Todo", project=project, workspace=project.workspace, group="backlog")
        issue = Issue.objects.create(name="W", workspace=project.workspace, project=project, state=state)
        return Initiative.objects.create(workspace=project.workspace, name="I"), issue
