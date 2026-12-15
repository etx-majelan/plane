# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace automations (INFRA-125 part 2): the GitHub and page-status state mappings and auto-archive/auto-close,
set once per workspace on template states and resolved in each project through its ProjectStateLink"""

from functools import wraps

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Project, Workspace
from plane.majelan.models import ForkSetting, ProjectStateLink, WorkspaceState

GITHUB = "github_state_mapping"
PAGES = "page_status_mapping"
AUTOMATIONS = "automations"
AUTOMATION_FIELDS = ("archive_in", "close_in", "default_state")
IMPOSED = "This setting is set for the whole workspace, in Workspace settings > Automations."


def workspace_value(workspace_id, key):
    setting = ForkSetting.objects.filter(workspace_id=workspace_id, project=None, issue=None, key=key).first()
    return None if setting is None else setting.value


def imposed(workspace_id, key) -> bool:
    """True once the workspace holds a value for key: projects can no longer change their own"""
    return workspace_value(workspace_id, key) is not None


def resolve(project, template_mapping: dict) -> dict:
    """{key: template id} -> {key: the project's copy of that state}, None where the project has no copy"""
    links = {
        str(template_id): str(state_id)
        for template_id, state_id in ProjectStateLink.objects.filter(project=project).values_list(
            "template_id", "state_id"
        )
    }
    return {key: links.get(template_id) if template_id else None for key, template_id in template_mapping.items()}


def project_mapping(project, key, keys) -> dict | None:
    """The workspace mapping for key resolved in the project, or None when the workspace has not set one"""
    stored = workspace_value(project.workspace_id, key)
    if stored is None:
        return None
    return resolve(project, {name: stored.get(name) for name in keys})


def validate_template_mapping(workspace, mapping, keys, label: str) -> str | None:
    if (
        not isinstance(mapping, dict)
        or not set(mapping) <= set(keys)
        or not all(value is None or isinstance(value, str) for value in mapping.values())
    ):
        return f"{label} maps to workspace state ids or null"
    ids = {value for value in mapping.values() if value is not None}
    if WorkspaceState.objects.filter(workspace=workspace, id__in=ids).count() != len(ids):
        return "A state is not a workspace state"
    return None


def set_mapping(workspace, key, keys, mapping: dict):
    ForkSetting.objects.update_or_create(
        workspace=workspace, project=None, issue=None, key=key, defaults={"value": {k: mapping.get(k) for k in keys}}
    )


def automations(workspace_id) -> dict | None:
    return workspace_value(workspace_id, AUTOMATIONS)


def apply_automations(project, values: dict | None = None):
    """Writes the workspace auto-archive/auto-close values onto the project, where upstream's tasks read them"""
    values = values if values is not None else automations(project.workspace_id)
    if values is None:
        return
    close_state = resolve(project, {"close_state": values.get("close_state")})["close_state"]
    Project.all_objects.filter(pk=project.pk).update(
        archive_in=values["archive_in"], close_in=values["close_in"], default_state_id=close_state
    )


def set_automations(workspace: Workspace, values: dict):
    """Stores the workspace values and writes them onto every project of the workspace (archived ones included)"""
    values = {"archive_in": values["archive_in"], "close_in": values["close_in"], "close_state": values["close_state"]}
    ForkSetting.objects.update_or_create(
        workspace=workspace, project=None, issue=None, key=AUTOMATIONS, defaults={"value": values}
    )
    for project in Project.all_objects.filter(workspace=workspace, deleted_at__isnull=True):
        apply_automations(project, values)


def references(template) -> bool:
    """True when a workspace mapping or the auto-close state uses the template state"""
    template_id = str(template.id)
    for key in (GITHUB, PAGES):
        if template_id in (workspace_value(template.workspace_id, key) or {}).values():
            return True
    return (automations(template.workspace_id) or {}).get("close_state") == template_id


def automations_owned(view):
    """Refuses a project write that changes auto-archive/auto-close once the workspace sets them"""

    @wraps(view)
    def wrapper(self, request, *args, **kwargs):
        data = request.data if isinstance(request.data, dict) else {}
        fields = [name for name in AUTOMATION_FIELDS if name in data]
        if fields:
            project = Project.objects.filter(pk=kwargs["pk"], workspace__slug=kwargs["slug"]).first()
            if project and imposed(project.workspace_id, AUTOMATIONS):
                current = {"archive_in": project.archive_in, "close_in": project.close_in}
                current["default_state"] = str(project.default_state_id) if project.default_state_id else None
                if any(data[name] != current[name] for name in fields):
                    return Response({"error": IMPOSED}, status=status.HTTP_400_BAD_REQUEST)
        return view(self, request, *args, **kwargs)

    return wrapper
