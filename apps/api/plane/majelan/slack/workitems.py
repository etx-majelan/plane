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
from plane.db.models import Intake, IntakeIssue, Issue, IssueLink, State, StateGroup
from plane.db.models.intake import SourceType
from plane.majelan.api.epics import track_as


def triage_state(project) -> State:
    """The project's triage state, created as the intake view does when missing"""
    state = State.triage_objects.filter(project=project).first()
    return state or State.objects.create(
        name="Triage",
        group=StateGroup.TRIAGE.value,
        project=project,
        workspace_id=project.workspace_id,
        color="#4E5355",
        sequence=65000,
        default=False,
    )


def create_work_item(
    project, user, title: str, description_html: str, permalink: str | None = None, as_intake=False, **fields
) -> Issue:
    """Create the work item or intake request as user, with its Slack link; history and webhooks follow the commit"""
    data = {"name": title, "description_html": description_html, **fields}
    if as_intake:
        data["state_id"] = str(triage_state(project).id)
    with impersonate(user):
        serializer = IssueCreateSerializer(
            data=data,
            context={
                "project_id": project.id,
                "workspace_id": project.workspace_id,
                "default_assignee_id": project.default_assignee_id,
                "allow_triage_state": as_intake,
            },
        )
        serializer.is_valid(raise_exception=True)
        issue = serializer.save()
        link = permalink and IssueLink.objects.create(issue=issue, project=project, title="Slack thread", url=permalink)
        intake_issue = None
        if as_intake:
            # The web assumes the Intake row exists; projects that never opened Intake have none
            intake = Intake.objects.filter(project=project).first() or Intake.objects.create(
                project=project, workspace_id=project.workspace_id, name=project.name, is_default=True
            )
            intake_issue = IntakeIssue.objects.create(
                intake=intake, project=project, issue=issue, source=SourceType.IN_APP
            )
    link_data = link and json.dumps(IssueLinkSerializer(link).data, cls=DjangoJSONEncoder)
    actor, origin = str(user.id), settings.WEB_URL

    def dispatch():
        if intake_issue:
            issue_activity.delay(
                type="issue.activity.created",
                requested_data=json.dumps(data, cls=DjangoJSONEncoder),
                actor_id=actor,
                issue_id=str(issue.id),
                project_id=str(project.id),
                current_instance=None,
                epoch=int(timezone.now().timestamp()),
                notification=True,
                origin=origin,
                intake=str(intake_issue.id),
            )
        else:
            track_as(actor, origin, project.workspace.slug, project.id, issue.id, data, None)
        if link:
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
