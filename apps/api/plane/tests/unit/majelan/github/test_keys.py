# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue
from plane.majelan.github.keys import find_keys, resolve_keys

SLUG = "test-workspace"


def make_issue(project, **kwargs):
    return Issue.objects.create(name="W", workspace=project.workspace, project=project, **kwargs)


def test_find_keys():
    assert find_keys("feat/mjp-12-x", "Fix MJP-3, MJP-12 and UTF-8", None) == ["MJP-12", "MJP-3", "UTF-8"]


def test_thirteen_letter_identifier_ignored():
    assert find_keys("ABCDEFGHIJKLM-1") == []


@pytest.mark.django_db
def test_resolve_existing_key(project, other_project, django_assert_max_num_queries):
    first = make_issue(project)
    second = make_issue(project)
    other = make_issue(other_project)
    with django_assert_max_num_queries(2):
        resolved = resolve_keys(SLUG, ["MJP-1", "MJP-2", "OTH-1"])
    assert resolved == {"MJP-1": first, "MJP-2": second, "OTH-1": other}


@pytest.mark.django_db
def test_resolve_ignores_unknown_and_lookalikes(project):
    make_issue(project)
    assert resolve_keys(SLUG, ["UTF-8", "SHA-256", "MJP-999"]) == {}


@pytest.mark.django_db
def test_resolve_ignores_other_workspace(project, foreign_project):
    make_issue(foreign_project)
    assert resolve_keys(SLUG, ["FRN-1"]) == {}


@pytest.mark.django_db
def test_resolve_ignores_deleted_issue(project):
    make_issue(project).delete()
    assert resolve_keys(SLUG, ["MJP-1"]) == {}


@pytest.mark.django_db
def test_resolve_jira_fallback(project):
    issue = make_issue(project, external_source="jira", external_id="OLD-7")
    assert resolve_keys(SLUG, ["OLD-7"]) == {"OLD-7": issue}


@pytest.mark.django_db
def test_fallback_not_used_for_project_identifiers(project):
    make_issue(project, external_source="jira", external_id="MJP-5")
    assert resolve_keys(SLUG, ["MJP-5"]) == {}


@pytest.mark.django_db
def test_fallback_ambiguous_skipped(project, other_project):
    make_issue(project, external_source="jira", external_id="OLD-7")
    make_issue(other_project, external_source="jira", external_id="OLD-7")
    assert resolve_keys(SLUG, ["OLD-7"]) == {}


@pytest.mark.django_db
def test_issue_matched_by_both_keys(project):
    issue = make_issue(project, external_source="jira", external_id="OLD-7")
    assert resolve_keys(SLUG, ["MJP-1", "OLD-7"]) == {"MJP-1": issue, "OLD-7": issue}
