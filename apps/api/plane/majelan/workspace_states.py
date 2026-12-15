# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace states (INFRA-125): the workspace template is imposed, every project keeps a linked, synced copy"""

from dataclasses import dataclass, field
from functools import wraps

from crum import get_current_user
from django.db.models import Case, Value, When
from django.template.defaultfilters import slugify
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Issue, Project, State, StateGroup
from plane.majelan.models import ProjectStateLink, WorkspaceState
from plane.majelan.workspace_automations import apply_automations
from plane.majelan.workspace_estimates import apply_estimate

SYNCED = ("name", "description", "color", "group", "sequence")
GROUPS = tuple(group for group in StateGroup.values if group != StateGroup.TRIAGE.value)
IMPOSED = "States are set for the whole workspace, in Workspace settings > States."


def workspace_owned(view):
    """Refuses a project state write when the workspace imposes its states (triage states are not concerned)"""

    @wraps(view)
    def wrapper(self, request, *args, **kwargs):
        if WorkspaceState.objects.filter(workspace__slug=kwargs["slug"]).exists():
            return Response({"error": IMPOSED}, status=status.HTTP_400_BAD_REQUEST)
        return view(self, request, *args, **kwargs)

    return wrapper


def has_items(states) -> bool:
    return Issue.objects.filter(state__in=states).exists()


@dataclass
class Plan:
    """What syncing one project to the template changes; conflicts block the sync"""

    project: Project
    link: list = field(default_factory=list)  # (template, existing state of the same name)
    create: list = field(default_factory=list)  # templates without a copy
    update: list = field(default_factory=list)  # (state, {field: template value})
    extra: list = field(default_factory=list)  # project states outside the template, left in place
    conflicts: list = field(default_factory=list)

    @property
    def changes(self) -> bool:
        return bool(self.link or self.create or self.update)


def plan_project(project, templates) -> Plan:
    plan = Plan(project)
    links = {link.template_id: link.state for link in ProjectStateLink.objects.filter(project=project)}
    linked = {state.id for state in links.values()}
    free = {state.name.lower(): state for state in State.objects.filter(project=project).exclude(id__in=linked)}
    for template in templates:
        state = links.get(template.id)
        if state is None:
            state = free.pop(template.name.lower(), None)
            if state is None:
                plan.create.append(template)
                continue
            plan.link.append((template, state))
            if state.group != template.group and has_items([state]):
                plan.conflicts.append(f"{state.name} holds work items in group {state.group}, not {template.group}")
        diff = {name: getattr(template, name) for name in SYNCED if getattr(state, name) != getattr(template, name)}
        if "name" in diff and template.name.lower() in free:
            plan.conflicts.append(f"another state is already named {free[template.name.lower()].name}")
        if diff:
            plan.update.append((state, diff))
    plan.extra = list(free.values())
    return plan


def apply_plan(plan: Plan):
    project = plan.project
    for template, state in plan.link:
        ProjectStateLink.objects.create(template=template, project=project, state=state)
    for template in plan.create:
        # bulk_create keeps the sequence, which State.save() would replace
        (state,) = State.objects.bulk_create(
            [
                State(
                    project=project,
                    workspace_id=project.workspace_id,
                    slug=slugify(template.name),
                    created_by=get_current_user(),
                    **{name: getattr(template, name) for name in SYNCED},
                )
            ]
        )
        ProjectStateLink.objects.create(template=template, project=project, state=state)
    for state, diff in plan.update:
        State.objects.filter(pk=state.pk).update(**diff, **({"slug": slugify(diff["name"])} if "name" in diff else {}))
    set_default(project)


def set_default(project):
    """The project's default state is its copy of the template default"""
    state_id = (
        ProjectStateLink.objects.filter(project=project, template__default=True)
        .values_list("state_id", flat=True)
        .first()
    )
    if state_id and not State.objects.filter(pk=state_id, default=True).exists():
        State.objects.filter(project=project).update(
            default=Case(When(pk=state_id, then=Value(True)), default=Value(False))
        )


class Conflict(Exception):
    def __init__(self, plans):
        self.plans = plans
        super().__init__("; ".join(f"{p.project.identifier}: {', '.join(p.conflicts)}" for p in plans))


def sync_workspace(workspace, templates=None):
    """Brings every project of the workspace in line with the given template states (all by default)"""
    templates = list(templates if templates is not None else WorkspaceState.objects.filter(workspace=workspace))
    plans = [plan_project(project, templates) for project in Project.objects.filter(workspace=workspace)]
    conflicts = [plan for plan in plans if plan.conflicts]
    if conflicts:
        raise Conflict(conflicts)
    for plan in plans:
        apply_plan(plan)
    return plans


def adopt_template(project):
    """A new project of a workspace with a template takes its states instead of the defaults"""
    apply_estimate(project)  # the workspace estimate (INFRA-125 part 3), set with or without states
    templates = list(WorkspaceState.objects.filter(workspace_id=project.workspace_id))
    if not templates:
        return
    plan = plan_project(project, templates)
    apply_plan(plan)
    State.objects.filter(pk__in=[state.pk for state in plan.extra]).delete(soft=False)
    apply_automations(project)
