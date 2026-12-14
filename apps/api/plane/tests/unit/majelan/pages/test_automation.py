# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from plane.db.models import Issue, IssueActivity, Page, ProjectMember, ProjectPage, State
from plane.majelan.pages.automation import STATUSES, default_mapping, page_status, set_status, title_work_items
from plane.majelan.pages.models import PageStatusSettings

pytestmark = pytest.mark.django_db


def make_issue(project, state):
    return Issue.objects.create(name="W", workspace=project.workspace, project=project, state=state)


def make_state(project, group, sequence):
    state = State.all_state_objects.create(
        name=f"{group}-{sequence}", project=project, workspace=project.workspace, group=group
    )
    # State.save picks its own sequence on creation.
    State.all_state_objects.filter(id=state.id).update(sequence=sequence)
    state.refresh_from_db()
    return state


def make_page(name, owner, *projects, body="<p></p>"):
    page = Page.objects.create(workspace=projects[0].workspace, name=name, owned_by=owner, description_html=body)
    for project in projects:
        ProjectPage.objects.create(project=project, page=page, workspace=project.workspace)
    return page


def state_of(issue):
    issue.refresh_from_db()
    return issue.state_id


def test_default_mapping(project, states):
    assert default_mapping(project) == {
        "draft": str(states["started"].id),
        "in_review": None,
        "changes_requested": None,
        "approved": str(states["completed"].id),
        "rejected": str(states["cancelled"].id),
    }


def test_default_mapping_has_changes_requested(project, states):
    assert default_mapping(project)["changes_requested"] is None
    assert list(STATUSES) == ["draft", "in_review", "changes_requested", "approved", "rejected"]


def test_status_moves_title_items(project, states, create_user):
    issue = make_issue(project, states["backlog"])
    page = make_page(f"MJP-{issue.sequence_id} plan", create_user, project)
    assert page_status(page) == "draft"
    assert set_status(page, "approved", create_user) == [issue.id]
    assert state_of(issue) == states["completed"].id
    assert page_status(page) == "approved"


def test_in_review_moves_nothing_by_default(project, states, create_user):
    issue = make_issue(project, states["started"])
    page = make_page(f"MJP-{issue.sequence_id} plan", create_user, project)
    assert set_status(page, "in_review", create_user) == []
    assert page_status(page) == "in_review"


def test_rejected_cancels_open_and_keeps_done(project, states, create_user):
    open_issue, done = make_issue(project, states["started"]), make_issue(project, states["backlog"])
    rejected = make_page(f"MJP-{open_issue.sequence_id}", create_user, project)
    assert set_status(rejected, "rejected", create_user) == [open_issue.id]
    assert state_of(open_issue) == states["cancelled"].id
    approved = make_page(f"MJP-{done.sequence_id}", create_user, project)
    set_status(approved, "approved", create_user)
    assert set_status(approved, "rejected", create_user) == []
    assert state_of(done) == states["completed"].id


