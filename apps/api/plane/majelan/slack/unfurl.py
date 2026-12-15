# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Link previews of Plane URLs, and the work item card's Add me to Assignees and Edit buttons"""

import json
import re
from urllib.parse import urlparse

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from slack_sdk import WebClient

from plane.db.models import Cycle, Issue, IssueAssignee, Module, Page, Project, ProjectMember
from plane.majelan.github.keys import resolve_keys
from plane.majelan.progress import progress
from plane.majelan.slack import escape, reply
from plane.majelan.slack.cards import button, work_item_blocks
from plane.majelan.slack.config import get_config
from plane.majelan.slack.create import notify, read
from plane.majelan.slack.identity import plane_user
from plane.majelan.slack.link import readable_issues
from plane.majelan.slack.modals import choices, input_block, message_view, plain, select
from plane.majelan.slack.tasks import issue_key
from plane.majelan.slack.workitems import update_work_item
from plane.utils.exception_logger import log_exception

EDIT_ID = "edit_work_item"
TITLE = "Edit"
GUEST = 5
NO_ACCOUNT = "No Plane account matches your Slack email, so the work item was not changed."
NO_ACCESS = "You do not have access to edit work items in that project."
NO_LABEL = "This work item has no label: add one in Plane first."
FAILED = "Something went wrong while updating the work item; try again in a moment."
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PROJECT = rf"/(?P<slug>[^/]+)/projects/(?P<project>{_UUID})"
# The project pattern takes any other tab, so it comes last
PATHS = [
    ("work_item", r"/(?P<slug>[^/]+)/browse/(?P<identifier>[a-z0-9]+)-(?P<sequence>\d+)/?"),
    ("work_item", rf"{_PROJECT}/issues/(?P<id>{_UUID})/?"),
    ("cycle", rf"{_PROJECT}/cycles/(?P<id>{_UUID})/?"),
    ("module", rf"{_PROJECT}/modules/(?P<id>{_UUID})/?"),
    ("page", rf"{_PROJECT}/pages/(?P<id>{_UUID})/?"),
    ("project", rf"{_PROJECT}(/.*)?"),
]
PATHS = [(kind, re.compile(pattern, re.I)) for kind, pattern in PATHS]


def parse(url: str) -> tuple[str, dict] | None:
    """(kind, path parameters) of a Plane URL of this instance"""
    parsed, web = urlparse(url), urlparse(settings.WEB_URL or "")
    if not web.netloc or parsed.netloc != web.netloc:
        return None
    for kind, pattern in PATHS:
        match = pattern.fullmatch(parsed.path)
        if match:
            return kind, match.groupdict()
    return None


def readable_projects(user, workspace_slug: str):
    """Projects whose cycles, modules and pages user may view: members above guest, guests with all features"""
    members = ProjectMember.objects.filter(member=user, is_active=True).filter(
        Q(role__gt=GUEST) | Q(project__guest_view_all_features=True)
    )
    return Project.objects.filter(
        workspace__slug=workspace_slug, archived_at__isnull=True, id__in=members.values("project_id")
    )


def find(kind: str, params: dict, user, workspace_slug: str):
    """The object the URL names, if user may read it"""
    if params["slug"] != workspace_slug:
        return None
    if kind == "work_item":
        issues = readable_issues(user, workspace_slug).select_related("project", "workspace", "state")
        if params.get("id"):
            return issues.filter(pk=params["id"], project_id=params["project"]).first()
        issue = issues.filter(project__identifier__iexact=params["identifier"], sequence_id=params["sequence"]).first()
        if issue is None:
            # The old key of a moved work item (INFRA-133)
            moved = resolve_keys(workspace_slug, [f"{params['identifier']}-{params['sequence']}"])
            issue = issues.filter(pk__in=[moved_issue.id for moved_issue in moved.values()]).first()
        return issue
    projects = readable_projects(user, workspace_slug).filter(pk=params["project"])
    if kind == "project":
        return projects.select_related("project_lead").first()
    if kind in ("cycle", "module"):
        model = Cycle if kind == "cycle" else Module
        return model.objects.filter(pk=params["id"], project__in=projects).select_related("project").first()
    pages = Page.objects.filter(
        pk=params["id"], project_pages__project__in=projects, project_pages__deleted_at__isnull=True
    )
    return pages.filter(Q(access=0) | Q(owned_by=user)).first()


