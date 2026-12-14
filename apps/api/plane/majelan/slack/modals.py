# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Block Kit views of the Create a Work Item modal"""

import json

from plane.db.models import Project, ProjectMember, State
from plane.majelan.labels import usable_labels
from plane.majelan.slack.identity import MIN_ROLE

CALLBACK_ID = "create_work_item"
LINK_ID = "link_work_item"
MAX_OPTIONS = 100
PRIORITIES = [("Urgent", "urgent"), ("High", "high"), ("Medium", "medium"), ("Low", "low"), ("None", "none")]
ADD_AS = [("Work Item", "work_item"), ("Intake", "intake")]


def writable_projects(user, workspace_slug: str):
    """Unarchived projects of the workspace where user may create work items"""
    ids = ProjectMember.objects.filter(member=user, is_active=True, role__gte=MIN_ROLE).values("project_id")
    return Project.objects.filter(workspace__slug=workspace_slug, archived_at__isnull=True, id__in=ids).order_by("name")


def choices(action_id: str, project=None, projects=()) -> list[tuple[str, str]]:
    """(label, value) pairs of a select, shared by the view and the options endpoint"""
    if action_id == "project":
        return [(p.name, str(p.id)) for p in projects]
    if action_id == "labels":
        return [(lb.name, str(lb.id)) for lb in usable_labels(project.id).order_by("name")]
    if action_id == "state":
        return [(s.name, str(s.id)) for s in State.objects.filter(project=project).order_by("sequence")]
    if action_id == "assignees":
        members = ProjectMember.objects.filter(project=project, is_active=True, role__gte=MIN_ROLE).select_related(
            "member"
        )
        return [(m.member.display_name or m.member.email, str(m.member_id)) for m in members]
    if action_id == "priority":
        return PRIORITIES
    return []


def option(label: str, value: str) -> dict:
    # Slack caps option text at 75 characters
    return {"text": {"type": "plain_text", "text": label[:75]}, "value": value}


def plain(text: str) -> dict:
    return {"type": "plain_text", "text": text}


def select(action_id: str, items: list, multi=False, initial=None) -> dict:
    kind = "multi_" if multi else ""
    if len(items) > MAX_OPTIONS:
        # More than Slack allows inline: options come from the options endpoint
        element = {"type": f"{kind}external_select", "action_id": action_id, "min_query_length": 0}
    else:
        element = {"type": f"{kind}static_select", "action_id": action_id, "options": [option(*i) for i in items]}
    if multi:
        # A list of values; Slack rejects an empty initial_options
        picked = [option(*i) for i in items if i[1] in (initial or ())]
        if picked:
            element["initial_options"] = picked
        return element
    initial_option = next((option(*i) for i in items if i[1] == initial), None)
    if initial_option:
        element["initial_option"] = initial_option
    return element


def input_block(block_id: str, label: str, element: dict, optional=False, dispatch=False) -> dict:
    block = {"type": "input", "block_id": block_id, "label": plain(label), "element": element, "optional": optional}
    if dispatch:
        block["dispatch_action"] = True
    return block


def message_view(text: str, title="Create a Work Item") -> dict:
    """A modal with one section, for refusals and the offline copy"""
    return {
        "type": "modal",
        "title": plain(title),
        "close": plain("Close"),
        "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": text}}],
    }


def create_view(projects, *, project=None, message_text="", private_metadata: dict, add_as="work_item") -> dict:
    """The modal; block_ids carry the project id so Slack drops selections made for another project"""
    project_items = choices("project", projects=projects)
    if not project_items:
        return message_view("You do not have access to create work items in any project.")
    blocks = [
        input_block(
            "project",
            "Project",
            select("project", project_items, initial=str(project.id) if project else None),
            dispatch=True,
        )
    ]
    as_intake = bool(project and project.intake_view and add_as == "intake")
    if project and project.intake_view:
        radio = {
            "type": "radio_buttons",
            "action_id": "add_as",
            "options": [option(*i) for i in ADD_AS],
            "initial_option": option(*ADD_AS[1 if as_intake else 0]),
        }
        blocks.append(input_block("add_as", "Add as", radio, dispatch=True))
    blocks += [
        input_block("title", "Title", {"type": "plain_text_input", "action_id": "title", "max_length": 255}),
        input_block(
            "description",
            "Description",
            {
                "type": "plain_text_input",
                "action_id": "description",
                "multiline": True,
                # Slack rejects an empty initial_value
                **({"initial_value": message_text[:3000]} if message_text else {}),
            },
            optional=True,
        ),
    ]
    if project:
        suffix = f"-{project.id}"
        fields = [("priority", "Priority", False)]
        if not as_intake:
            fields = [("labels", "Labels", True), ("state", "State", False), *fields, ("assignees", "Assignees", True)]
        for action_id, label, multi in fields:
            items = choices(action_id, project=project)
            # Slack rejects a select without options
            if items:
                # A work item needs a label; with no label to pick, create_work_item adds "Slack"
                optional = action_id != "labels"
                blocks.append(
                    input_block(action_id + suffix, label, select(action_id, items, multi), optional=optional)
                )
        if not as_intake and private_metadata.get("source") == "shortcut":
            checkbox = {"type": "checkboxes", "action_id": "thread_sync", "options": [option("Thread Sync", "on")]}
            blocks.append(input_block("thread_sync" + suffix, "Thread Sync", checkbox, optional=True))
    meta = {**private_metadata, "project": str(project.id) if project else None, "add_as": add_as}
    return {
        "type": "modal",
        "callback_id": CALLBACK_ID,
        "title": plain("Create a Work Item"),
        "submit": plain("Create"),
        "close": plain("Cancel"),
        "private_metadata": json.dumps(meta),
        "blocks": blocks,
    }


def link_view(private_metadata: dict) -> dict:
    """The Link Work Item modal: one work item picked by the options endpoint's search"""
    element = {"type": "external_select", "action_id": "work_item", "min_query_length": 1}
    return {
        "type": "modal",
        "callback_id": LINK_ID,
        "title": plain("Link Work Item"),
        "submit": plain("Link"),
        "close": plain("Cancel"),
        "private_metadata": json.dumps(private_metadata),
        "blocks": [input_block("work_item", "Work item", element)],
    }
