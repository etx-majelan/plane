# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""One cycle per calendar month in every project: a work phase, then a buffer of 5 working days for the retro."""

import calendar
import logging
from datetime import date, datetime, time, timedelta

import pytz
from celery import shared_task
from crum import impersonate
from dateutil.easter import easter
from django.db.models import Q
from django.utils import timezone

from plane.db.models import Cycle, Project

logger = logging.getLogger("plane.worker")

EXTERNAL_SOURCE = "majelan-monthly"
BUFFER_WORKING_DAYS = 5
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def french_holidays(year):
    """French public holidays, without Whit Monday: it is worked (solidarity day)."""
    easter_sunday = easter(year)
    return {
        date(year, 1, 1),
        easter_sunday + timedelta(days=1),
        date(year, 5, 1),
        date(year, 5, 8),
        easter_sunday + timedelta(days=39),
        date(year, 7, 14),
        date(year, 8, 15),
        date(year, 11, 1),
        date(year, 11, 11),
        date(year, 12, 25),
    }


def is_working_day(day):
    return day.weekday() < 5 and day not in french_holidays(day.year)


def month_plan(year, month):
    """(first day, last work-phase day, buffer start, last day): the buffer is the month's last 5 working days."""
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    buffer_start, found = last, 0
    day = last
    while found < BUFFER_WORKING_DAYS:
        if is_working_day(day):
            buffer_start, found = day, found + 1
        day -= timedelta(days=1)
    return first, buffer_start - timedelta(days=1), buffer_start, last


def month_description(year, month):
    first, work_end, buffer_start, last = month_plan(year, month)
    abbr = MONTHS[month - 1]
    return f"Work: {first.day}-{work_end.day} {abbr}. Buffer: {buffer_start.day}-{last.day} {abbr}."


def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def ensure_project_month(project, year, month):
    """Create the project's cycle for that month unless it exists or another cycle overlaps it. True if created."""
    external_id = f"{year:04d}-{month:02d}"
    # all_objects: a monthly cycle someone deleted stays deleted.
    if Cycle.all_objects.filter(project=project, external_source=EXTERNAL_SOURCE, external_id=external_id).exists():
        return False
    first, _, _, last = month_plan(year, month)
    # The project's timezone, as for a cycle made in the UI: the web shows the date part of the converted value.
    tz = pytz.timezone(project.timezone)
    start = tz.localize(datetime.combine(first, time.min))
    end = tz.localize(datetime.combine(last, time(23, 59)))
    # Same overlap rule as the cycle date check in plane/app/views/cycle/base.py.
    if Cycle.objects.filter(
        Q(start_date__lte=start, end_date__gte=start)
        | Q(start_date__lte=end, end_date__gte=end)
        | Q(start_date__gte=start, end_date__lte=end),
        project=project,
    ).exists():
        logger.info("monthly cycle %s skipped in %s: another cycle overlaps it", external_id, project.identifier)
        return False
    owner = project.project_lead or project.workspace.owner
    with impersonate(owner):
        Cycle.objects.create(
            name=f"{calendar.month_name[month]} {year}",
            description=month_description(year, month),
            start_date=start,
            end_date=end,
            timezone=project.timezone,
            owned_by=owner,
            project=project,
            workspace_id=project.workspace_id,
            external_source=EXTERNAL_SOURCE,
            external_id=external_id,
        )
    return True


def ensure_monthly_cycles(today=None):
    """Enable cycles on every live project and create its current and next month's cycles."""
    today = today or timezone.now().date()
    months = [(today.year, today.month), next_month(today.year, today.month)]
    projects = Project.objects.filter(archived_at__isnull=True).select_related("workspace__owner", "project_lead")
    # Overrides an admin who turns cycles off: every project plans by month.
    projects.filter(cycle_view=False).update(cycle_view=True)
    created = 0
    for project in projects:
        for year, month in months:
            created += ensure_project_month(project, year, month)
    return created


@shared_task
def create_monthly_cycles():
    ensure_monthly_cycles()
