# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The PQL subset the Plane MCP sends to list epics and epic children"""

import re
import uuid

from django.db.models import Q

_TERM = re.compile(r'\s*(?:type\s*=\s*"([^"]*)"|childOf\s*\(\s*"([^"\s]+)-(\d+)"\s*\))\s*')


class PQLError(ValueError):
    pass


def parse_pql(expr: str, workspace_slug: str) -> Q:
    """`term (AND term)*` with `type = "<uuid>"` or `childOf("KEY-N")`; anything else raises PQLError"""
    q = Q()
    pos = 0
    while True:
        match = _TERM.match(expr, pos)
        if not match:
            raise PQLError(f"Unsupported PQL at position {pos}")
        type_id, key, number = match.groups()
        if type_id is not None:
            try:
                uuid.UUID(type_id)
            except ValueError:
                raise PQLError(f"Invalid type id: {type_id}") from None
            q &= Q(type_id=type_id)
        else:
            q &= Q(
                parent__project__identifier=key,
                parent__sequence_id=int(number),
                parent__workspace__slug=workspace_slug,
            )
        pos = match.end()
        if pos == len(expr):
            return q
        if not expr.startswith("AND", pos):
            raise PQLError(f"Expected AND at position {pos}")
        pos += len("AND")


def pql_filter(params, workspace_slug: str):
    """The Q of a supported `pql` sent without `filters`, else None (the caller keeps its 400)"""
    if not params.get("pql") or params.get("filters"):
        return None
    try:
        return parse_pql(params["pql"], workspace_slug)
    except PQLError:
        return None
