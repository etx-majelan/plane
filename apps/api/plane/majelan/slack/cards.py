# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The work item card posted in threads, channels and link previews"""

from plane.majelan.slack import escape
from plane.majelan.slack.tasks import issue_key, issue_url


def button(text: str, **extra) -> dict:
    return {"type": "button", "text": {"type": "plain_text", "text": text}, **extra}


def work_item_blocks(issue) -> list:
    """Title, key, state, priority, assignees, and the View in Plane, Add me to Assignees and Edit buttons"""
    # IssueAssignee rows are soft deleted, so removed assignees stay in the plain relation
    assignees = issue.assignees.filter(issue_assignee__deleted_at__isnull=True)
    names = ", ".join(escape(u.display_name or u.email) for u in assignees) or "None"
    fields = [
        ("State", escape(issue.state.name) if issue.state else "None"),
        ("Priority", (issue.priority or "none").capitalize()),
        ("Assignees", names),
    ]
    value = str(issue.id)
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{escape(issue.name)}*\n{issue_key(issue)}"}},
        {"type": "section", "fields": [{"type": "mrkdwn", "text": f"*{k}*\n{v}"} for k, v in fields]},
        {
            "type": "actions",
            "elements": [
                button("View in Plane", action_id="view_in_plane", url=issue_url(issue)),
                button("Add me to Assignees", action_id="add_me", value=value),
                button("Edit", action_id="edit", value=value),
            ],
        },
    ]
