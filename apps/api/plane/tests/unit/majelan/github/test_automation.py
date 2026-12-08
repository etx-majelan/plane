# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import threading

import pytest
from django.db import connection

from plane.db.models import Issue, IssueActivity, State
from plane.majelan.github import automation
from plane.majelan.github.automation import advance, bot_user, default_mapping, effective_mapping
from plane.majelan.github.models import GitProjectSettings

pytestmark = pytest.mark.django_db


def make_issue(project, state):
    return Issue.objects.create(name="W", workspace=project.workspace, project=project, state=state)


def make_state(project, group, sequence, **kwargs):
    state = State.all_state_objects.create(
        name=f"{group}-{sequence}", project=project, workspace=project.workspace, group=group, **kwargs
    )
    # State.save picks its own sequence on creation.
    State.all_state_objects.filter(id=state.id).update(sequence=sequence)
    state.refresh_from_db()
    return state


def map_events(project, **mapping):
    GitProjectSettings.objects.create(project=project, state_mapping=mapping)


def test_default_mapping(project, states):
    assert default_mapping(project) == {
        "opened": str(states["started"].id),
        "review_requested": None,
        "changes_requested": None,
        "approved": None,
        "merged": None,
        "staging": None,
        "production": str(states["completed"].id),
    }


def test_default_mapping_takes_lowest_sequence(project, states):
    earlier = make_state(project, "started", states["started"].sequence - 1)
    assert default_mapping(project)["opened"] == str(earlier.id)


def test_mapping_override(project, states):
    map_events(project, merged=str(states["completed"].id), opened=None)
    mapping = effective_mapping(project)
    assert mapping["merged"] == str(states["completed"].id)
    assert mapping["opened"] is None
    assert mapping["production"] == str(states["completed"].id)


def test_moves_forward(project, states):
    issue = make_issue(project, states["backlog"])
    assert advance([issue.id], "opened") == [issue.id]
    issue.refresh_from_db()
    assert issue.state_id == states["started"].id


def test_never_backwards(project, states):
    issue = make_issue(project, states["completed"])
    assert advance([issue.id], "opened") == []
    issue.refresh_from_db()
    assert issue.state_id == states["completed"].id


def test_cancelled_untouched(project, states):
    issue = make_issue(project, states["cancelled"])
    assert advance([issue.id], "production") == []
    issue.refresh_from_db()
    assert issue.state_id == states["cancelled"].id


def test_same_group_compares_sequence(project, states):
    first = make_state(project, "started", 1000)
    second = make_state(project, "started", 2000)
    map_events(project, opened=str(first.id))
    issue = make_issue(project, second)
    assert advance([issue.id], "opened") == []
    issue.refresh_from_db()
    assert issue.state_id == second.id


def test_review_rounds_move_back(project, states):
    review, changes, approved = (make_state(project, "started", sequence) for sequence in (1000, 1500, 2000))
    map_events(project, review_requested=str(review.id), changes_requested=str(changes.id), approved=str(approved.id))
    issue, approved_issue = make_issue(project, review), make_issue(project, approved)
    assert advance([issue.id], "changes_requested") == [issue.id]
    assert advance([issue.id, approved_issue.id], "review_requested") == [issue.id]
    issue.refresh_from_db()
    assert issue.state_id == review.id
    assert advance([approved_issue.id], "changes_requested") == [approved_issue.id]


def test_triage_is_earliest(project, states):
    triage = make_state(project, "triage", 1, is_triage=True)
    issue = make_issue(project, triage)
    assert advance([issue.id], "opened") == [issue.id]


def test_unmapped_event_moves_nothing(project, states):
    issue = make_issue(project, states["backlog"])
    assert advance([issue.id], "merged") == []


def test_transition_written_as_bot(project, states, celery_eager):
    issue = make_issue(project, states["backlog"])
    advance([issue.id], "production")
    issue.refresh_from_db()
    assert issue.state_id == states["completed"].id
    assert issue.completed_at is not None
    activity = IssueActivity.objects.get(issue=issue, field="state")
    assert activity.actor == bot_user()
    assert activity.new_identifier == states["completed"].id


def test_mapped_state_of_other_project_ignored(project, states, other_project):
    foreign_state = make_state(other_project, "started", 1)
    map_events(project, opened=str(foreign_state.id))
    issue = make_issue(project, states["backlog"])
    assert advance([issue.id], "opened") == []
    issue.refresh_from_db()
    assert issue.state_id == states["backlog"].id


def test_bot_user_reused():
    user = bot_user()
    assert bot_user() == user
    assert user.is_bot
    assert user.display_name == "GitHub"
    assert not user.has_usable_password()


@pytest.mark.django_db(transaction=True)
def test_concurrent_moves_do_not_go_back(project, states, mocker):
    mocker.patch("plane.majelan.github.automation.track_as")
    issue = make_issue(project, states["backlog"])
    bot_user()
    a_read, b_done = threading.Event(), threading.Event()
    real_is_forward = automation.is_forward

    def is_forward(current, target):
        if target.group == "started":
            # Worker A has read backlog; give worker B the time to complete the work item meanwhile.
            a_read.set()
            b_done.wait(timeout=2)
        return real_is_forward(current, target)

    mocker.patch("plane.majelan.github.automation.is_forward", side_effect=is_forward)

    def worker(event, done=None):
        try:
            advance([issue.id], event)
        finally:
            connection.close()
            if done:
                done.set()

    a = threading.Thread(target=worker, args=("opened",))
    a.start()
    assert a_read.wait(timeout=5)
    b = threading.Thread(target=worker, args=("production", b_done))
    b.start()
    a.join()
    b.join()
    issue.refresh_from_db()
    assert issue.state_id == states["completed"].id


def test_actor_authors_the_move(project, states, create_user, celery_eager):
    issue = make_issue(project, states["backlog"])
    assert advance([issue.id], "opened", actor=create_user) == [issue.id]
    assert IssueActivity.objects.get(issue=issue, field="state").actor == create_user


def test_custom_mapping_and_back_from(project, states):
    review = make_state(project, "started", states["started"].sequence + 1)
    issue = make_issue(project, review)

    def mapping(project):
        return {"draft": str(states["started"].id), "in_review": str(review.id)}

    assert advance([issue.id], "draft", mapping=mapping, back_from={}) == []
    assert advance([issue.id], "draft", mapping=mapping, back_from={"draft": "in_review"}) == [issue.id]
    issue.refresh_from_db()
    assert issue.state_id == states["started"].id


def test_cancel_open_closes_open_items_only(project, states):
    open_issue, done = make_issue(project, states["started"]), make_issue(project, states["completed"])

    def mapping(project):
        return {"rejected": str(states["cancelled"].id)}

    assert advance([open_issue.id, done.id], "rejected", mapping=mapping, cancel_open=True) == [open_issue.id]
    open_issue.refresh_from_db()
    assert open_issue.state_id == states["cancelled"].id


def test_cancel_open_keeps_completed_items(project, states):
    later = make_state(project, "completed", states["completed"].sequence + 1)
    issue = make_issue(project, states["completed"])

    def mapping(project):
        return {"approved": str(later.id)}

    assert advance([issue.id], "approved", mapping=mapping, cancel_open=True) == []


def test_github_event_mapped_to_cancelled_moves_nothing(project, states):
    map_events(project, merged=str(states["cancelled"].id))
    assert advance([make_issue(project, states["started"]).id], "merged") == []
