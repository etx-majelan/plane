# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

from crum import impersonate
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from plane.app.serializers import IssueCreateSerializer, IssueLinkSerializer
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.issue_description_version_task import issue_description_version_task
from plane.db.models import Issue, IssueLink
from plane.majelan.api.epics import track_as


def create_work_item(project, user, title: str, description_html: str, permalink: str) -> Issue:
    """Create the work item as user, with its Slack link; history rows and webhooks follow the commit"""
    data = {"name": title, "description_html": description_html}
    with impersonate(user):
        serializer = IssueCreateSerializer(
            data=data,
            context={
                "project_id": project.id,
                "workspace_id": project.workspace_id,
                "default_assignee_id": project.default_assignee_id,
            },
        )
        serializer.is_valid(raise_exception=True)
        issue = serializer.save()
        link = IssueLink.objects.create(issue=issue, project=project, title="Slack thread", url=permalink)
    link_data = json.dumps(IssueLinkSerializer(link).data, cls=DjangoJSONEncoder)
    actor, origin = str(user.id), settings.WEB_URL

    def dispatch():
        track_as(actor, origin, project.workspace.slug, project.id, issue.id, data, None)
        issue_activity.delay(
            type="link.activity.created",
            requested_data=link_data,
            actor_id=actor,
            issue_id=str(issue.id),
            project_id=str(project.id),
            current_instance=None,
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=origin,
        )
        issue_description_version_task.delay(
            updated_issue=json.dumps(data, cls=DjangoJSONEncoder),
            issue_id=str(issue.id),
            user_id=actor,
            is_creating=True,
        )

    transaction.on_commit(dispatch, robust=True)
    return issue
