# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The bot comment listing a pull request's linked work items"""

from django.conf import settings

from plane.majelan.github.models import GitPullRequest, GitWorkItemLink

MARKER = "<!-- majelan-plane-links -->"


def comment_body(pr: GitPullRequest) -> str | None:
    """Automation links first, then by key; None when there is nothing to say and no comment yet"""
    links = sorted(
        GitWorkItemLink.objects.filter(pull_request=pr, issue__deleted_at__isnull=True).select_related(
            "issue__project", "issue__workspace"
        ),
        key=lambda link: (not link.automation, link.issue.project.identifier, link.issue.sequence_id),
    )
    if not links:
        return None if pr.bot_comment_id is None else f"{MARKER}\nNo linked work items in Plane."
    web_url = (settings.WEB_URL or "").rstrip("/")
    lines = []
    for link in links:
        issue = link.issue
        key = f"{issue.project.identifier}-{issue.sequence_id}"
        title = issue.name.replace("[", "\\[").replace("]", "\\]")
        lines.append(f"- [{key} {title}]({web_url}/{issue.workspace.slug}/browse/{key}/)")
    return "\n".join([MARKER, "Linked work items in Plane:", *lines])
