# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Tech discovery toggle on an epic (INFRA-132): files a Discovery child item whose page an AI agent drafts"""

import json
import logging
import os
import re
from datetime import datetime, timedelta

import requests
from celery import shared_task
from crum import impersonate
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape, strip_tags

from plane.db.models import Issue, Page, ProjectPage, State, User
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.labels import fallback_label
from plane.majelan.move import key
from plane.majelan.slack.workitems import create_work_item
from plane.utils.content_validator import validate_html_content

logger = logging.getLogger("plane.worker")

EPIC_SETTING = "epic_discovery"  # on the epic: {"enabled", "issue_id", "requested_by"}
RUN_SETTING = "discovery_run"  # on the Discovery item: {"run_id", "started_at", "page_id"}
AGENT = "ai-agent-plane-discovery"
MEMORY_REPOSITORY = "etx-majelan/ai-agent-memory"
LABEL = "Discovery"
POLL_SECONDS = 30
DEADLINE = timedelta(minutes=40)  # the agent's resource class stops it at 30 minutes
TERMINAL = {"succeeded", "failed", "cancelled", "timed_out", "budget_exceeded", "interrupted"}
PROMPT = "Draft the tech discovery of the epic described in /out/in/epic.md, following CLAUDE.md."
JSON_BLOCK = re.compile(r"```json\s*(.*?)```", re.DOTALL)


def agent_user() -> User:
    user, _ = User.objects.get_or_create(
        username=AGENT,
        defaults={
            "email": f"{AGENT}@majelan.invalid",
            "display_name": "Discovery agent",
            "first_name": "Discovery agent",
            "is_bot": True,
            "bot_type": "MAJELAN_AI_AGENT",
            "password": make_password(None),
        },
    )
    return user


def controller():
    """(base URL, token) of the AI agents controller, or None when either is unset (no draft, blank page)"""
    url, token = os.environ.get("MX_AI_AGENTS_URL", "").strip(), os.environ.get("MX_AI_AGENTS_TOKEN", "").strip()
    return (url.rstrip("/"), token) if url and token else None


def call(method, path, **kwargs):
    url, token = controller()
    response = requests.request(method, url + path, headers={"Authorization": f"Bearer {token}"}, timeout=15, **kwargs)
    response.raise_for_status()
    return response


def status(epic) -> dict:
    stored = get_setting(epic, EPIC_SETTING, {}) or {}
    item = Issue.objects.filter(pk=stored.get("issue_id")).select_related("project").first() if stored else None
    run = (get_setting(item, RUN_SETTING, {}) or {}) if item else {}
    return {
        "enabled": bool(stored.get("enabled")),
        "issue": item and {"id": str(item.id), "key": key(item), "name": item.name},
        "page_id": run.get("page_id"),
    }


def turn_on(epic, user) -> dict:
    """Files the epic's Discovery item once; turning the toggle on again keeps the item already filed"""
    with transaction.atomic():
        epic = Issue.objects.select_for_update().select_related("project", "workspace").get(pk=epic.pk)
        stored = get_setting(epic, EPIC_SETTING, {}) or {}
        item = Issue.objects.filter(pk=stored.get("issue_id")).first() if stored.get("issue_id") else None
        if item is None:
            item = file_item(epic, user)
            item_id = str(item.id)
            transaction.on_commit(lambda: start_draft.delay(item_id))
        set_setting(
            epic, EPIC_SETTING, {**stored, "enabled": True, "issue_id": str(item.id), "requested_by": str(user.id)}
        )
    return status(epic)


def turn_off(epic) -> dict:
    """Only records the toggle: the filed item, its run and its page stay"""
    with transaction.atomic():
        epic = Issue.objects.select_for_update().get(pk=epic.pk)
        stored = get_setting(epic, EPIC_SETTING, {}) or {}
        set_setting(epic, EPIC_SETTING, {**stored, "enabled": False})
    return status(epic)


def file_item(epic, user) -> Issue:
    project = epic.project
    state = State.objects.filter(project=project, name__iexact="discovery").order_by("sequence").first()
    mention = f'<mention-component entity_name="user_mention" entity_identifier="{user.id}"></mention-component>'
    html = (
        f"<p>Tech discovery of {escape(key(epic))} {escape(epic.name)}, requested by {mention}.</p>"
        f"<p>The AI agent {AGENT} drafts its page, titled with this item's key. The draft is a proposal to review.</p>"
    )
    fields = {"parent_id": str(epic.id), "label_ids": [str(fallback_label(project, LABEL).id)]}
    if state:
        fields["state_id"] = str(state.id)
    return create_work_item(project, agent_user(), f"Discovery: {epic.name}"[:255], html, **fields)


