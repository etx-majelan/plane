# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Workflow rules of a project (INFRA-131): settings routes, what fires a rule and what it may change"""

from uuid import uuid4

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.celery import app as celery_app
from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueLabel, Label, ProjectMember, State, User
from plane.db.models.api import APIToken
from plane.majelan import workflow_rules
from plane.majelan.epic_type import ensure_epic_type
from plane.majelan.github.automation import advance
from plane.majelan.models import ProjectStateLink, WorkspaceState
from plane.majelan.slack.workitems import update_work_item
from plane.majelan.workflow_rules import get_rules, run_rules
from plane.tests.contract.app.majelan.conftest import make_issue
from plane.tests.contract.app.majelan.test_github_endpoints import client_for

pytestmark = [pytest.mark.contract, pytest.mark.django_db, pytest.mark.usefixtures("celery_eager")]

P = "/api/workspaces/{slug}/projects/{pid}/"
V1 = "/api/v1/workspaces/{slug}/projects/{pid}/"


def url(project, path, base=P):
    return base.format(slug=project.workspace.slug, pid=project.id) + path


@pytest.fixture
def bug(project):
    return Label.objects.create(name="Bug", project=project, workspace=project.workspace)


@pytest.fixture
def urgent(project):
    """A workspace label"""
    return Label.objects.create(name="Urgent", workspace=project.workspace)


@pytest.fixture
def ana(project):
    client_for(project, 15, "ana")
    return User.objects.get(username="ana")


