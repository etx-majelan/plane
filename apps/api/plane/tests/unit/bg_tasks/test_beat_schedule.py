# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from celery import schedules

from plane.celery import app


@pytest.mark.unit
def test_daily_beat_entries_run_while_the_database_is_up():
    # The shared-services RDS is down from 18:00 UTC (20:00 Paris in summer) until 09:30 UTC at the latest
    # (06:30 Paris in winter plus 4 h of AZ retries).
    entries = app.conf.beat_schedule.items()
    daily = {name: entry["schedule"] for name, entry in entries if name.startswith("check-every-day")}

    assert len(daily) == 12
    for name, schedule in daily.items():
        assert schedule.hour <= set(range(11, 17)), name


@pytest.mark.unit
def test_replay_is_an_interval_entry():
    # Beat only loads the crontab entries due near the current hour; an interval entry runs at any hour.
    entry = app.conf.beat_schedule["majelan-github-replay-failed-deliveries"]

    assert entry["task"] == "plane.majelan.github.tasks.replay_failed_deliveries"
    assert type(entry["schedule"]) is schedules.schedule
    assert entry["schedule"].run_every == timedelta(minutes=15)


@pytest.mark.unit
def test_slack_sweeper_is_an_interval_entry():
    entry = app.conf.beat_schedule["majelan-slack-requeue-unprocessed-events"]

    assert entry["task"] == "plane.majelan.slack.tasks.requeue_unprocessed_events"
    assert type(entry["schedule"]) is schedules.schedule
    assert entry["schedule"].run_every == timedelta(minutes=15)
