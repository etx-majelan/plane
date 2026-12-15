# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import Issue, Page, ProjectPage, State
from plane.majelan import discovery
from plane.majelan.fork_settings import get_setting, set_setting

from .conftest import make_issue

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

URL = "/api/workspaces/{slug}/projects/{pid}/epics/{epic}/discovery/"
ENV = {"MX_AI_AGENTS_URL": "https://controller.test", "MX_AI_AGENTS_TOKEN": "t"}


@pytest.fixture
def discovery_state(project):
    return State.objects.create(
        project=project, workspace=project.workspace, name="Discovery", group="backlog", sequence=20000
    )


def toggle(client, epic, enabled):
    url = URL.format(slug=epic.workspace.slug, pid=epic.project_id, epic=epic.id)
    return client.post(url, {"enabled": enabled}, format="json")


def result_line(answer):
    return "progress\n" + json.dumps({"status": "ok", "summary": "", "data": {"result": answer}}) + "\n"


def http(responses):
    """requests.request replaced by a queue of (status, json or text) answers, in call order"""
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        code, body = responses.pop(0)
        response = MagicMock(status_code=code, text=body if isinstance(body, str) else json.dumps(body))
        response.json.return_value = body
        response.raise_for_status.side_effect = None if code < 400 else discovery.requests.HTTPError(str(code))
        return response

    return patch.object(discovery.requests, "request", side_effect=request), calls


def test_toggle_files_one_discovery_item(session_client, mock_celery, create_user, epic, discovery_state):
    response = toggle(session_client, epic, True)

    assert response.status_code == status.HTTP_200_OK, response.content
    item = Issue.objects.get(parent=epic)
    assert response.json()["enabled"] is True
    assert response.json()["issue"] == {"id": str(item.id), "key": f"MJP-{item.sequence_id}", "name": "Discovery: E"}
    assert item.state == discovery_state
    assert list(item.labels.values_list("name", flat=True)) == ["Discovery"]
    assert item.created_by.username == discovery.AGENT and item.created_by.is_bot
    assert f'entity_identifier="{create_user.id}"' in item.description_html

    # On again, off, on again: still one item
    assert toggle(session_client, epic, True).json()["issue"]["id"] == str(item.id)
    assert toggle(session_client, epic, False).json() == {**response.json(), "enabled": False}
    assert toggle(session_client, epic, True).json()["issue"]["id"] == str(item.id)
    assert Issue.objects.filter(parent=epic).count() == 1
    assert session_client.get(URL.format(slug=epic.workspace.slug, pid=epic.project_id, epic=epic.id)).json()["enabled"]


def test_only_epics_have_the_toggle(session_client, mock_celery, plain):
    assert toggle(session_client, plain, True).status_code == status.HTTP_404_NOT_FOUND
    assert not Issue.objects.filter(parent=plain).exists()


def filed(session_client, epic):
    toggle(session_client, epic, True)
    return Issue.objects.get(parent=epic, name="Discovery: E")


def page_of(item):
    return Page.objects.get(id=get_setting(item, discovery.RUN_SETTING)["page_id"])


def test_without_the_controller_the_page_is_blank(session_client, mock_celery, epic, monkeypatch):
    monkeypatch.delenv("MX_AI_AGENTS_URL", raising=False)
    item = filed(session_client, epic)

    discovery.start_draft(str(item.id))
    discovery.start_draft(str(item.id))

    page = page_of(item)
    assert page.name == f"MJP-{item.sequence_id} Discovery: E" and page.description_html == "<p></p>"
    assert page.owned_by.username == discovery.AGENT
    assert ProjectPage.objects.filter(page=page, project=epic.project).count() == 1
    assert Page.objects.filter(name=page.name).count() == 1


def test_a_finished_run_fills_the_page(session_client, mock_celery, project, states, epic, monkeypatch):
    monkeypatch.setattr(discovery.os, "environ", ENV)
    make_issue(project, states["backlog"], name="Child", parent=epic)
    item = filed(session_client, epic)
    answer = 'Done.\n```json\n{"html": "<h2>Context</h2><p>Hi</p><script>x()</script>"}\n```'
    mocked, calls = http(
        [(202, {"id": "r1", "state": "queued"}), (200, {"state": "succeeded"}), (200, result_line(answer))]
    )

    with mocked, patch.object(discovery.poll_draft, "apply_async") as later:
        discovery.start_draft(str(item.id))
        later.assert_called_once_with((str(item.id),), countdown=discovery.POLL_SECONDS)
        discovery.poll_draft(str(item.id))

    method, url, kwargs = calls[0]
    assert (method, url, kwargs["json"]["agent"]) == ("POST", "https://controller.test/runs", discovery.AGENT)
    assert kwargs["json"]["params"]["repositories"] == [discovery.MEMORY_REPOSITORY]
    assert "Child" in kwargs["json"]["params"]["files"]["epic.md"]
    assert kwargs["headers"] == {"Authorization": "Bearer t"}
    html = page_of(item).description_html
    assert "to review" in html and "<h2>Context</h2><p>Hi</p>" in html and "script" not in html


@pytest.mark.parametrize("state", ["failed", "budget_exceeded"])
def test_a_failed_run_leaves_a_blank_page(session_client, mock_celery, epic, monkeypatch, state):
    monkeypatch.setattr(discovery.os, "environ", ENV)
    item = filed(session_client, epic)
    set_setting(item, discovery.RUN_SETTING, {"run_id": "r1", "started_at": timezone.now().isoformat()})
    mocked, _ = http([(200, {"state": state})])

    with mocked:
        discovery.poll_draft(str(item.id))

    assert page_of(item).description_html == "<p></p>"


def test_a_late_run_is_cancelled(session_client, mock_celery, epic, monkeypatch):
    monkeypatch.setattr(discovery.os, "environ", ENV)
    item = filed(session_client, epic)
    started = (timezone.now() - discovery.DEADLINE - timedelta(minutes=1)).isoformat()
    set_setting(item, discovery.RUN_SETTING, {"run_id": "r1", "started_at": started})
    mocked, calls = http([(200, {"state": "running"}), (200, {"state": "cancelled"})])

    with mocked:
        discovery.poll_draft(str(item.id))

    assert calls[1][:2] == ("POST", "https://controller.test/runs/r1/cancel")
    assert page_of(item).description_html == "<p></p>"


def test_a_running_run_is_polled_again(session_client, mock_celery, epic, monkeypatch):
    monkeypatch.setattr(discovery.os, "environ", ENV)
    item = filed(session_client, epic)
    set_setting(item, discovery.RUN_SETTING, {"run_id": "r1", "started_at": timezone.now().isoformat()})
    mocked, _ = http([(200, {"state": "running"})])

    with mocked, patch.object(discovery.poll_draft, "apply_async") as later:
        discovery.poll_draft(str(item.id))

    later.assert_called_once()
    assert "page_id" not in get_setting(item, discovery.RUN_SETTING)


@pytest.mark.parametrize(
    "logs",
    ["", "not json", result_line("no block"), result_line('```json\n{"html": "<p> </p>"}\n```'), result_line({})],
)
def test_unusable_answers_give_no_draft(logs):
    assert discovery.draft_html(logs) is None
