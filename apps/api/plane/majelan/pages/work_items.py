# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Generate work items from an Approved page: an AI agent proposes them, the user accepts some, Plane files those"""

import json
import logging
from datetime import datetime, timedelta

import requests
from crum import impersonate
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.html import strip_tags

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import Issue, Module, ModuleIssue, ModuleLink, Page
from plane.majelan.discovery import TERMINAL, call, controller, json_answer
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.labels import fallback_label, usable_labels
from plane.majelan.move import key
from plane.majelan.pages.automation import page_status, title_work_items
from plane.majelan.pages.comments import strip_comment_marks
from plane.majelan.pages.models import PageCommentThread, PageStatus
from plane.majelan.slack.workitems import create_work_item
from plane.utils.content_validator import validate_html_content

logger = logging.getLogger("plane.api")

AGENT = "ai-agent-plane-work-items"
LABEL = "Page"  # on an item whose proposed labels do not exist in the project
PROMPT = "Propose the work items of the approved page in /out/in/page.html, following CLAUDE.md."
DEADLINE = timedelta(minutes=40)  # the agent's resource class stops it at 30 minutes
MAX_ITEMS = 50
MAX_STEPS = 50
PRIORITIES = {"urgent", "high", "medium", "low", "none"}


class WorkItemsError(Exception):
    """Carries the message shown to the user"""


def setting_key(page) -> str:
    return f"page_work_items:{page.id}"


def stored_run(project, page) -> dict:
    """{"attempt", "state": running|ready|failed, "run_id", "started_at", "items"}, or {} before the first run"""
    return get_setting(project, setting_key(page), {}) or {}


def lock(page):
    # The row lock of set_status: a page cannot leave Approved while its run is stored or its items are filed
    Page.objects.select_for_update().only("id").get(pk=page.pk)


def available(page) -> bool:
    return controller() is not None and not page.archived_at and page_status(page) == PageStatus.Status.APPROVED


def check_available(page):
    if not available(page):
        raise WorkItemsError("Work items are generated from an Approved page only")


def page_url(project, page) -> str:
    return f"{settings.WEB_URL}/{project.workspace.slug}/projects/{project.id}/pages/{page.id}/"


def live_issues(run) -> dict[str, Issue]:
    ids = [item["issue_id"] for item in run.get("items", []) if item.get("issue_id")]
    return {str(issue.id): issue for issue in Issue.objects.filter(pk__in=ids).select_related("project")}


def detail(project, page, steps=()) -> dict:
    run = stored_run(project, page)
    issues = live_issues(run)
    return {
        "available": available(page),
        "state": run.get("state"),
        "attempt": run.get("attempt", 0),
        "steps": list(steps),
        "items": [
            {
                **{field: item[field] for field in ("title", "description_html", "priority", "labels")},
                "issue": (issue := issues.get(item.get("issue_id"))) and {"id": str(issue.id), "key": key(issue)},
            }
            for item in run.get("items", [])
        ],
    }


def page_context(project, page) -> str:
    """The page's discussions, the labels to choose from and the items it already gave, for the agent"""
    lines = [f"# {page.name}", "", "## Labels of the project", ""]
    lines += [f"- {name}" for name in usable_labels(project.id).order_by("name").values_list("name", flat=True)[:300]]
    lines += ["", "## Work items already filed from this page", ""]
    linked = Issue.objects.filter(
        issue_link__url__contains=str(page.id), issue_link__deleted_at__isnull=True, project=project
    )
    filed = [f"- {key(issue)}: {issue.name}" for issue in linked.select_related("project").distinct()]
    lines += filed or ["None"]
    lines += ["", "## Discussions on the page"]
    for thread in PageCommentThread.objects.filter(page=page).order_by("created_at"):
        lines += ["", f"> {thread.quote}", ""]
        for comment in thread.comments.select_related("created_by").order_by("created_at"):
            author = comment.created_by.display_name if comment.created_by else "Someone"
            lines.append(f"- {author}: {comment.comment_stripped}")
    return "\n".join(lines)[:200_000]


def start(project, page) -> dict:
    """Starts a run, or returns the one in progress"""
    with transaction.atomic():
        lock(page)
        check_available(page)
        run = stored_run(project, page)
        if run.get("state") != "running":
            run = {
                "attempt": run.get("attempt", 0) + 1,
                "state": "running",
                "started_at": timezone.now().isoformat(),
            }
            set_setting(project, setting_key(page), run)
    if not run.get("run_id"):
        try:
            answer = call(
                "POST",
                "/runs",
                json={
                    "agent": AGENT,
                    # Same attempt, same run: a request repeated after a lost answer starts nothing new
                    "idempotency_key": f"plane-page-work-items:{project.id}:{page.id}:{run['attempt']}",
                    "params": {
                        "prompt": PROMPT,
                        "files": {
                            "page.html": strip_comment_marks(page.description_html)[:500_000],
                            "context.md": page_context(project, page),
                        },
                    },
                },
            ).json()
            store(project, page, run["attempt"], run_id=answer["id"])
        except (requests.RequestException, ValueError, KeyError):
            logger.exception("Work items run of page %s could not start", page.id)
            store(project, page, run["attempt"], state="failed")
    return detail(project, page)


