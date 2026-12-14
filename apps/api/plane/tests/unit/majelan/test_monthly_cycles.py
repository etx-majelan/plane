# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import date, datetime, timedelta

import pytest
import pytz
from django.utils import timezone

from plane.db.models import Cycle, Project
from plane.majelan.cycles import ensure_monthly_cycles, is_working_day, month_description, month_plan
from plane.tests.factories import ProjectFactory

# (month, last work-phase day, work-phase working days, buffer start), from INFRA-126.
PLAN_2027 = [
    (1, 24, 15, 25),
    (2, 21, 15, 22),
    (3, 23, 17, 24),
    (4, 25, 17, 26),
    (5, 24, 15, 25),
    (6, 23, 17, 24),
    (7, 25, 16, 26),
    (8, 24, 17, 25),
    (9, 23, 17, 24),
    (10, 24, 16, 25),
    (11, 23, 15, 24),
    (12, 26, 18, 27),
]


def working_days(start, end):
    return sum(is_working_day(start + timedelta(days=n)) for n in range((end - start).days + 1))


@pytest.mark.unit
@pytest.mark.parametrize("month,work_end,work_days,buffer_start", PLAN_2027)
def test_2027_plan_matches_the_ticket(month, work_end, work_days, buffer_start):
    first, end, buffer, last = month_plan(2027, month)

    assert (end.day, buffer.day) == (work_end, buffer_start)
    assert working_days(first, end) == work_days
    assert working_days(buffer, last) == 5


@pytest.mark.unit
def test_months_tile_the_year_and_work_phase_stays_within_14_to_18_days():
    for year in range(2027, 2031):
        expected_first = date(year, 1, 1)
        for month in range(1, 13):
            first, end, buffer, last = month_plan(year, month)
            assert first == expected_first
            assert 14 <= working_days(first, end) <= 18
            assert working_days(buffer, last) == 5
            expected_first = last + timedelta(days=1)
        assert expected_first == date(year + 1, 1, 1)


@pytest.mark.unit
def test_whit_monday_is_worked_and_ascension_is_not():
    assert is_working_day(date(2027, 5, 17))  # Whit Monday
    assert not is_working_day(date(2027, 5, 6))  # Ascension


@pytest.mark.unit
def test_description_example_from_the_ticket():
    assert month_description(2027, 2) == "Work: 1-21 Feb. Buffer: 22-28 Feb."


@pytest.mark.unit
@pytest.mark.django_db
class TestEnsureMonthlyCycles:
    def test_creates_current_and_next_month_once_and_enables_cycles(self):
        project = ProjectFactory(identifier="CYC", cycle_view=False, timezone="Europe/Paris")

        assert ensure_monthly_cycles(today=date(2027, 1, 20)) == 2
        assert ensure_monthly_cycles(today=date(2027, 1, 21)) == 0

        project.refresh_from_db()
        assert project.cycle_view
        cycles = {c.name: c for c in Cycle.objects.filter(project=project)}
        assert set(cycles) == {"January 2027", "February 2027"}
        february = cycles["February 2027"]
        paris = pytz.timezone("Europe/Paris")
        assert february.start_date.astimezone(paris).date() == date(2027, 2, 1)
        assert february.end_date.astimezone(paris).date() == date(2027, 2, 28)
        assert february.description == "Work: 1-21 Feb. Buffer: 22-28 Feb."
        assert february.owned_by_id == project.workspace.owner_id
        assert february.created_by_id == project.workspace.owner_id

    def test_skips_a_month_overlapped_by_another_cycle_and_archived_projects(self):
        project = ProjectFactory(identifier="OVL")
        archived = ProjectFactory(identifier="ARC", archived_at=timezone.now())
        Cycle.objects.create(
            name="Hand-made",
            project=project,
            owned_by=project.workspace.owner,
            start_date=datetime(2027, 1, 25, tzinfo=pytz.utc),
            end_date=datetime(2027, 2, 2, tzinfo=pytz.utc),
        )

        assert ensure_monthly_cycles(today=date(2027, 2, 10)) == 1

        assert Cycle.objects.filter(project=project, external_id="2027-03").exists()
        assert not Cycle.objects.filter(project=project, external_id="2027-02").exists()
        assert not Cycle.objects.filter(project=archived).exists()
        assert not Project.objects.get(id=archived.id).cycle_view

    def test_a_deleted_monthly_cycle_is_not_recreated(self):
        project = ProjectFactory(identifier="DEL")
        ensure_monthly_cycles(today=date(2027, 3, 1))
        Cycle.objects.filter(project=project, external_id="2027-03").delete()

        assert ensure_monthly_cycles(today=date(2027, 3, 2)) == 0
