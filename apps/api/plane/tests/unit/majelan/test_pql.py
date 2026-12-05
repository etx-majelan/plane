# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db.models import Q

from plane.majelan.pql import PQLError, parse_pql

TYPE_ID = "6f1c2a7e-3b9d-4c1e-9a55-0d2b7f8e1a42"
CHILD_OF_APP_12 = Q(parent__project__identifier="APP", parent__sequence_id=12, parent__workspace__slug="ws")


@pytest.mark.unit
class TestParsePQL:
    def test_type(self):
        assert parse_pql(f'type = "{TYPE_ID}"', "ws") == Q(type_id=TYPE_ID)

    def test_child_of(self):
        assert parse_pql('childOf("APP-12")', "ws") == CHILD_OF_APP_12

    def test_and_with_extra_whitespace(self):
        expr = f'  type="{TYPE_ID}"   AND\tchildOf (  "APP-12" )  '

        assert parse_pql(expr, "ws") == Q(type_id=TYPE_ID) & CHILD_OF_APP_12

    @pytest.mark.parametrize(
        "expr",
        [
            'childof("APP-12")',
            'type = "not-a-uuid"',
            'state = "x"',
            "",
            f'type = "{TYPE_ID}" AND',
            f'type = "{TYPE_ID}" OR childOf("APP-12")',
            'childOf("APP")',
        ],
    )
    def test_anything_else_is_an_error(self, expr):
        with pytest.raises(PQLError):
            parse_pql(expr, "ws")
