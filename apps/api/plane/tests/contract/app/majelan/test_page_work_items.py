# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import json
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import Issue, IssueLink, Label, Module, ModuleIssue, ModuleLink, Page
from plane.majelan import discovery
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.pages import work_items
from plane.majelan.pages.automation import set_status

from .conftest import make_issue
from .test_epic_discovery import ENV, http, result_line
from .test_github_endpoints import client_for
from .test_page_status_endpoints import P, make_page

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

BODY = "<h2>Context</h2><p>Why</p>"


@pytest.fixture(autouse=True)
def controller_env(monkeypatch):
    monkeypatch.setattr(discovery.os, "environ", ENV)


@pytest.fixture
def page(project, states, create_user, mock_celery):
    page = make_page("Plan", create_user, project, body="<p>Do A then B</p>")
    set_status(page, "approved", create_user)
    return page


def url(page, project, suffix=""):
    return P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/work-items/{suffix}"


def answer(*items):
    return result_line("Here.\n```json\n" + json.dumps({"items": list(items)}) + "\n```")


def proposal(title, **fields):
    return {"title": title, "description_html": BODY, "priority": "high", "labels": [], **fields}


def ready(project, page, *items, attempt=1):
    set_setting(project, work_items.setting_key(page), {"attempt": attempt, "state": "ready", "items": list(items)})


def running(project, page, started=None, **fields):
    started = (started or timezone.now()).isoformat()
    run = {"attempt": 1, "state": "running", "started_at": started, "run_id": "r1", **fields}
    set_setting(project, work_items.setting_key(page), run)


def test_run_then_proposals(session_client, project, page):
    Label.objects.create(project=project, workspace=project.workspace, name="Backend")
    logs = "Cloning\n→ Read /out/in/page.html\n· Reading the page\n"
    # A long answer: the body stays whole
    long_body = "<p>" + "é" * 60_000 + "</p>"
    final = logs + answer(proposal("A", description_html=long_body + "<script>x()</script>"), {"title": "no body"})
    mocked, calls = http(
        [
            (202, {"id": "r1", "state": "queued"}),
            (200, {"state": "running"}),
            (200, logs),
            (200, {"state": "succeeded"}),
            (200, final),
        ]
    )
    with mocked:
        started = session_client.post(url(page, project))
        again = session_client.post(url(page, project))
        polled = session_client.get(url(page, project))
        done = session_client.get(url(page, project))
        settled = session_client.get(url(page, project))

    assert started.status_code == status.HTTP_200_OK, started.content
    assert started.data["available"] and started.data["state"] == again.data["state"] == "running"
    assert len(calls) == 5  # the second POST and the last GET call nothing
    sent = calls[0][2]["json"]
    assert sent["agent"] == work_items.AGENT and sent["idempotency_key"].endswith(f"{page.id}:1")
    assert sent["params"]["files"]["page.html"] == "<p>Do A then B</p>"
    assert "- Backend" in sent["params"]["files"]["context.md"]
    assert polled.data["steps"] == ["→ Read /out/in/page.html", "· Reading the page"]
    assert done.data["state"] == "ready" and done.data == settled.data
    assert [(i["title"], i["description_html"], i["issue"]) for i in done.data["items"]] == [("A", long_body, None)]


@pytest.mark.parametrize(
    "responses", [[(200, {"state": "failed"}), (200, "")], [(200, {"state": "succeeded"}), (200, "x")]]
)
def test_a_run_without_items_fails_and_can_be_restarted(session_client, project, page, responses):
    running(project, page)
    mocked, calls = http([*responses, (202, {"id": "r2", "state": "queued"})])
    with mocked:
        assert session_client.get(url(page, project)).data["state"] == "failed"
        assert session_client.post(url(page, project)).data["attempt"] == 2
    assert calls[-1][2]["json"]["idempotency_key"].endswith(":2")


def test_unreachable_controller(session_client, project, page):
    mocked, _ = http([(503, {})])
    with mocked:
        assert session_client.post(url(page, project)).data["state"] == "failed"
    running(project, page)
    mocked, _ = http([(503, {})])
    with mocked:  # a blip while polling is not a failure
        assert session_client.get(url(page, project)).data["state"] == "running"


