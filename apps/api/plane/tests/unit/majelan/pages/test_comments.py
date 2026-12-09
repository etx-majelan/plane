# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest
from django.utils import timezone

from plane.bgtasks.page_version_task import track_page_version
from plane.db.models import Page, PageVersion, ProjectPage
from plane.majelan.pages.comments import open_thread_count, strip_comment_marks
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


MARKED = '<p>a <span data-comment-thread-id="t1" style="color: red">word</span> here</p>'


def test_strip_comment_marks_keeps_children_and_other_spans():
    assert strip_comment_marks(MARKED) == "<p>a word here</p>"
    assert strip_comment_marks('<p><span style="x">k</span></p>') == '<p><span style="x">k</span></p>'
    assert strip_comment_marks(None) == ""


def versioned(project, create_user, old, new):
    page = Page.objects.create(workspace=project.workspace, name="P", owned_by=create_user, description_html=new)
    track_page_version(page.id, json.dumps({"description_html": old}), create_user.id)
    return PageVersion.objects.filter(page=page)


def test_marks_only_save_creates_no_version(project, create_user):
    assert not versioned(project, create_user, "<p>a word here</p>", MARKED).exists()


def test_real_edit_with_marks_creates_version(project, create_user):
    assert versioned(project, create_user, MARKED, MARKED.replace("here", "there")).count() == 1
