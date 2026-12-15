# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import re

import pytest

from plane.db.models import Issue, Label
from plane.majelan.work_item_template import BUG_HTML, DEFAULT_HTML
from plane.tests.contract.api.majelan.conftest import celery_eager, project, states  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

APP = "/api/workspaces/{slug}/projects/{pid}/issues/"
V1 = "/api/v1/workspaces/{slug}/projects/{pid}/work-items/"
HEADINGS = ["Context", "Goal", "Scope", "Acceptance criteria", "Examples", "Notes", "Open questions"]
BUG_HEADINGS = [
    "Context",
    "What happens",
    "What should happen",
    "Acceptance criteria",
    "Evidence",
    "Notes",
    "Open questions",
]


def headings(html):
    return re.findall(r"<h2>(.*?)</h2>", html)


@pytest.fixture
def labels(project):
    return {
        "plain": Label.objects.create(project=project, workspace=project.workspace, name="Plain"),
        "bug": Label.objects.create(project=project, workspace=project.workspace, name="type Bug"),
    }


def v1_create(client, project, label, **body):
    url = V1.format(slug=project.workspace.slug, pid=project.id)
    response = client.post(url, {"name": "A", "labels": [str(label.id)], **body}, format="json")
    assert response.status_code == 201, response.content
    return Issue.objects.get(id=response.json()["id"])


def app_create(client, project, label, **body):
    url = APP.format(slug=project.workspace.slug, pid=project.id)
    response = client.post(url, {"name": "A", "label_ids": [str(label.id)], **body}, format="json")
    assert response.status_code == 201, response.content
    return Issue.objects.get(id=response.json()["id"])


def test_headings():
    assert headings(DEFAULT_HTML) == HEADINGS
    assert headings(BUG_HTML) == BUG_HEADINGS


def test_v1_create_without_body_gets_the_template(api_key_client, project, states, labels, celery_eager):
    issue = v1_create(api_key_client, project, labels["plain"])
    assert issue.description_html == DEFAULT_HTML
    assert "Acceptance criteria" in issue.description_stripped
    assert v1_create(api_key_client, project, labels["plain"], description_html="<p></p>").description_html == (
        DEFAULT_HTML
    )


def test_v1_bug_gets_the_bug_variant(api_key_client, project, states, labels, celery_eager):
    assert v1_create(api_key_client, project, labels["bug"]).description_html == BUG_HTML


def test_a_body_is_kept(api_key_client, project, states, labels, celery_eager):
    body = "<p>Already written</p>"
    assert v1_create(api_key_client, project, labels["bug"], description_html=body).description_html == body


def test_app_create_gets_the_template(session_client, project, states, labels, celery_eager):
    assert app_create(session_client, project, labels["plain"]).description_html == DEFAULT_HTML


def test_untouched_template_from_the_web_becomes_the_bug_variant(session_client, project, states, labels, celery_eager):
    # The editor re-serializes the HTML: only the text is compared
    edited = DEFAULT_HTML.replace("<p>", '<p class="editor-paragraph-block">')
    assert app_create(session_client, project, labels["bug"], description_html=edited).description_html == BUG_HTML
    filled = DEFAULT_HTML.replace("<h2>Goal</h2><p></p>", "<h2>Goal</h2><p>Fixed</p>")
    issue = app_create(session_client, project, labels["bug"], description_html=filled)
    assert headings(issue.description_html) == HEADINGS


def test_update_is_not_filled(session_client, project, states, labels, celery_eager):
    issue = app_create(session_client, project, labels["plain"], description_html="<p>x</p>")
    url = APP.format(slug=project.workspace.slug, pid=project.id) + f"{issue.id}/"
    assert session_client.patch(url, {"description_html": "<p></p>"}, format="json").status_code == 204
    issue.refresh_from_db()
    assert issue.description_html == "<p></p>"
