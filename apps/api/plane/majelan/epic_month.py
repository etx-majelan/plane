# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""An epic's target month (INFRA-127), next to its start and due dates: the quarter and the monthly cycle follow"""

import re

from plane.db.models import Cycle, Issue
from plane.majelan.cycles import EXTERNAL_SOURCE
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.models import ForkSetting

KEY = "target_month"
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def is_month(value) -> bool:
    return isinstance(value, str) and MONTH.fullmatch(value) is not None


def quarter(epic: Issue, month: str | None) -> str | None:
    """The quarter ("Q1 2027") of the month, else of the start date, else of the due date"""
    if month:
        year, number = int(month[:4]), int(month[5:])
    elif epic.start_date or epic.target_date:
        day = epic.start_date or epic.target_date
        year, number = day.year, day.month
    else:
        return None
    return f"Q{(number - 1) // 3 + 1} {year}"


def months(epic_ids) -> dict:
    """Target month by epic id, in one query (epic lists)"""
    return dict(ForkSetting.objects.filter(key=KEY, issue_id__in=epic_ids).values_list("issue_id", "value"))


def status(epic: Issue) -> dict:
    month = get_setting(epic, KEY)
    cycle = (
        Cycle.objects.filter(project_id=epic.project_id, external_source=EXTERNAL_SOURCE, external_id=month).first()
        if month
        else None
    )
    return {
        "month": month,
        "quarter": quarter(epic, month),
        "cycle": {"id": str(cycle.id), "name": cycle.name} if cycle else None,
    }


def set_month(epic: Issue, month: str | None) -> dict:
    set_setting(epic, KEY, month)
    return status(epic)
