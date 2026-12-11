# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Builders for the Slack events and API answers the processing task reads"""

TEAM = "T1"
CHANNEL = "C1"


def reaction(ts="100.000", user="U1", event_id="Ev1", channel=CHANNEL):
    item = {"type": "message", "channel": channel, "ts": ts}
    event = {"type": "reaction_added", "reaction": "ticket", "user": user, "item": item}
    return {"type": "event_callback", "team_id": TEAM, "event_id": event_id, "event": event}


def mention(text, ts="200.000", thread_ts="100.000", user="U1", event_id="Ev2", channel=CHANNEL):
    event = {"type": "app_mention", "user": user, "text": text, "ts": ts, "channel": channel}
    if thread_ts:
        event["thread_ts"] = thread_ts
    return {"type": "event_callback", "team_id": TEAM, "event_id": event_id, "event": event}


def message(ts, text, user="U2", **extra):
    return {"ts": ts, "text": text, "user": user, **extra}


def slack_user(email, name="Ada"):
    return {"user": {"id": "U", "real_name": name, "profile": {"email": email, "display_name": ""}}}