def cycle_status(cycle) -> str:
    now = timezone.now()
    if not cycle.start_date or not cycle.end_date:
        return "Draft"
    if cycle.start_date > now:
        return "Upcoming"
    return "Completed" if cycle.end_date < now else "In Progress"


def section(text: str) -> dict:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def field_block(fields: list) -> dict:
    return {"type": "section", "fields": [{"type": "mrkdwn", "text": f"*{k}*\n{v}"} for k, v in fields]}


def actions(elements: list) -> dict:
    return {"type": "actions", "elements": elements}


def create_button(project_id) -> dict:
    return button("Create Work Item", action_id="create_from_card", value=str(project_id))


def blocks(kind: str, obj, url: str) -> list:
    """The preview of a readable object; url is the shared link"""
    if kind == "work_item":
        return work_item_blocks(obj)
    view = button("View in Plane", action_id="view_in_plane", url=url)
    if kind == "page":
        text = f"*{escape(obj.name or 'Untitled')}*"
        # A private page is previewed for its owner, without its content
        if obj.access == 0 and obj.description_stripped:
            text += "\n" + escape(obj.description_stripped[:100])
        return [section(text), actions([view])]
    if kind == "project":
        lead = obj.project_lead
        fields = [
            ("Members", str(ProjectMember.objects.filter(project=obj, is_active=True).count())),
            ("Lead", escape(lead.display_name or lead.email) if lead else "None"),
        ]
        return [section(f"*{escape(obj.name)}*"), field_block(fields), actions([view, create_button(obj.id)])]
    if kind == "cycle":
        start, end, status = obj.start_date, obj.end_date, cycle_status(obj)
        issues = Issue.issue_objects.filter(issue_cycle__cycle=obj, issue_cycle__deleted_at__isnull=True)
    else:
        start, end, status = obj.start_date, obj.target_date, obj.get_status_display()
        issues = Issue.issue_objects.filter(issue_module__module=obj, issue_module__deleted_at__isnull=True)
    counts = progress(issues)
    duration = f"{start:%b %d, %Y} - {end:%b %d, %Y}" if start and end else "None"
    fields = [
        ("Project", escape(obj.project.name)),
        ("Status", status),
        ("Duration", duration),
        ("Progress", f"{counts['completed']} of {counts['total']} done ({counts['completion']:.0%})"),
    ]
    return [section(f"*{escape(obj.name)}*"), field_block(fields), actions([create_button(obj.project_id)])]


def on_link_shared(config, envelope: dict, client) -> None:
    """Unfurl the links the sharer may read; Slack shows nothing for the others"""
    event = envelope["event"]
    user = plane_user(envelope["team_id"], event["user"], client)
    if user is None:
        return
    unfurls = {}
    for shared in event.get("links") or []:
        found = parse(shared["url"])
        obj = found and find(*found, user, config.workspace_slug)
        if obj:
            unfurls[shared["url"]] = {"blocks": blocks(found[0], obj, shared["url"])}
    if not unfurls:
        return
    if event.get("source") == "composer":
        target = {"unfurl_id": event["unfurl_id"], "source": "composer"}
    else:
        target = {"channel": event["channel"], "ts": event["message_ts"]}
    client.chat_unfurl(unfurls=unfurls, **target)


def card_meta(payload: dict) -> dict:
    """Who clicked which work item, and where the card is so it can be refreshed"""
    container = payload.get("container") or {}
    return {
        "team": payload["team"]["id"],
        "user": payload["user"]["id"],
        "issue": payload["actions"][0]["value"],
        "channel": container.get("channel_id") or (payload.get("channel") or {}).get("id"),
        "ts": container.get("message_ts"),
        "url": container.get("app_unfurl_url") if container.get("is_app_unfurl") else None,
    }


def check(config, client, meta: dict):
    return reply.check(config, client, meta, no_account=NO_ACCOUNT, no_access=NO_ACCESS)


def refresh(client, meta: dict, issue) -> None:
    """The card shows the change: a preview is unfurled again, a bot message updated"""
    card = work_item_blocks(issue)
    if meta.get("url"):
        client.chat_unfurl(channel=meta["channel"], ts=meta["ts"], unfurls={meta["url"]: {"blocks": card}})
    elif meta.get("ts"):
        text = f"{issue_key(issue)} {escape(issue.name)}"
        client.chat_update(channel=meta["channel"], ts=meta["ts"], text=text, blocks=card)


