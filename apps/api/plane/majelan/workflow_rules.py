# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workflow rules of a project (INFRA-131): a state change or an added label sets a state, assigns or adds a label.

Every history row of a work item is written by upstream's issue_activity task, which calls on_activities: the web app,
the API, the GitHub connector, page statuses and Slack all pass there. What a rule changes is written as the rule's
own bot user and starts no other rule, so rules cannot loop."""

import json
import uuid

from celery import shared_task
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import OperationalError, transaction

from plane.db.models import Issue, IssueAssignee, IssueLabel, Project, ProjectMember, State, StateGroup, User
from plane.majelan.api.epics import track_as
from plane.majelan.api.work_item_types import project_types
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.labels import usable_labels
from plane.majelan.models import ForkSetting
from plane.majelan.state_lock import state_lock
from plane.utils.exception_logger import log_exception
from plane.utils.uuid import is_valid_uuid

RULES_KEY = "workflow_rules"
BOT_TYPE = "MAJELAN_RULE"
STATE_CHANGED, LABEL_ADDED = "state_changed", "label_added"
NO_TYPE = "none"  # type_id of a plain work item, which has no IssueType
# trigger_id: the state or label that fires the rule; type_id and label_id: conditions (null = any);
# state_id, assignee_id and add_label_id: actions (null = none)
REFERENCES = ("trigger_id", "type_id", "label_id", "state_id", "assignee_id", "add_label_id")
ACTIONS = ("state_id", "assignee_id", "add_label_id")


def get_rules(project) -> list[dict]:
    return get_setting(project, RULES_KEY, [])


def missing(project, rule: dict) -> list[str]:
    """The fields of the rule naming something the project does not have (any more); such a rule does not run"""

    def exists(field, value) -> bool:
        if field == "type_id" and value == NO_TYPE:
            return True
        if not isinstance(value, str) or not is_valid_uuid(value):
            return False
        if field == "type_id":
            return project_types(project.workspace.slug, project.id).filter(pk=value).exists()
        if field == "assignee_id":
            # Same rule as IssueCreateSerializer: active project members with role >= MEMBER
            return ProjectMember.objects.filter(
                project=project, member_id=value, role__gte=15, is_active=True, member__is_active=True
            ).exists()
        if field == "state_id" or (field == "trigger_id" and rule["trigger"] == STATE_CHANGED):
            return State.objects.filter(project=project, pk=value).exists()
        return usable_labels(project.id).filter(pk=value).exists()

    return [field for field in REFERENCES if rule[field] is not None and not exists(field, rule[field])]


def clean_rule(project, data, rule_id: str | None = None) -> tuple[dict | None, str | None]:
    """(rule, None) from a request body, or (None, error)"""
    if not isinstance(data, dict):
        return None, "A rule is an object"
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return None, "name is a non-empty string of at most 100 characters"
    if data.get("trigger") not in (STATE_CHANGED, LABEL_ADDED):
        return None, f"trigger is {STATE_CHANGED} or {LABEL_ADDED}"
    if data.get("state_target", "item") not in ("item", "parent"):
        return None, "state_target is item or parent"
    rule = {
        "id": rule_id or str(uuid.uuid4()),
        "name": name.strip(),
        "trigger": data["trigger"],
        "state_target": data.get("state_target", "item"),
        **{field: data.get(field) for field in REFERENCES},
    }
    if not any(rule[field] for field in ACTIONS):
        return None, "A rule needs at least one action"
    unknown = missing(project, rule)
    if unknown:
        return None, f"Not in this project, or not assignable: {', '.join(unknown)}"
    # Canonical ids, compared as strings when the rule runs
    return {**rule, **{f: str(uuid.UUID(rule[f])) for f in REFERENCES if rule[f] not in (None, NO_TYPE)}}, None


@transaction.atomic
def change_rules(project, change):
    """Stores change(rules); the project row lock keeps two admins from overwriting each other"""
    Project.objects.select_for_update().get(pk=project.pk)
    set_setting(project, RULES_KEY, change(get_rules(project)))


def projects_using(state_ids) -> list[str]:
    """Identifiers of the projects with a rule that names one of these states"""
    ids = {str(state_id) for state_id in state_ids}
    stored = ForkSetting.objects.filter(
        key=RULES_KEY, project__majelan_state_links__state_id__in=ids, project__deleted_at__isnull=True
    ).select_related("project")
    return sorted(
        {
            setting.project.identifier
            for setting in stored
            for rule in setting.value
            if rule["state_id"] in ids or rule["trigger_id"] in ids
        }
    )


def rule_user(rule: dict) -> User:
    """The bot that signs what the rule does, so every history row, notification and Slack post names the rule"""
    name = f"Rule: {rule['name']}"
    user, _ = User.objects.get_or_create(
        username=f"majelan-rule-{rule['id']}",
        defaults={
            "email": f"rule-{rule['id']}@majelan.invalid",
            "display_name": name,
            "first_name": name,
            "is_bot": True,
            "bot_type": BOT_TYPE,
            "password": make_password(None),
        },
    )
    if user.display_name != name:
        user.display_name = user.first_name = name
        user.save(update_fields=["display_name", "first_name"])
    return user


def on_activities(kind: str, issue_id, project, actor_id, activities) -> None:
    """Called by upstream issue_activity once the history rows are written; queues the project's rules if any apply"""
    if issue_id is None:
        return
    if kind == "issue.activity.created":
        # No label row is written at creation: the labels an item is created with count as added
        labels = IssueLabel.objects.filter(issue_id=issue_id).values_list("label_id", flat=True)
        events = [[LABEL_ADDED, str(label_id)] for label_id in labels]
    else:
        triggers = {"state": STATE_CHANGED, "labels": LABEL_ADDED}
        events = [
            [triggers[row.field], str(row.new_identifier)]
            for row in activities
            if row.field in triggers and row.new_identifier
        ]
    if not events or not get_rules(project):
        return
    if User.objects.filter(pk=actor_id, bot_type=BOT_TYPE).exists():
        return
    run_rules.delay(str(issue_id), events)


