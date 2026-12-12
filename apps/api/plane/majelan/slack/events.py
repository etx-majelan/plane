# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json
import logging
import threading
import time

from django.db import InterfaceError, OperationalError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from slack_sdk import WebClient

from plane.majelan.slack.config import env_bot_token, get_config
from plane.majelan.slack.models import SlackEvent
from plane.majelan.slack.sync import is_reply
from plane.majelan.slack.tasks import SILENT, process_slack_event
from plane.utils.exception_logger import log_exception

logger = logging.getLogger(__name__)

MAX_AGE = 300
OFFLINE_COPY = "Plane is offline at night (20:00–06:30) and on weekends; add the reaction again tomorrow morning."


def verify_signature(
    secret: bytes, timestamp: str | None, body: bytes, header: str | None, now: float | None = None
) -> bool:
    if not secret or not timestamp or not header:
        return False
    try:
        age = (time.time() if now is None else now) - int(timestamp)
    except ValueError:
        return False
    if abs(age) > MAX_AGE:
        return False
    expected = "v0=" + hmac.new(secret, b"v0:" + timestamp.encode() + b":" + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def is_trigger(event: dict) -> bool:
    if event.get("bot_id"):
        return False
    if event.get("type") == "reaction_added":
        item = event.get("item") or {}
        # Direct messages (channel ids starting with D) are out of scope.
        in_channel = not item.get("channel", "").startswith("D")
        return event.get("reaction") == "ticket" and item.get("type") == "message" and in_channel
    if event.get("type") == "message":
        # Every reply is stored: whether its thread syncs is checked by the task, past the signature and the DB
        return is_reply(event) and not event.get("channel", "").startswith("D")
    return event.get("type") in ("app_mention", "link_shared")


def post_ephemeral_offline(config, event: dict) -> None:
    """Tell the user Plane is down; never raises, the caller is inside Slack's 3 s window"""
    try:
        channel = event.get("channel") or (event.get("item") or {}).get("channel")
        kwargs = {"channel": channel, "user": event["user"], "text": OFFLINE_COPY}
        if event.get("thread_ts"):
            kwargs["thread_ts"] = event["thread_ts"]
        # The database is down, so the stored installation token is out of reach
        WebClient(token=env_bot_token(), timeout=2).chat_postEphemeral(**kwargs)
    except Exception:
        logger.warning("Slack offline ephemeral failed", exc_info=True)


class SlackEventsEndpoint(APIView):
    """Slack Events API: nothing touches the database before the signature is verified"""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        config = get_config()
        if config is None:
            return Response(status=404)
        body = request.body
        if not verify_signature(
            config.signing_secret,
            request.headers.get("X-Slack-Request-Timestamp"),
            body,
            request.headers.get("X-Slack-Signature"),
        ):
            return Response(status=401)
        # The signature covers the raw bytes, so parse them rather than request.data.
        try:
            envelope = json.loads(body)
        except ValueError:
            return Response(status=400)
        if not isinstance(envelope, dict):
            return Response(status=400)
        if envelope.get("type") == "url_verification":
            return Response({"challenge": envelope.get("challenge", "")})
        event = envelope.get("event") or {}
        if envelope.get("type") != "event_callback" or not envelope.get("event_id") or not is_trigger(event):
            return Response(status=200)
        try:
            row, created = SlackEvent.objects.get_or_create(
                event_id=envelope["event_id"], defaults={"type": event["type"], "payload": envelope}
            )
        except (OperationalError, InterfaceError):
            # A daemon thread keeps the 200 from waiting on Slack; thread replies are left to the hourly catch-up.
            if event["type"] not in SILENT:
                threading.Thread(target=post_ephemeral_offline, args=(config, event), daemon=True).start()
            return Response(status=200)
        # A retry re-enqueues a row that was stored but never processed (broker was down).
        if created or row.processed_at is None:
            try:
                if event["type"] == "message":
                    # Gives an outbound post time to save its SlackPostedMessage, so it is not imported back
                    process_slack_event.apply_async(args=[str(row.id)], countdown=5)
                else:
                    process_slack_event.delay(str(row.id))
            except Exception as e:
                # 5xx makes Slack retry; the beat sweeper covers it if the retries fail too.
                log_exception(e)
                return Response(status=503)
        return Response(status=200)
