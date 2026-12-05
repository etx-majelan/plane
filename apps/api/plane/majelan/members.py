# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""`project_member` webhook event: Plane sends none for membership changes, Kiln needs them."""

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_init, post_save
from django.dispatch import receiver

from plane.bgtasks.webhook_task import webhook_send_task
from plane.db.models import Project, ProjectMember, Webhook, WorkspaceMember

EVENT = "project_member"
# Fields that change who sees what; preference saves (view_props...) send nothing.
TRACKED = ("role", "is_active", "deleted_at")


def notify_membership(workspace_id, project_ids=None):
    """After commit, sends `project_member` to the workspace's active webhooks subscribed to project events:
    one per project, or one with null ids for a workspace-level change."""

    def send():
        webhooks = list(
            Webhook.objects.filter(workspace_id=workspace_id, is_active=True, project=True).select_related("workspace")
        )
        if not webhooks:
            return
        if project_ids is None:
            data = [{"project_id": None, "project_identifier": None}]
        else:
            data = [
                {"project_id": str(p.id), "project_identifier": p.identifier}
                for p in Project.all_objects.filter(id__in=list(project_ids)).only("id", "identifier")
            ]
        for webhook in webhooks:
            for event_data in data:
                webhook_send_task.delay(
                    webhook_id=str(webhook.id),
                    slug=webhook.workspace.slug,
                    event=EVENT,
                    event_data=event_data,
                    action="update",
                    current_site=settings.WEB_URL or "",
                    activity=None,
                )

    transaction.on_commit(send)


def _snapshot(instance):
    # __dict__ only: reading a deferred field here would cost a query per loaded row.
    return tuple(instance.__dict__.get(f) for f in TRACKED)


@receiver(post_init, sender=ProjectMember)
@receiver(post_init, sender=WorkspaceMember)
def _remember(sender, instance, **kwargs):
    instance._majelan_membership = _snapshot(instance)


def _changed(instance, created):
    before, now = getattr(instance, "_majelan_membership", None), _snapshot(instance)
    instance._majelan_membership = now
    return created or before != now


@receiver(post_save, sender=ProjectMember)
def _project_member_saved(sender, instance, created, **kwargs):
    if _changed(instance, created):
        notify_membership(instance.workspace_id, [instance.project_id])


@receiver(post_save, sender=WorkspaceMember)
def _workspace_member_saved(sender, instance, created, **kwargs):
    if _changed(instance, created):
        notify_membership(instance.workspace_id)


@receiver(post_delete, sender=ProjectMember)
def _project_member_deleted(sender, instance, **kwargs):
    notify_membership(instance.workspace_id, [instance.project_id])


@receiver(post_delete, sender=WorkspaceMember)
def _workspace_member_deleted(sender, instance, **kwargs):
    notify_membership(instance.workspace_id)
