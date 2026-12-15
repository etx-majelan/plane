# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace estimate (INFRA-125 part 3): one estimate system and its points, imposed on every project.
Each project keeps its own Estimate rows (work items point at them), synced point by point on the key."""

from functools import wraps

from crum import get_current_user
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Estimate, EstimatePoint, Issue, Project, Workspace
from plane.db.models.estimate import EstimateType
from plane.majelan.models import ForkSetting
from plane.utils.cache import invalidate_cache_directly
from plane.utils.estimate import is_numeric_estimate

KEY = "estimate"
MIN_POINTS, MAX_POINTS = 2, 6
IMPOSED = "Estimates are set for the whole workspace, in Workspace settings > Estimates."


def workspace_estimate(workspace_id) -> dict | None:
    setting = ForkSetting.objects.filter(workspace_id=workspace_id, project=None, issue=None, key=KEY).first()
    return None if setting is None else setting.value


def projects(workspace_id):
    return Project.all_objects.filter(workspace_id=workspace_id, deleted_at__isnull=True)


def validate(workspace_id, value) -> str | None:
    """Checks the shape, then refuses changes that would drop an estimate some work item carries"""
    if not isinstance(value, dict) or value.get("type") not in EstimateType.values:
        return f"type is one of {', '.join(EstimateType.values)}"
    points = value.get("points")
    if not isinstance(points, list) or not MIN_POINTS <= len(points) <= MAX_POINTS:
        return f"points is a list of {MIN_POINTS} to {MAX_POINTS} values"
    values = [point.get("value") if isinstance(point, dict) else None for point in points]
    if not all(isinstance(v, str) and v.strip() and len(v) <= 20 for v in values):
        return "Each point has a value of 1 to 20 characters"
    if len({v.strip() for v in values}) != len(values):
        return "Point values must be different"
    if value["type"] != EstimateType.CATEGORIES and not all(is_numeric_estimate(v) for v in values):
        return "Points and time estimates take numbers (time in minutes)"
    # every work item of the workspace that carries a point, whichever estimate apply_estimate ends up reusing
    used = Issue.all_objects.filter(project__in=projects(workspace_id), estimate_point__deleted_at=None).exclude(
        estimate_point=None
    )
    if used.exclude(estimate_point__estimate__type=value["type"]).exists():
        return "The estimate system cannot change while work items carry an estimate"
    if used.exclude(estimate_point__key__in=range(1, len(points) + 1)).exists():
        return "A point that work items carry cannot be removed"
    return None


def normalized(value) -> dict:
    return {
        "type": value["type"],
        "points": [{"key": i, "value": p["value"].strip()} for i, p in enumerate(value["points"], 1)],
    }


def apply_estimate(project, value: dict | None = None):
    """Brings the project's active estimate in line with the workspace one, keeping existing point rows"""
    value = value if value is not None else workspace_estimate(project.workspace_id)
    if value is None:
        return
    user = get_current_user()
    estimate = Estimate.objects.filter(pk=project.estimate_id).first()
    if estimate is None:
        name = dict(EstimateType.choices)[value["type"]]
        estimate = Estimate.objects.filter(project=project, name=name).first() or Estimate.objects.create(
            project=project, workspace_id=project.workspace_id, name=name, type=value["type"], created_by=user
        )
    Estimate.objects.filter(pk=estimate.pk).update(type=value["type"], last_used=True)
    existing = {point.key: point for point in EstimatePoint.objects.filter(estimate=estimate)}
    for point in value["points"]:
        current = existing.pop(point["key"], None)
        if current is None:
            EstimatePoint.objects.create(
                estimate=estimate,
                project=project,
                workspace_id=project.workspace_id,
                key=point["key"],
                value=point["value"],
                created_by=user,
            )
        elif current.value != point["value"]:
            EstimatePoint.objects.filter(pk=current.pk).update(value=point["value"])
    # validate() refused removing a point an item carries, so these rows are unused
    EstimatePoint.objects.filter(pk__in=[point.pk for point in existing.values()]).delete(soft=False)
    Project.all_objects.filter(pk=project.pk).update(estimate=estimate)


def set_estimate(workspace: Workspace, value: dict) -> dict:
    """Stores the workspace estimate and syncs it onto every project (archived ones included)"""
    value = normalized(value)
    ForkSetting.objects.update_or_create(
        workspace=workspace, project=None, issue=None, key=KEY, defaults={"value": value}
    )
    for project in projects(workspace.id):
        apply_estimate(project, value)
    invalidate_cache_directly(path=f"/api/workspaces/{workspace.slug}/estimates/", user=False, multiple=True)
    return value


def estimate_owned(view):
    """Once the workspace sets the estimate: refuses project estimate writes, and project PATCHes changing it"""

    @wraps(view)
    def wrapper(self, request, *args, **kwargs):
        if "project_id" in kwargs:
            if ForkSetting.objects.filter(workspace__slug=kwargs["slug"], project=None, issue=None, key=KEY).exists():
                return Response({"error": IMPOSED}, status=status.HTTP_400_BAD_REQUEST)
        else:
            data = request.data if isinstance(request.data, dict) else {}
            project = Project.objects.filter(pk=kwargs["pk"], workspace__slug=kwargs["slug"]).first()
            if "estimate" in data and project and workspace_estimate(project.workspace_id) is not None:
                if str(data["estimate"] or "") != str(project.estimate_id or ""):
                    return Response({"error": IMPOSED}, status=status.HTTP_400_BAD_REQUEST)
        return view(self, request, *args, **kwargs)

    return wrapper