def test_back_move_only_from_in_review(project, states, create_user):
    review = make_state(project, "started", states["started"].sequence + 1)
    PageStatusSettings.objects.create(project=project, state_mapping={"in_review": str(review.id)})
    issue = make_issue(project, states["started"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    assert set_status(page, "in_review", create_user) == [issue.id]
    assert set_status(page, "draft", create_user) == [issue.id]
    assert state_of(issue) == states["started"].id
    set_status(page, "in_review", create_user)
    set_status(page, "approved", create_user)
    assert set_status(page, "draft", create_user) == []


def test_back_move_needs_a_review_state(project, states, create_user):
    issue = make_issue(project, states["started"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    assert set_status(page, "in_review", create_user) == []
    assert set_status(page, "draft", create_user) == []
    assert state_of(issue) == states["started"].id


def test_same_status_moves_nothing(project, states, create_user):
    issue = make_issue(project, states["started"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    set_status(page, "rejected", create_user)
    Issue.objects.filter(id=issue.id).update(state=states["started"])
    assert set_status(page, "rejected", create_user) == []
    assert state_of(issue) == states["started"].id


def test_body_keys_move_nothing(project, states, create_user):
    issue = make_issue(project, states["backlog"])
    page = make_page("Plan", create_user, project, body=f"<p>MJP-{issue.sequence_id}</p>")
    assert set_status(page, "approved", create_user) == []
    assert state_of(issue) == states["backlog"].id


def test_title_keys_of_page_projects_only(project, states, other_project, create_user):
    make_state(other_project, "cancelled", 1)
    issue = make_issue(project, states["started"])
    other_started = make_state(other_project, "started", 2)
    other = make_issue(other_project, other_started)
    title = f"MJP-{issue.sequence_id} OTH-{other.sequence_id}"
    assert set_status(make_page(title, create_user, project), "rejected", create_user) == [issue.id]
    assert state_of(other) == other_started.id
    ProjectMember.objects.create(project=other_project, member=create_user, role=15, is_active=True)
    shared = make_page(title, create_user, project, other_project)
    Issue.objects.filter(id=issue.id).update(state=states["started"])
    assert set(set_status(shared, "rejected", create_user)) == {issue.id, other.id}


def test_title_keys_of_projects_the_user_cannot_edit(project, states, other_project, create_user):
    make_state(other_project, "cancelled", 1)
    other_started = make_state(other_project, "started", 2)
    other = make_issue(other_project, other_started)
    shared = make_page(f"OTH-{other.sequence_id}", create_user, project, other_project)
    assert title_work_items(shared, create_user) == []
    ProjectMember.objects.create(project=other_project, member=create_user, role=5, is_active=True)
    assert title_work_items(shared, create_user) == []
    assert set_status(shared, "rejected", create_user) == []
    assert state_of(other) == other_started.id


def test_draft_moves_unstarted_items_forward(project, states, create_user):
    issue = make_issue(project, states["backlog"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    set_status(page, "in_review", create_user)
    assert set_status(page, "draft", create_user) == [issue.id]
    assert state_of(issue) == states["started"].id


def test_deleted_mapped_state_moves_nothing(project, states, create_user):
    gone = make_state(project, "completed", 999)
    PageStatusSettings.objects.create(project=project, state_mapping={"approved": str(gone.id)})
    State.all_state_objects.filter(id=gone.id).update(deleted_at=timezone.now())
    issue = make_issue(project, states["backlog"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    assert set_status(page, "approved", create_user) == []


def test_history_names_the_user(project, states, create_user, celery_eager):
    issue = make_issue(project, states["backlog"])
    page = make_page(f"MJP-{issue.sequence_id}", create_user, project)
    set_status(page, "approved", create_user)
    assert IssueActivity.objects.get(issue=issue, field="state").actor == create_user


def test_status_locks_the_page_and_moves_the_sent_title(project, states, create_user):
    stored, sent = make_issue(project, states["backlog"]), make_issue(project, states["backlog"])
    page = make_page(f"MJP-{stored.sequence_id}", create_user, project)
    with CaptureQueriesContext(connection) as queries:
        assert set_status(page, "approved", create_user, f"MJP-{sent.sequence_id}") == [sent.id]
    assert any("FOR UPDATE" in query["sql"] for query in queries.captured_queries)
    assert state_of(stored) == states["backlog"].id


def discovery_state(project):
    state = make_state(project, "backlog", 20000)
    State.all_state_objects.filter(id=state.id).update(name="Discovery")
    return state


def test_approving_discovery_page_moves_to_todo(project, states, create_user):
    issue = make_issue(project, discovery_state(project))
    other = make_issue(project, states["backlog"])
    page = make_page(f"MJP-{issue.sequence_id} MJP-{other.sequence_id} discovery", create_user, project)
    assert set_status(page, "in_review", create_user) == []
    assert set(set_status(page, "approved", create_user)) == {issue.id, other.id}
    assert state_of(issue) == states["unstarted"].id
    assert state_of(other) == states["completed"].id


def test_discovery_item_stays_on_draft_and_review(project, states, create_user):
    discovery = discovery_state(project)
    issue = make_issue(project, discovery)
    PageStatusSettings.objects.create(project=project, state_mapping={"in_review": str(states["started"].id)})
    page = make_page(f"MJP-{issue.sequence_id} discovery", create_user, project)
    assert set_status(page, "in_review", create_user) == []
    assert set_status(page, "draft", create_user) == []
    assert state_of(issue) == discovery.id


def test_rejecting_discovery_page_cancels(project, states, create_user):
    issue = make_issue(project, discovery_state(project))
    page = make_page(f"MJP-{issue.sequence_id} discovery", create_user, project)
    assert set_status(page, "rejected", create_user) == [issue.id]
    assert state_of(issue) == states["cancelled"].id