def epic_brief(item) -> str:
    epic = item.parent
    lines = [
        f"# Epic {key(epic)}: {epic.name}",
        "",
        "Labels: " + ", ".join(epic.labels.values_list("name", flat=True)),
        "",
        epic.description_stripped or "(no description)",
        "",
        "## Child work items",
    ]
    children = Issue.issue_objects.filter(parent=epic).exclude(pk=item.pk).select_related("state", "project")
    for child in children.order_by("sequence_id")[:100]:
        state = child.state.name if child.state else "no state"
        lines += ["", f"### {key(child)}: {child.name} ({state})", "", (child.description_stripped or "")[:4000]]
    return "\n".join(lines)[:500_000]


@shared_task
def start_draft(item_id: str):
    item = Issue.objects.select_related("parent", "project", "workspace").filter(pk=item_id).first()
    if item is None or item.parent is None or get_setting(item, RUN_SETTING):
        return
    if controller() is None:
        return write_page(item, None)
    try:
        run = call(
            "POST",
            "/runs",
            json={
                "agent": AGENT,
                "idempotency_key": f"plane-discovery:{item.id}",
                "params": {
                    "prompt": PROMPT,
                    "repositories": [MEMORY_REPOSITORY],
                    "files": {"epic.md": epic_brief(item)},
                },
            },
        ).json()
    except (requests.RequestException, ValueError):
        logger.exception("Discovery run of %s could not start", item_id)
        return write_page(item, None)
    set_setting(item, RUN_SETTING, {"run_id": run["id"], "started_at": timezone.now().isoformat()})
    poll_draft.apply_async((item_id,), countdown=POLL_SECONDS)


@shared_task
def poll_draft(item_id: str):
    item = Issue.objects.select_related("project", "workspace").filter(pk=item_id).first()
    run = (get_setting(item, RUN_SETTING) or {}) if item else {}
    if not run.get("run_id") or run.get("page_id"):
        return
    if controller() is None:
        return write_page(item, None)
    try:
        state = call("GET", f"/runs/{run['run_id']}").json()["state"]
    except (requests.RequestException, ValueError, KeyError):
        logger.warning("Discovery run %s unreadable, retrying", run["run_id"], exc_info=True)
        state = None
    if state == "succeeded":
        try:
            html = draft_html(call("GET", f"/runs/{run['run_id']}/logs", params={"tail": 20}).text)
        except requests.RequestException:
            html = None
        return write_page(item, html)
    if state in TERMINAL:
        return write_page(item, None)
    if timezone.now() - datetime.fromisoformat(run["started_at"]) > DEADLINE:
        try:
            call("POST", f"/runs/{run['run_id']}/cancel")
        except requests.RequestException:
            logger.warning("Discovery run %s not cancelled", run["run_id"], exc_info=True)
        return write_page(item, None)
    poll_draft.apply_async((item_id,), countdown=POLL_SECONDS)


def json_answer(logs: str) -> dict | None:
    """The agent's last json block, from the run's result line; None when absent"""
    lines = [line for line in logs.splitlines() if line.startswith('{"status"')]
    try:
        answer = json.loads(lines[-1])["data"]["result"]
        if isinstance(answer, str):
            answer = json.loads(JSON_BLOCK.findall(answer)[-1])
    except (IndexError, KeyError, TypeError, ValueError):
        return None
    return answer if isinstance(answer, dict) else None


def draft_html(logs: str) -> str | None:
    """The sanitized html of the agent's answer; None when absent"""
    html = (json_answer(logs) or {}).get("html")
    valid, _, clean = validate_html_content(html) if isinstance(html, str) else (False, None, None)
    return clean if valid and clean and strip_tags(clean).strip() else None


def write_page(item, draft: str | None):
    """Creates the item's page once: the agent's draft under a review note, or blank when there is none"""
    with transaction.atomic():
        item = Issue.objects.select_for_update().select_related("project", "workspace").get(pk=item.pk)
        run = get_setting(item, RUN_SETTING, {}) or {}
        if run.get("page_id"):
            return
        html = (
            f"<p><strong>Draft written by the AI agent {AGENT}, to review.</strong> "
            "Check every statement before relying on it, then rewrite it as the discovery.</p>" + draft
            if draft
            else "<p></p>"
        )
        bot = agent_user()
        with impersonate(bot):
            page = Page.objects.create(
                workspace=item.workspace,
                name=f"{key(item)} {item.name}",
                description_html=html,
                description_stripped=strip_tags(html),
                owned_by=bot,
                access=Page.PUBLIC_ACCESS,
            )
            ProjectPage.objects.create(project=item.project, page=page, workspace=item.workspace)
        set_setting(item, RUN_SETTING, {**run, "page_id": str(page.id), "drafted": bool(draft)})
