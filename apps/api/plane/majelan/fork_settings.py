# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Fork settings and toggles stored as JSON in ForkSetting, so a new one needs no migration (docs/fork/README.md)"""

from plane.db.models import Issue, Project, Workspace
from plane.majelan.models import ForkSetting


def _scope(scope: Workspace | Project | Issue) -> dict:
    if isinstance(scope, Issue):
        return {"workspace_id": scope.workspace_id, "project": None, "issue": scope}
    if isinstance(scope, Project):
        return {"workspace_id": scope.workspace_id, "project": scope, "issue": None}
    if isinstance(scope, Workspace):
        return {"workspace": scope, "project": None, "issue": None}
    raise TypeError(f"A fork setting belongs to a workspace, a project or a work item, not {type(scope).__name__}")


def get_setting(scope: Workspace | Project | Issue, key: str, default=None):
    """The value stored for key on exactly this scope (no inheritance), or default"""
    setting = ForkSetting.objects.filter(key=key, **_scope(scope)).only("value").first()
    return default if setting is None else setting.value


def set_setting(scope: Workspace | Project | Issue, key: str, value) -> ForkSetting:
    """Stores value (anything JSON-serializable) for key on this scope, replacing the previous one"""
    setting, _ = ForkSetting.objects.update_or_create(defaults={"value": value}, key=key, **_scope(scope))
    return setting
