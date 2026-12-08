# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import re
from collections.abc import Iterable

from django.db.models import Q

from plane.db.models import Issue, Project

# Plane project identifiers are at most 12 characters.
KEY_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]{0,11})-(\d+)\b")


def find_keys(*texts: str | None) -> list[str]:
    """Upper-cased IDENT-N candidates, in first-seen order, without duplicates"""
    keys = {}
    for text in texts:
        for identifier, number in KEY_RE.findall(text or ""):
            keys[f"{identifier.upper()}-{number}"] = None
    return list(keys)


def resolve_keys(workspace_slug: str, keys: Iterable[str]) -> dict[str, Issue]:
    """Keys that designate a live work item of the workspace; keys of the previous tracker resolve by external_id"""
    parsed = {}
    for key in keys:
        identifier, _, number = key.upper().rpartition("-")
        parsed[key] = (identifier, int(number))
    if not parsed:
        return {}
    projects = dict(
        Project.objects.filter(
            workspace__slug=workspace_slug, identifier__in={identifier for identifier, _ in parsed.values()}
        ).values_list("identifier", "id")
    )
    by_sequence = {(projects[i], n): key for key, (i, n) in parsed.items() if i in projects}
    by_external_id = {key.upper(): key for key, (i, _) in parsed.items() if i not in projects}
    condition = Q(pk__in=[])
    for project_id, number in by_sequence:
        condition |= Q(project_id=project_id, sequence_id=number)
    if by_external_id:
        condition |= Q(external_source="jira", external_id__in=list(by_external_id))
    resolved, ambiguous = {}, set()
    for issue in Issue.objects.filter(condition, workspace__slug=workspace_slug):
        key = by_sequence.get((issue.project_id, issue.sequence_id))
        if key is not None:
            resolved[key] = issue
        key = by_external_id.get(issue.external_id) if issue.external_source == "jira" else None
        if key is not None:
            if key in resolved:
                ambiguous.add(key)
            resolved[key] = issue
    return {key: issue for key, issue in resolved.items() if key not in ambiguous}