@pytest.fixture
def add_rule(session_client, project):
    def add(trigger="state_changed", **fields):
        data = {"name": "My rule", "trigger": trigger, **{k: v and str(v) for k, v in fields.items()}}
        response = session_client.post(url(project, "workflow-rules/"), data, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content
        return response.json()

    return add


@pytest.fixture
def patch(session_client, project, django_capture_on_commit_callbacks):
    """A change in the web app, with every task it queues"""

    def send(issue, client=session_client, **data):
        with django_capture_on_commit_callbacks(execute=True):
            response = client.patch(url(project, f"issues/{issue.id}/"), data, format="json")
        assert response.status_code == status.HTTP_204_NO_CONTENT, response.content
        issue.refresh_from_db()
        return issue

    return send


def labels_of(issue):
    return set(IssueLabel.objects.filter(issue=issue).values_list("label__name", flat=True))


def state_rows(issue):
    rows = IssueActivity.objects.filter(issue=issue, field="state").order_by("created_at")
    return [(row.actor.display_name, row.new_value) for row in rows]


# --- settings routes


def test_admin_edits_and_deletes_rules(session_client, project, states, bug, add_rule):
    epic_type = ensure_epic_type(project)
    rule = add_rule(trigger_id=states["completed"].id, add_label_id=bug.id)

    listed = session_client.get(url(project, "workflow-rules/")).json()
    assert listed == {"rules": [rule], "types": [{"id": str(epic_type.id), "name": "Epic"}]}
    assert rule["missing"] == []

    change = {**rule, "name": "Renamed", "type_id": "none"}
    response = session_client.put(url(project, f"workflow-rules/{rule['id']}/"), change, format="json")
    assert response.json() == change
    assert [r["name"] for r in get_rules(project)] == ["Renamed"]
    assert session_client.put(url(project, f"workflow-rules/{uuid4()}/"), change, format="json").status_code == 404

    assert session_client.delete(url(project, f"workflow-rules/{rule['id']}/")).status_code == 204
    assert get_rules(project) == []


@pytest.mark.parametrize("method", ["get", "post"])
def test_members_have_no_access(project, method):
    member = client_for(project, 15, "member")
    assert getattr(member, method)(url(project, "workflow-rules/"), {}, format="json").status_code == 403


def test_references_must_belong_to_the_project(session_client, project, other_project, states, bug):
    foreign_state = State.objects.create(name="X", project=other_project, workspace=project.workspace, group="started")
    foreign_label = Label.objects.create(name="X", project=other_project, workspace=project.workspace)
    triage = State.triage_objects.create(name="T", project=project, workspace=project.workspace, group="triage")
    client_for(project, 5, "guest")
    guest = User.objects.get(username="guest")
    client_for(project, 15, "gone")
    gone = User.objects.get(username="gone")
    ProjectMember.objects.filter(member=gone).update(is_active=False)
    good = {"name": "R", "trigger": "state_changed", "state_id": str(states["started"].id)}
    for bad in (
        {"state_id": str(foreign_state.id)},
        {"state_id": str(triage.id)},
        {"state_id": 3},
        {"state_id": None},  # no action left
        {"trigger_id": str(foreign_state.id)},
        {"trigger_id": str(bug.id)},  # a label, for a state trigger
        {"trigger": "label_added", "trigger_id": str(foreign_label.id)},
        {"trigger": "comment_added"},
        {"label_id": str(foreign_label.id)},
        {"add_label_id": str(foreign_label.id)},
        {"type_id": str(uuid4())},
        {"assignee_id": str(guest.id)},
        {"assignee_id": str(gone.id)},
        {"state_target": "children"},
        {"name": " "},
        {"name": "x" * 101},
    ):
        response = session_client.post(url(project, "workflow-rules/"), {**good, **bad}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST, bad
    assert get_rules(project) == []


def test_template_state_used_by_a_rule_cannot_be_deleted(session_client, project, states, add_rule):
    template = WorkspaceState.objects.create(
        workspace=project.workspace, name="In Progress", color="#111111", group="started"
    )
    ProjectStateLink.objects.create(template=template, project=project, state=states["started"])
    rule = add_rule(trigger_id=states["started"].id, state_id=states["completed"].id)
    template_url = f"/api/workspaces/{project.workspace.slug}/majelan/states/{template.id}/"

    response = session_client.delete(template_url)
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "workflow rules" in response.json()["error"] and "MJP" in response.json()["error"]

    session_client.delete(url(project, f"workflow-rules/{rule['id']}/"))
    assert session_client.delete(template_url).status_code == status.HTTP_204_NO_CONTENT


# --- running


def test_state_change_assigns_labels_and_moves_credited_to_the_rule(patch, plain, states, urgent, ana, add_rule):
    rule = add_rule(
        trigger_id=states["started"].id, state_id=states["completed"].id, assignee_id=ana.id, add_label_id=urgent.id
    )

    patch(plain, state_id=str(states["started"].id))

    assert plain.state_id == states["completed"].id and plain.completed_at is not None
    assert labels_of(plain) == {"Fixture", "Urgent"}
    assert list(IssueAssignee.objects.filter(issue=plain).values_list("assignee", flat=True)) == [ana.id]
    assert state_rows(plain)[-1] == ("Rule: My rule", states["completed"].name)
    by_rule = IssueActivity.objects.filter(issue=plain, actor__username=f"majelan-rule-{rule['id']}")
    assert sorted(by_rule.values_list("field", "new_value")) == [
        ("assignees", "ana"),
        ("labels", "Urgent"),
        ("state", states["completed"].name),
    ]
    # The bot is not subscribed to the item
    assert not plain.issue_subscribers.filter(subscriber__is_bot=True).exists()


def test_other_state_or_unchanged_state_fires_nothing(patch, plain, states, bug, add_rule):
    add_rule(trigger_id=states["completed"].id, add_label_id=bug.id)

    patch(plain, state_id=str(states["started"].id))
    patch(plain, priority="high")

    assert labels_of(plain) == {"Fixture"}


def test_label_added_on_update_and_at_creation(session_client, patch, plain, project, states, bug, add_rule):
    add_rule("label_added", trigger_id=bug.id, state_id=states["started"].id)
    fixture = IssueLabel.objects.get(issue=plain).label_id

    patch(plain, label_ids=[str(fixture), str(bug.id)])
    assert plain.state_id == states["started"].id

    data = {"name": "New", "state_id": str(states["backlog"].id), "label_ids": [str(bug.id)]}
    created = session_client.post(url(project, "issues/"), data, format="json")
    assert Issue.objects.get(pk=created.json()["id"]).state_id == states["started"].id


def test_conditions_on_type_and_label(patch, plain, epic, states, bug, urgent, add_rule):
    add_rule(trigger_id=states["completed"].id, type_id=epic.type_id, add_label_id=urgent.id)
    add_rule(trigger_id=states["completed"].id, type_id="none", label_id=bug.id, add_label_id=urgent.id)

    patch(plain, state_id=str(states["completed"].id))
    assert "Urgent" not in labels_of(plain)

    patch(plain, state_id=str(states["started"].id))
    IssueLabel.objects.create(issue=plain, label=bug, project=plain.project, workspace=plain.workspace)
    patch(plain, state_id=str(states["completed"].id))
    assert "Urgent" in labels_of(plain)

    patch(epic, state_id=str(states["completed"].id))
    assert "Urgent" in labels_of(epic)


def test_one_child_moves_the_parent_and_fires_no_rule_there(patch, epic, project, states, bug, add_rule):
    children = [make_issue(project, states["backlog"], name=n, parent=epic) for n in "ab"]
    add_rule(trigger_id=states["unstarted"].id, state_id=states["completed"].id, state_target="parent")
    add_rule(trigger_id=states["completed"].id, add_label_id=bug.id)

    patch(children[0], state_id=str(states["unstarted"].id))

    epic.refresh_from_db()
    assert epic.state_id == states["completed"].id
    assert children[0].state_id == states["unstarted"].id
    assert state_rows(epic) == [("Rule: My rule", states["completed"].name)]
    assert "Bug" not in labels_of(epic)


def test_no_parent_is_no_error(patch, plain, states, add_rule):
    add_rule(state_id=states["completed"].id, state_target="parent")
    assert patch(plain, state_id=str(states["started"].id)).state_id == states["started"].id


def test_opposite_rules_do_not_loop(patch, plain, states, add_rule):
    add_rule(trigger_id=states["started"].id, state_id=states["unstarted"].id)
    add_rule(trigger_id=states["unstarted"].id, state_id=states["started"].id)

    patch(plain, state_id=str(states["started"].id))

    assert plain.state_id == states["unstarted"].id
    assert len(state_rows(plain)) == 2


def test_locked_item_and_locked_parent_stay(patch, plain, epic, states, bug, add_rule, mocker):
    Issue.objects.filter(pk=plain.pk).update(parent=epic)
    add_rule(trigger_id=states["started"].id, state_id=states["completed"].id, add_label_id=bug.id)
    add_rule(trigger_id=states["started"].id, state_id=states["completed"].id, state_target="parent")
    mocker.patch.object(workflow_rules, "state_lock", return_value="github")

    patch(plain, state_id=str(states["started"].id))

    epic.refresh_from_db()
    assert (plain.state_id, epic.state_id) == (states["started"].id, states["started"].id)
    assert "Bug" in labels_of(plain)


def test_failing_rule_keeps_the_change_and_the_other_rules(patch, plain, states, bug, add_rule, mocker):
    broken = add_rule(trigger_id=states["started"].id, state_id=states["completed"].id, add_label_id=bug.id)
    add_rule(trigger_id=states["started"].id, add_label_id=bug.id)
    original = IssueLabel.objects.bulk_create

    def fail_after_the_move(rows):
        if rows[0].created_by.username.endswith(broken["id"]):
            raise RuntimeError("boom")
        return original(rows)

    mocker.patch.object(
        workflow_rules.IssueLabel, "objects", wraps=IssueLabel.objects
    ).bulk_create = fail_after_the_move

    patch(plain, state_id=str(states["started"].id))

    assert plain.state_id == states["started"].id
    assert len(state_rows(plain)) == 1
    assert "Bug" in labels_of(plain)


def test_broker_failure_keeps_the_change(patch, plain, states, bug, add_rule, mocker):
    add_rule(trigger_id=states["started"].id, add_label_id=bug.id)
    mocker.patch.object(workflow_rules.run_rules, "delay", side_effect=ConnectionError)

    patch(plain, state_id=str(states["started"].id))

    assert plain.state_id == states["started"].id and len(state_rows(plain)) == 1


def test_rule_naming_something_deleted_does_not_run(session_client, patch, plain, project, states, bug, ana, add_rule):
    add_rule(trigger_id=states["started"].id, label_id=bug.id, state_id=states["completed"].id)
    add_rule(trigger_id=states["started"].id, assignee_id=ana.id)
    bug.delete()
    ProjectMember.objects.filter(member=ana).update(is_active=False)

    patch(plain, state_id=str(states["started"].id))

    assert plain.state_id == states["started"].id
    assert not IssueAssignee.objects.filter(issue=plain).exists()
    listed = session_client.get(url(project, "workflow-rules/")).json()["rules"]
    assert [rule["missing"] for rule in listed] == [["label_id"], ["assignee_id"]]


def test_late_run_does_not_undo_a_newer_change(plain, states, add_rule):
    add_rule(trigger_id=states["started"].id, state_id=states["completed"].id)
    Issue.objects.filter(pk=plain.pk).update(state=states["unstarted"])

    run_rules(str(plain.id), [["state_changed", str(states["started"].id)]])

    plain.refresh_from_db()
    assert plain.state_id == states["unstarted"].id


def test_triage_item_is_left_alone(plain, project, states, bug, add_rule):
    triage = State.triage_objects.create(name="T", project=project, workspace=project.workspace, group="triage")
    add_rule("label_added", state_id=states["started"].id)
    IssueLabel.objects.create(issue=plain, label=bug, project=project, workspace=project.workspace)
    Issue.objects.filter(pk=plain.pk).update(state=triage)

    run_rules(str(plain.id), [["label_added", str(bug.id)]])

    plain.refresh_from_db()
    assert plain.state_id == triage.id


def test_renamed_rule_signs_with_its_new_name(session_client, patch, plain, project, states, bug, add_rule):
    rule = add_rule(trigger_id=states["started"].id, state_id=states["unstarted"].id)
    patch(plain, state_id=str(states["started"].id))
    session_client.put(url(project, f"workflow-rules/{rule['id']}/"), {**rule, "name": "New name"}, format="json")

    patch(plain, state_id=str(states["started"].id))

    assert state_rows(plain)[-1][0] == "Rule: New name"


def test_public_api_connector_and_slack_fire_rules(
    project, create_user, states, bug, add_rule, django_capture_on_commit_callbacks
):
    """Every path that records a state change passes the hook"""
    started = states["started"]
    add_rule(trigger_id=started.id, add_label_id=bug.id)
    api = APIClient()
    api.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=create_user, label="t", token="t").token)

    def v1(issue):
        path = url(project, f"work-items/{issue.id}/", V1)
        assert api.patch(path, {"state": str(started.id)}, format="json").status_code == 200

    paths = {
        "v1": v1,
        # The GitHub connector and page statuses both move items through advance()
        "github": lambda issue: advance([issue.id], "opened", mapping=lambda _: {"opened": str(started.id)}),
        "slack": lambda issue: update_work_item(issue, create_user, {"state_id": str(started.id)}),
    }
    for name, change in paths.items():
        issue = make_issue(project, states["backlog"], name=name)
        with django_capture_on_commit_callbacks(execute=True):
            change(issue)
        issue.refresh_from_db()
        assert (name, issue.state_id, "Bug" in labels_of(issue)) == (name, started.id, True)


def test_worker_knows_the_task():
    """Celery only autodiscovers <app>.tasks"""
    import plane.majelan.tasks as tasks

    assert tasks.run_rules.name in celery_app.tasks