def _open(issue) -> bool:
    return not (issue.archived_at or issue.is_draft or (issue.state and issue.state.group == StateGroup.TRIAGE))


@shared_task(autoretry_for=(OperationalError,), max_retries=3, retry_backoff=True)
def run_rules(issue_id: str, events: list):
    """Runs the project's rules the events fire, in order, on what the work item is now"""
    with transaction.atomic():
        parent_id = Issue.objects.filter(pk=issue_id).values_list("parent_id", flat=True).first()
        # Both rows in one query, in advance()'s order, so that two writers cannot deadlock
        locked = {
            str(issue.id): issue
            for issue in Issue.objects.filter(pk__in=[issue_id, parent_id])
            .select_related("state", "project__workspace")
            .select_for_update(of=("self",))
            .order_by("id")
        }
        issue = locked.get(issue_id)
        if issue is None or not _open(issue):
            return
        labels = {str(pk) for pk in IssueLabel.objects.filter(issue=issue).values_list("label_id", flat=True)}
        # An event undone since (moved again, label removed) fires nothing: the later change wins
        now = {STATE_CHANGED: {str(issue.state_id)}, LABEL_ADDED: labels}
        events = [(trigger, pk) for trigger, pk in events if pk in now[trigger]]
        type_id = str(issue.type_id) if issue.type_id else NO_TYPE
        matched = [
            rule
            for rule in get_rules(issue.project)
            if any(rule["trigger"] == trigger and rule["trigger_id"] in (None, pk) for trigger, pk in events)
            and rule["type_id"] in (None, type_id)
            and (rule["label_id"] is None or rule["label_id"] in labels)
            and not missing(issue.project, rule)
        ]
        for rule in matched:
            try:
                with transaction.atomic():
                    _apply(rule, issue_id, str(issue.parent_id) if str(issue.parent_id) in locked else None)
            except OperationalError:
                raise
            except Exception as e:
                log_exception(e)


def _apply(rule: dict, issue_id: str, parent_id: str | None) -> None:
    # Read again (the rows are locked): an earlier rule may have changed the item
    issue = Issue.objects.select_related("state", "workspace").get(pk=issue_id)
    actor = rule_user(rule)
    audit = {"project_id": issue.project_id, "workspace_id": issue.workspace_id, "created_by": actor}
    new, old = {}, {}
    if rule["state_id"]:
        target = issue
        if rule["state_target"] == "parent":
            target = Issue.objects.select_related("state", "workspace").get(pk=parent_id) if parent_id else None
        if (
            target is not None
            and target.project_id == issue.project_id
            and _open(target)
            and str(target.state_id) != rule["state_id"]
            and state_lock(target) is None
        ):
            before = {"state_id": str(target.state_id) if target.state_id else None}
            target.state = State.objects.get(pk=rule["state_id"])
            target.updated_by = actor
            target.save(update_fields=["state", "updated_by", "updated_at"], disable_auto_set_user=True)
            if target is issue:
                new["state_id"], old["state_id"] = rule["state_id"], before["state_id"]
            else:
                _track(actor, target, {"state_id": rule["state_id"]}, before)
    for field, key, model, column in (
        ("assignee_id", "assignee_ids", IssueAssignee, "assignee_id"),
        ("add_label_id", "label_ids", IssueLabel, "label_id"),
    ):
        if not rule[field]:
            continue
        ids = [str(pk) for pk in model.objects.filter(issue=issue).values_list(column, flat=True)]
        if rule[field] not in ids:
            # bulk_create keeps created_by, which save() would clear
            model.objects.bulk_create([model(issue=issue, **{column: rule[field]}, **audit)])
            new[key], old[key] = [*ids, rule[field]], ids
    if new:
        _track(actor, issue, new, old)


def _track(actor, issue, new: dict, old: dict) -> None:
    transaction.on_commit(
        lambda: track_as(
            str(actor.id),
            settings.WEB_URL,
            issue.workspace.slug,
            issue.project_id,
            issue.id,
            new,
            json.dumps(old),
            subscriber=False,
        ),
        robust=True,
    )
