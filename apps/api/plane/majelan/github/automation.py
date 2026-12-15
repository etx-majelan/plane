# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Forward-only state changes driven by GitHub events, written as the integration's bot user"""

import json
from collections.abc import Iterable

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction

from plane.db.models import Issue, State, User
from plane.majelan.api.epics import track_as
from plane.majelan.github.models import GitProjectSettings
from plane.majelan.workspace_automations import GITHUB, project_mapping

EVENTS = ("opened", "review_requested", "changes_requested", "approved", "merged", "staging", "production")
# The only backward moves, following review rounds: event -> the event whose mapped state it may leave.
BACK_FROM = {"review_requested": "changes_requested", "changes_requested": "approved"}
# triage counts as earliest; cancelled is never compared
GROUP_RANK = {"triage": 0, "backlog": 1, "unstarted": 2, "started": 3, "completed": 4}


def bot_user() -> User:
    # get_or_create already retries the read when a concurrent create wins (IntegrityError).
    user, _ = User.objects.get_or_create(
        username="majelan-github",
        defaults={
            "email": "github@majelan.invalid",
            "display_name": "GitHub",
            "first_name": "GitHub",
            "is_bot": True,
            "bot_type": "MAJELAN_GITHUB",
            "password": make_password(None),
        },
    )
    return user


def _first_state_id(project, group) -> str | None:
    state_id = State.objects.filter(project=project, group=group).order_by("sequence").values_list("id", flat=True)
    return str(state_id[0]) if state_id else None


def default_mapping(project) -> dict[str, str | None]:
    mapping = dict.fromkeys(EVENTS)
    mapping["opened"] = _first_state_id(project, "started")
    mapping["production"] = _first_state_id(project, "completed")
    return mapping


def effective_mapping(project) -> dict[str, str | None]:
    imposed = project_mapping(project, GITHUB, EVENTS)
    if imposed is not None:
        return imposed
    stored = GitProjectSettings.objects.filter(project=project).values_list("state_mapping", flat=True).first() or {}
    return {**default_mapping(project), **{event: stored[event] for event in EVENTS if event in stored}}


def is_forward(current: State, target: State) -> bool:
    if "cancelled" in (current.group, target.group):
        return False
    return (GROUP_RANK[target.group], target.sequence) > (GROUP_RANK[current.group], current.sequence)


def may_move(current: State | None, target: State, back_from_id: str | None, cancel_open: bool = False) -> bool:
    if current is None:
        return True
    if cancel_open and (current.group == "completed" or target.group == "cancelled"):
        return current.group not in ("completed", "cancelled")
    if current == target or "cancelled" in (current.group, target.group):
        return False
    return is_forward(current, target) or str(current.id) == back_from_id


def advance(
    issue_ids: Iterable,
    event: str,
    mapping=effective_mapping,
    back_from: dict[str, str] = BACK_FROM,
    actor: User | None = None,
    cancel_open: bool = False,
) -> list:
    """Move each work item to the event's mapped state when that is later than its own (or back_from allows it);
    returns the ids moved. mapping(project) gives the event -> state id map; the moves are written as actor, or as
    the bot. cancel_open (pages): a cancelled target closes any open work item, and completed ones never move."""
    moved, targets, author = [], {}, actor
    # Locked so that two workers cannot both read the old state and save in the wrong order.
    with transaction.atomic():
        issues = (
            Issue.objects.filter(id__in=list(issue_ids))
            .select_related("state", "workspace")
            .select_for_update(of=("self",))
            .order_by("id")
        )
        for issue in issues:
            if issue.project_id not in targets:
                states = mapping(issue.project)
                state_id = states.get(event)
                targets[issue.project_id] = (
                    State.objects.filter(project=issue.project, id=state_id).first() if state_id else None,
                    states.get(back_from[event]) if event in back_from else None,
                )
            (target, back_from_id), old = targets[issue.project_id], issue.state
            if target is None or not may_move(old, target, back_from_id, cancel_open):
                continue
            author = author or bot_user()
            issue.state, issue.updated_by = target, author
            issue.save(update_fields=["state", "updated_by", "updated_at"], disable_auto_set_user=True)
            track_as(
                str(author.id),
                settings.WEB_URL,
                issue.workspace.slug,
                issue.project_id,
                issue.id,
                {"state_id": str(target.id)},
                json.dumps({"state_id": str(old.id) if old else None}),
            )
            moved.append(issue.id)
    return moved