def test_a_late_run_is_cancelled(session_client, project, page):
    running(project, page, started=timezone.now() - work_items.DEADLINE - timedelta(minutes=1))
    mocked, calls = http([(200, {"state": "running"}), (200, ""), (200, {"state": "cancelled"})])
    with mocked:
        assert session_client.get(url(page, project)).data["state"] == "failed"
    assert calls[-1][:2] == ("POST", "https://controller.test/runs/r1/cancel")


def test_a_late_answer_replaces_nothing(project, page):
    ready(project, page, proposal("New"), attempt=2)
    work_items.store(project, page, 1, state="failed")
    work_items.store(project, page, 2, state="failed")
    assert get_setting(project, work_items.setting_key(page))["state"] == "ready"


def test_accept_files_the_chosen_items(session_client, project, states, page, epic, create_user):
    Page.objects.filter(pk=page.pk).update(name=f"MJP-{epic.sequence_id} plan")
    label = Label.objects.create(project=project, workspace=project.workspace, name="Backend")
    module = Module.objects.create(project=project, workspace=project.workspace, name="M")
    ModuleLink.objects.create(
        project=project, workspace=project.workspace, module=module, url=f"https://plane.test/pages/{page.id}"
    )
    ready(project, page, proposal("A", labels=["backend", "gone"]), proposal("B"), proposal("C", labels=["gone"]))

    body = {"attempt": 1, "indices": [0, 2]}
    response = session_client.post(url(page, project, "accept/"), body, format="json")

    assert response.status_code == status.HTTP_200_OK, response.content
    first, skipped, last = [item["issue"] for item in response.data["items"]]
    assert skipped is None and not Issue.objects.filter(name="B").exists()
    a, c = Issue.objects.get(name="A"), Issue.objects.get(name="C")
    assert first == {"id": str(a.id), "key": f"MJP-{a.sequence_id}"} and last["id"] == str(c.id)
    assert (a.created_by, a.parent, a.priority, a.description_html) == (create_user, epic, "high", BODY)
    assert list(a.labels.all()) == [label]
    assert list(c.labels.values_list("name", flat=True)) == [work_items.LABEL]
    link = IssueLink.objects.get(issue=a)
    assert str(page.id) in link.url and link.title == f"MJP-{epic.sequence_id} plan"
    assert ModuleIssue.objects.filter(module=module).count() == 2

    # Accepted again: no duplicate, and the next run is told about them
    session_client.post(url(page, project, "accept/"), body, format="json")
    assert Issue.objects.filter(name="A").count() == 1
    assert f"- MJP-{a.sequence_id}: A" in work_items.page_context(project, page)


def test_parent_epic_of_the_named_item(project, states, page, epic, create_user):
    child = make_issue(project, states["backlog"], name="Plan", parent=epic)
    page.name = f"MJP-{child.sequence_id} plan"
    assert work_items.parent_epic(project, page, create_user) == epic


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"indices": [0]},
        {"attempt": 2, "indices": [0]},
        {"attempt": 1, "indices": [1]},
        {"attempt": 1, "indices": "0"},
    ]
    + [{"attempt": 1, "indices": [-1]}, {"attempt": 1, "indices": [True]}],
)
def test_accept_refuses_bad_choices(session_client, project, page, body):
    ready(project, page, proposal("A"))
    response = session_client.post(url(page, project, "accept/"), body, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Issue.objects.filter(name="A").exists()


def test_only_approved_pages(session_client, project, page, create_user):
    ready(project, page, proposal("A"))
    set_status(page, "draft", create_user)
    assert session_client.get(url(page, project)).data["available"] is False
    assert session_client.post(url(page, project)).status_code == status.HTTP_400_BAD_REQUEST
    accepted = session_client.post(url(page, project, "accept/"), {"attempt": 1, "indices": [0]}, format="json")
    assert accepted.status_code == status.HTTP_400_BAD_REQUEST


def test_unavailable_without_the_controller(session_client, project, page, monkeypatch):
    monkeypatch.setattr(discovery.os, "environ", {})
    assert session_client.get(url(page, project)).data["available"] is False
    assert session_client.post(url(page, project)).status_code == status.HTTP_400_BAD_REQUEST


def test_permissions(project, page, create_user):
    assert client_for(project, 5, "guest").get(url(page, project)).status_code == status.HTTP_403_FORBIDDEN
    private = make_page("Mine", create_user, project, access=Page.PRIVATE_ACCESS)
    member = client_for(project, 15, "member")
    assert member.get(url(private, project)).status_code == status.HTTP_404_NOT_FOUND
    assert member.get(url(page, project)).status_code == status.HTTP_200_OK
