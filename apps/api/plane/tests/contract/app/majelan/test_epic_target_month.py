# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

from datetime import date

import pytest
from rest_framework import status

from plane.db.models import Cycle
from plane.majelan.cycles import EXTERNAL_SOURCE

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

URL = "/api/workspaces/{slug}/projects/{pid}/epics/{epic}/target-month/"


def url(issue):
    return URL.format(slug=issue.workspace.slug, pid=issue.project_id, epic=issue.id)


def test_month_gives_quarter_and_monthly_cycle(session_client, epic, create_user):
    cycle = Cycle.objects.create(
        project=epic.project,
        workspace=epic.workspace,
        name="March 2027",
        owned_by=create_user,
        external_source=EXTERNAL_SOURCE,
        external_id="2027-03",
    )

    response = session_client.post(url(epic), {"month": "2027-03"}, format="json")

    assert response.status_code == status.HTTP_200_OK, response.content
    assert response.json() == {
        "month": "2027-03",
        "quarter": "Q1 2027",
        "cycle": {"id": str(cycle.id), "name": "March 2027"},
    }
    assert session_client.get(url(epic)).json() == response.json()


def test_cycle_not_created_yet(session_client, epic):
    response = session_client.post(url(epic), {"month": "2027-11"}, format="json")

    assert response.json() == {"month": "2027-11", "quarter": "Q4 2027", "cycle": None}


def test_without_a_month_the_quarter_follows_the_dates(session_client, epic):
    session_client.post(url(epic), {"month": "2027-03"}, format="json")
    epic.start_date = date(2027, 5, 10)
    epic.save()

    response = session_client.post(url(epic), {"month": None}, format="json")

    assert response.json() == {"month": None, "quarter": "Q2 2027", "cycle": None}


@pytest.mark.parametrize("month", ["2027-13", "2027-3", "March 2027", 202703])
def test_bad_month_is_400(session_client, epic, month):
    assert session_client.post(url(epic), {"month": month}, format="json").status_code == status.HTTP_400_BAD_REQUEST


def test_only_epics_have_a_month(session_client, plain):
    assert session_client.post(url(plain), {"month": "2027-03"}, format="json").status_code == 404


def test_epic_list_carries_month_and_quarter(session_client, epic):
    session_client.post(url(epic), {"month": "2027-03"}, format="json")

    response = session_client.get(f"/api/workspaces/{epic.workspace.slug}/projects/{epic.project_id}/epics-progress/")

    result = response.json()["results"][0]
    assert (result["target_month"], result["quarter"]) == ("2027-03", "Q1 2027")
