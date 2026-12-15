# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A page's status moves the work items its title names, as the person who changed it"""

from django.db import transaction

from plane.db.models import Issue, Page, ProjectMember, ProjectPage
from plane.majelan.github.automation import _first_state_id, advance
from plane.majelan.github.keys import find_keys, resolve_keys
from plane.majelan.pages.comments import open_thread_count
from plane.majelan.pages.models import PageStatus, PageStatusSettings
from plane.majelan.workspace_automations import PAGES, project_mapping

STATUSES = tuple(PageStatus.Status.values)
# An item in this state (matched by name) waits for its discovery page: only Approved (to Todo) or Rejected move it.
DISCOVERY = "discovery"


def default_mapping(project) -> dict[str, str | None]:
    return {
        "draft": _first_state_id(project, "started"),
        "in_review": None,
        "changes_requested": None,
        "approved": _first_state_id(project, "completed"),
        "rejected": _first_state_id(project, "cancelled"),
    }


def effective_mapping(project) -> dict[str, str | None]:
    imposed = project_mapping(project, PAGES, STATUSES)
    if imposed is not None:
        return imposed
    stored = PageStatusSettings.objects.filter(project=project).values_list("state_mapping", flat=True).first() or {}
    return {**default_mapping(project), **{status: stored[status] for status in STATUSES if status in stored}}


def discovery_mapping(project) -> dict[str, str | None]:
    return {"approved": _first_state_id(project, "unstarted")}


def page_status(page) -> str:
    return PageStatus.objects.filter(page=page).values_list("status", flat=True).first() or PageStatus.Status.DRAFT


def title_work_items(page, user, title: str | None = None) -> list[Issue]:
    """Work items the title (stored name by default) names, in the page's projects where the user is member or admin"""
    project_ids = set(
        ProjectMember.objects.filter(
            member=user,
            is_active=True,
            role__gte=15,
            project_id__in=ProjectPage.objects.filter(page=page).values("project_id"),
        ).values_list("project_id", flat=True)
    )
    resolved = resolve_keys(page.workspace.slug, find_keys(page.name if title is None else title))
    return [issue for issue in resolved.values() if issue.project_id in project_ids]


class OpenThreads(Exception):
    def __init__(self, count: int):
        super().__init__(count)
        self.count = count


def set_status(page, status: str, actor, title: str | None = None) -> list:
    """Store the status and move the title's work items to its mapped state; returns the ids moved.

    Raises OpenThreads when approving a page that still has open comment threads."""
    with transaction.atomic():
        # Two status changes at once queue here, so the second sees the first's status as the old one.
        locked = Page.objects.select_for_update().only("id", "name").get(pk=page.pk)
        old = page_status(page)
        if status == old:
            return []
        if status == PageStatus.Status.APPROVED and (open_threads := open_thread_count(page)):
            raise OpenThreads(open_threads)
        PageStatus.objects.update_or_create(page=page, defaults={"status": status})
        # Back moves: a page sent back from review leaves the review state, a re-request leaves changes requested.
        back_from = {
            PageStatus.Status.IN_REVIEW: {"draft": "in_review"},
            PageStatus.Status.CHANGES_REQUESTED: {"draft": "in_review", "in_review": "changes_requested"},
        }.get(old, {})
        items = title_work_items(page, actor, locked.name if title is None else title)
        in_discovery = {
            issue.id
            for issue in items
            if status != PageStatus.Status.REJECTED and issue.state and issue.state.name.lower() == DISCOVERY
        }
        moved = advance(
            [issue.id for issue in items if issue.id not in in_discovery],
            status,
            mapping=effective_mapping,
            back_from=back_from,
            actor=actor,
            cancel_open=True,
        )
        if in_discovery and status == PageStatus.Status.APPROVED:
            moved += advance(
                in_discovery, status, mapping=discovery_mapping, back_from={}, actor=actor, cancel_open=True
            )
        return moved
