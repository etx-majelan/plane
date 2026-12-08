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
    stored = GitProjectSettings.objects.filter(project=project).values_list("state_mapping", flat=True).first() or {}
    return {**default_mapping(project), **{event: stored[event] for event in EVENTS if event in stored}}


def target_state(project, event) -> State | None:
    state_id = effective_mapping(project).get(event)
    return State.objects.filter(project=project, id=state_id).first() if state_id else None


def is_forward(current: State, target: State) -> bool:
    if "cancelled" in (current.group, target.group):
        return False
    return (GROUP_RANK[target.group], target.sequence) > (GROUP_RANK[current.group], current.sequence)


def may_move(current: State | None, target: State, back_from_id: str | None) -> bool:
    if current is None:
        return True
    if current == target or "cancelled" in (current.group, target.group):
        return False
    return is_forward(current, target) or str(current.id) == back_from_id


def advance(issue_ids: Iterable, event: str) -> list:
    """Move each work item to the event's mapped state when that is later than its own (or BACK_FROM allows it);
    returns the ids moved"""
    moved, targets, bot = [], {}, None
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
                back_from = BACK_FROM.get(event)
                targets[issue.project_id] = (
                    target_state(issue.project, event),
                    back_from and effective_mapping(issue.project).get(back_from),
                )
            (target, back_from_id), old = targets[issue.project_id], issue.state
            if target is None or not may_move(old, target, back_from_id):
                continue
            bot = bot or bot_user()
            issue.state, issue.updated_by = target, bot
            issue.save(update_fields=["state", "updated_by", "updated_at"], disable_auto_set_user=True)
            track_as(
                str(bot.id),
                settings.WEB_URL,
                issue.workspace.slug,
                issue.project_id,
                issue.id,
                {"state_id": str(target.id)},
                json.dumps({"state_id": str(old.id) if old else None}),
            )
            moved.append(issue.id)
    return moved