def store(project, page, attempt, **changes):
    """Updates the run in progress; a late answer never replaces another attempt or a finished run"""
    with transaction.atomic():
        lock(page)
        run = stored_run(project, page)
        if run.get("attempt") == attempt and run.get("state") == "running":
            set_setting(project, setting_key(page), {**run, **changes})


def refresh(project, page) -> dict:
    """The run as the controller has it now; its answer is stored once it ends"""
    run = stored_run(project, page)
    if run.get("state") != "running" or controller() is None:
        return detail(project, page)
    attempt, run_id, steps = run["attempt"], run.get("run_id"), []
    late = timezone.now() - datetime.fromisoformat(run["started_at"]) > DEADLINE
    try:
        state = call("GET", f"/runs/{run_id}").json()["state"] if run_id else None
        logs = call("GET", f"/runs/{run_id}/logs", params={"tail": 200}).text if run_id and state != "queued" else ""
        if state in TERMINAL:
            items = proposals(logs) if state == "succeeded" else None
            store(project, page, attempt, **({"state": "ready", "items": items} if items else {"state": "failed"}))
        else:
            # run.sh of the controller's Claude image: "· text" and "→ Tool argument"
            steps = [line for line in logs.splitlines() if line.startswith(("· ", "→ "))][-MAX_STEPS:]
    except (requests.RequestException, ValueError, KeyError):
        logger.warning("Work items run %s unreadable", run_id, exc_info=True)
        state = None
    if late and state not in TERMINAL:
        store(project, page, attempt, state="failed")
        if run_id:
            try:
                call("POST", f"/runs/{run_id}/cancel")
            except requests.RequestException:
                logger.warning("Work items run %s not cancelled", run_id, exc_info=True)
    return detail(project, page, steps)


def proposals(logs: str) -> list[dict]:
    """The usable items of the agent's answer, sanitized; empty when there is none"""
    answer = json_answer(logs) or {}
    items = answer.get("items")
    usable = []
    for item in items if isinstance(items, list) else []:
        title = item.get("title") if isinstance(item, dict) else None
        html = item.get("description_html") if isinstance(item, dict) else None
        if not (isinstance(title, str) and title.strip() and isinstance(html, str)):
            continue
        valid, _, clean = validate_html_content(html)
        if not (valid and clean and strip_tags(clean).strip()):
            continue
        priority, labels = item.get("priority"), item.get("labels")
        usable.append(
            {
                "title": " ".join(title.split())[:255],
                "description_html": clean,
                "priority": priority if isinstance(priority, str) and priority in PRIORITIES else "none",
                "labels": [name for name in labels if isinstance(name, str)] if isinstance(labels, list) else [],
            }
        )
    return usable[:MAX_ITEMS]


def parent_epic(project, page, user) -> Issue | None:
    """The epic the page's title names, or the parent epic of the item it names"""
    for item in title_work_items(page, user):
        for issue in (item, item.parent):
            if issue and issue.project_id == project.id and issue.type and issue.type.is_epic:
                return issue
    return None


def accept(project, page, user, attempt, indices) -> dict:
    """Files the chosen proposals as the user; one already filed is left alone, and an error files none"""
    with transaction.atomic():
        lock(page)
        check_available(page)
        run = stored_run(project, page)
        if run.get("state") != "ready" or run.get("attempt") != attempt:
            raise WorkItemsError("These proposals were replaced: review the new ones")
        items = run["items"]
        if not all(type(index) is int and 0 <= index < len(items) for index in indices):
            raise WorkItemsError("Unknown proposal")
        filed = live_issues(run)
        labels = {label.name.lower(): str(label.id) for label in usable_labels(project.id)}
        modules = Module.objects.filter(
            pk__in=ModuleLink.objects.filter(url__contains=str(page.id), project=project).values("module_id"),
            archived_at__isnull=True,
        )
        epic = parent_epic(project, page, user)
        for index in sorted(set(indices)):
            item = items[index]
            if item.get("issue_id") in filed:
                continue
            label_ids = [labels[name.lower()] for name in item["labels"] if name.lower() in labels]
            issue = create_work_item(
                project,
                user,
                item["title"],
                item["description_html"],
                page_url(project, page),
                link_title=(page.name or "Page")[:255],
                priority=item["priority"],
                label_ids=list(dict.fromkeys(label_ids)) or [str(fallback_label(project, LABEL).id)],
                **({"parent_id": str(epic.id)} if epic else {}),
            )
            for module in modules:
                add_to_module(issue, module, user)
            item["issue_id"] = str(issue.id)
        set_setting(project, setting_key(page), run)
    return detail(project, page)


def add_to_module(issue, module, user):
    with impersonate(user):
        ModuleIssue.objects.create(issue=issue, module=module, project=issue.project)
    transaction.on_commit(
        lambda: issue_activity.delay(
            type="module.activity.created",
            requested_data=json.dumps({"module_id": str(module.id)}),
            actor_id=str(user.id),
            issue_id=str(issue.id),
            project_id=str(issue.project_id),
            current_instance=None,
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=settings.WEB_URL,
        ),
        robust=True,
    )
