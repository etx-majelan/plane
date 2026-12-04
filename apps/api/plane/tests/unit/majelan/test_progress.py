# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.utils import timezone

from plane.db.models import Issue, State
from plane.majelan.progress import progress
from plane.tests.factories import ProjectFactory


@pytest.mark.unit
@pytest.mark.django_db
class TestProgress:
    def test_completion_ignores_cancelled_archived_draft_and_deleted(self):
        project = ProjectFactory(identifier="PRG")
        states = {
            group: State.objects.create(name=group, group=group, project=project, workspace=project.workspace)
            for group in ["started", "completed", "cancelled"]
        }

        def issue(group, **kwargs):
            return Issue.objects.create(
                name=group, workspace=project.workspace, project=project, state=states[group], **kwargs
            )

        issue("completed")
        issue("completed")
        issue("started")
        issue("cancelled")
        issue("completed", archived_at=timezone.now().date())
        issue("completed", is_draft=True)
        # Queryset delete: a soft delete without the related-objects celery task.
        Issue.objects.filter(id=issue("completed").id).delete()

        result = progress(Issue.all_objects.filter(project=project))

        assert result == {
            "backlog": 0,
            "unstarted": 0,
            "started": 1,
            "completed": 2,
            "cancelled": 1,
            "total": 4,
            "completion": 0.6667,
        }

    def test_empty_queryset_has_zero_completion(self):
        result = progress(Issue.objects.none())

        assert result["total"] == 0
        assert result["completion"] == 0.0
