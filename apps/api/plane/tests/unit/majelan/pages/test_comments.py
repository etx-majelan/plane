# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.utils import timezone

from plane.db.models import Page, ProjectPage
from plane.majelan.pages.comments import open_thread_count
from plane.majelan.pages.models import PageCommentThread

pytestmark = pytest.mark.django_db


def test_open_thread_count_ignores_resolved_and_deleted(project, create_user):
    ws = project.workspace
    page = Page.objects.create(workspace=ws, name="P", owned_by=create_user, description_html="<p></p>")
    ProjectPage.objects.create(project=project, page=page, workspace=ws)
    threads = [PageCommentThread.objects.create(page=page, project=project, workspace=ws, quote="q") for _ in range(3)]
    assert all(t.is_open for t in threads)
    PageCommentThread.objects.filter(id=threads[1].id).update(resolved_at=timezone.now())
    PageCommentThread.objects.filter(id=threads[2].id).update(deleted_at=timezone.now())
    assert open_thread_count(page) == 1