def assignee_ids(issue):
    return IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)


def visible(project, assignees) -> list[str]:
    """The assignees the modal can show: the selectable members"""
    selectable = {value for _, value in choices("assignees", project=project)}
    return [a for a in assignees if a in selectable]


def edit_view(issue, meta: dict) -> dict:
    project = issue.project
    assignees = [str(a) for a in assignee_ids(issue)]
    title = {"type": "plain_text_input", "action_id": "title", "max_length": 255, "initial_value": issue.name}
    fields = [
        ("state", "State", False, str(issue.state_id) if issue.state_id else None),
        ("priority", "Priority", False, issue.priority or "none"),
        ("assignees", "Assignees", True, assignees),
    ]
    blocks_ = [input_block("title", "Title", title)]
    for action_id, label, multi, initial in fields:
        items = choices(action_id, project=project)
        # Slack rejects a select without options
        if items:
            blocks_.append(input_block(action_id, label, select(action_id, items, multi, initial), optional=True))
    return {
        "type": "modal",
        "callback_id": EDIT_ID,
        "title": plain(TITLE),
        "submit": plain("Save Changes"),
        "close": plain("Cancel"),
        # The options endpoint reads project for selects past Slack's inline limit; assignees is what was pre-filled
        "private_metadata": json.dumps({**meta, "project": str(project.id), "assignees": visible(project, assignees)}),
        "blocks": blocks_,
    }


def open_edit(config, client, payload: dict) -> dict:
    """The Edit modal for the clicked work item, or a one-section refusal"""
    meta = card_meta(payload)
    user, issue, reason = check(config, client, meta)
    return message_view(reason, TITLE) if reason else edit_view(issue, meta)


def submit_edit(payload: dict) -> dict | None:
    view = payload["view"]
    fields = read(view["state"]["values"])
    if not (fields.get("title") or "").strip():
        return {"response_action": "errors", "errors": {"title": "Enter a title."}}
    try:
        edit_from_modal.delay(fields, json.loads(view["private_metadata"]))
    except Exception as e:
        log_exception(e)
        return {"response_action": "errors", "errors": {"title": FAILED}}
    return None


def add_me(payload: dict) -> None:
    add_me_to_assignees.delay(card_meta(payload))


def _apply(meta: dict, change) -> None:
    """Check the clicker again, apply change(user, issue) -> data, refresh the card; refusals go to the clicker"""
    config = get_config()
    if config is None:
        return
    client = WebClient(token=config.bot_token)
    try:
        user, issue, reason = check(config, client, meta)
        if reason is None:
            with transaction.atomic():
                update_work_item(issue, user, change(user, issue))
            issue = Issue.issue_objects.select_related("project", "workspace", "state").get(pk=issue.pk)
    except ValidationError as e:
        # An item from before labels were required: say why instead of FAILED
        reason = NO_LABEL if "label_ids" in e.detail else FAILED
        if reason is FAILED:
            log_exception(e)
    except Exception as e:
        log_exception(e)
        reason = FAILED
    try:
        if reason:
            notify(client, meta, reason)
        else:
            refresh(client, meta, issue)
    except Exception as e:
        log_exception(e)


@shared_task
def add_me_to_assignees(meta: dict):
    def change(user, issue):
        assignees = {str(a) for a in assignee_ids(issue)}
        return {"assignee_ids": sorted(assignees | {str(user.id)})}

    _apply(meta, change)


@shared_task
def edit_from_modal(fields: dict, meta: dict):
    def change(user, issue):
        data = {"name": fields["title"].strip()}
        if fields.get("state"):
            data["state_id"] = fields["state"]
        if fields.get("priority"):
            data["priority"] = fields["priority"]
        # Absent when the project has no member to pick, so assignees are left as they are
        # Sent only when changed: the select cannot show guests or inactive assignees, and the web's serializer
        # keeps only active members from a new list, so an untouched field must not reach it
        picked = fields.get("assignees") or []
        if "assignees" in fields and sorted(picked) != sorted(meta.get("assignees") or []):
            data["assignee_ids"] = picked
        return data

    _apply(meta, change)
