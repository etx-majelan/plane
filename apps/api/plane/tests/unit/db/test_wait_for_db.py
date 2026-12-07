# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest
from django.core.management import call_command
from django.db.utils import OperationalError

COMMAND = "plane.db.management.commands.wait_for_db"


@pytest.mark.unit
def test_wait_for_db_retries_until_the_database_answers():
    conn = mock.Mock()
    conn.ensure_connection.side_effect = [OperationalError("stopped"), None]

    with mock.patch(f"{COMMAND}.connections", {"default": conn}), mock.patch(f"{COMMAND}.time.sleep") as sleep:
        call_command("wait_for_db")

    assert conn.ensure_connection.call_count == 2
    sleep.assert_called_once_with(1)
