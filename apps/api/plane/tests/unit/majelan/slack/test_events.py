# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json
import threading
import time

import pytest
from django.db import OperationalError
from django.utils import timezone

from plane.majelan.slack.events import OFFLINE_COPY, verify_signature
from plane.majelan.slack.models import SlackEvent

URL = "/api/majelan/slack/events/"
REACTION = {"type": "reaction_added", "reaction": "ticket", "user": "U1", "item": {"type": "message", "channel": "C1"}}


def sign(body, ts, secret=b"s3cret"):
    return "v0=" + hmac.new(secret, b"v0:" + str(ts).encode() + b":" + body, hashlib.sha256).hexdigest()


def post(client, envelope, ts=None, signature=None, **extra):
    body = json.dumps(envelope).encode()
    ts = int(time.time()) if ts is None else ts
    headers = {"HTTP_X_SLACK_REQUEST_TIMESTAMP": str(ts), "HTTP_X_SLACK_SIGNATURE": signature or sign(body, ts)}
    return client.post(URL, data=body, content_type="application/json", **headers, **extra)


def callback(event, event_id="Ev1"):
    return {"type": "event_callback", "team_id": "T1", "event_id": event_id, "event": event}


@pytest.fixture
def delay(mocker):
    return mocker.patch("plane.majelan.slack.events.process_slack_event.delay")


@pytest.fixture
def web_client(mocker):
    return mocker.patch("plane.majelan.slack.events.WebClient").return_value


def test_verify_signature():
    body = b"{}"
    assert verify_signature(b"s3cret", "100", body, sign(body, 100), now=100)
    assert not verify_signature(b"s3cret", "100", body, sign(body, 100, b"x"), now=100)
    assert not verify_signature(b"s3cret", "100", body, sign(body, 100), now=401)
    assert not verify_signature(b"s3cret", "abc", body, sign(body, 100), now=100)
    assert not verify_signature(b"", "100", body, sign(body, 100, b""), now=100)
    assert not verify_signature(b"s3cret", None, body, None)


@pytest.mark.django_db
def test_404_when_off(client, monkeypatch, delay):
    monkeypatch.delenv("MX_SLACK_SIGNING_SECRET")
    assert post(client, callback(REACTION)).status_code == 404
    assert not SlackEvent.objects.exists()


@pytest.mark.django_db
def test_bad_signature_401_without_query(client, delay, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert post(client, callback(REACTION), signature="v0=" + "0" * 64).status_code == 401
    delay.assert_not_called()


@pytest.mark.django_db
def test_bad_signature_401_without_query_when_no_env_token(client, monkeypatch, delay, django_assert_num_queries):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN")
    headers = {"HTTP_X_SLACK_REQUEST_TIMESTAMP": str(int(time.time())), "HTTP_X_SLACK_SIGNATURE": "v0=" + "0" * 64}
    with django_assert_num_queries(0):
        assert post(client, callback(REACTION), signature="v0=" + "0" * 64).status_code == 401
        command = client.post(
            "/api/majelan/slack/command/", data=b"a=1", content_type="application/x-www-form-urlencoded", **headers
        )
        assert command.status_code == 401
    delay.assert_not_called()


@pytest.mark.django_db
def test_thread_reply_is_processed_after_a_delay(client, mocker, delay, django_capture_on_commit_callbacks):
    # Leaves time for the outbound post to save its SlackPostedMessage before the reply is imported
    apply_async = mocker.patch("plane.majelan.slack.events.process_slack_event.apply_async")
    reply = {"type": "message", "user": "U1", "channel": "C1", "ts": "2.0", "thread_ts": "1.0", "text": "hi"}
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client, callback(reply)).status_code == 200
    apply_async.assert_called_once_with(args=[str(SlackEvent.objects.get().id)], countdown=5)
    delay.assert_not_called()


@pytest.mark.django_db
def test_stale_timestamp_401(client, delay):
    assert post(client, callback(REACTION), ts=int(time.time()) - 301).status_code == 401
    assert not SlackEvent.objects.exists()


@pytest.mark.django_db
def test_url_verification_echoes_challenge(client):
    response = post(client, {"type": "url_verification", "challenge": "c"})
    assert response.status_code == 200
    assert response.json() == {"challenge": "c"}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "event",
    [
        {**REACTION, "reaction": "eyes"},
        {**REACTION, "item": {"type": "file", "channel": "C1"}},
        {"type": "app_mention", "user": "U1", "bot_id": "B1", "channel": "C1"},
        {"type": "message", "user": "U1", "channel": "C1"},
    ],
)
def test_ignored_events_200_nothing_stored(client, delay, event):
    assert post(client, callback(event)).status_code == 200
    assert SlackEvent.objects.count() == 0
    delay.assert_not_called()


@pytest.mark.django_db
def test_trigger_stored_and_enqueued(client, delay, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client, callback(REACTION)).status_code == 200
    row = SlackEvent.objects.get()
    assert row.type == "reaction_added"
    assert row.payload["team_id"] == "T1"
    delay.assert_called_once_with(str(row.id))


@pytest.mark.django_db
def test_mention_stored(client, delay, django_capture_on_commit_callbacks):
    mention = {"type": "app_mention", "user": "U1", "channel": "C1", "text": "hi"}
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client, callback(mention)).status_code == 200
    assert SlackEvent.objects.get().type == "app_mention"


@pytest.mark.django_db
def test_db_down_posts_offline_and_200(client, mocker, web_client):
    mocker.patch("plane.majelan.slack.events.SlackEvent.objects.get_or_create", side_effect=OperationalError)
    sent = threading.Event()
    web_client.chat_postEphemeral.side_effect = lambda **kw: sent.set()
    assert post(client, callback({**REACTION, "item": {"type": "message", "channel": "C1"}})).status_code == 200
    assert sent.wait(5)
    web_client.chat_postEphemeral.assert_called_once_with(channel="C1", user="U1", text=OFFLINE_COPY)


@pytest.mark.django_db
def test_db_down_thread_reply_gets_no_offline_message(client, mocker, web_client):
    mocker.patch("plane.majelan.slack.events.SlackEvent.objects.get_or_create", side_effect=OperationalError)
    reply = {"type": "message", "user": "U1", "channel": "C1", "ts": "2.0", "thread_ts": "1.0", "text": "hi"}
    assert post(client, callback(reply)).status_code == 200
    # The hourly catch-up imports it; an ephemeral on every reply at night would be noise
    web_client.chat_postEphemeral.assert_not_called()


@pytest.mark.django_db
def test_db_down_does_not_wait_on_slack(client, mocker):
    web_client_cls = mocker.patch("plane.majelan.slack.events.WebClient")
    web_client = web_client_cls.return_value
    mocker.patch("plane.majelan.slack.events.SlackEvent.objects.get_or_create", side_effect=OperationalError)
    release = threading.Event()
    web_client.chat_postEphemeral.side_effect = lambda **kw: release.wait(5)
    started = time.monotonic()
    try:
        assert post(client, callback(REACTION)).status_code == 200
        elapsed = time.monotonic() - started
        assert elapsed < 1
        assert any(t.daemon and t.is_alive() for t in threading.enumerate())
    finally:
        release.set()
    web_client_cls.assert_called_once_with(token="xoxb-test", timeout=2)


@pytest.mark.django_db
def test_retry_of_unprocessed_event_reenqueues(client, delay, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        post(client, callback(REACTION))
        post(client, callback(REACTION), HTTP_X_SLACK_RETRY_NUM="1")
    assert delay.call_count == 2


@pytest.mark.django_db
def test_dm_reaction_is_ignored(client, delay):
    dm = {**REACTION, "item": {"type": "message", "channel": "D1"}}
    assert post(client, callback(dm)).status_code == 200
    assert SlackEvent.objects.count() == 0
    delay.assert_not_called()


@pytest.mark.django_db
def test_retry_of_processed_event_does_not_enqueue(client, delay, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        post(client, callback(REACTION))
    SlackEvent.objects.update(processed_at=timezone.now())
    delay.reset_mock()
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client, callback(REACTION), HTTP_X_SLACK_RETRY_NUM="1").status_code == 200
    delay.assert_not_called()


@pytest.mark.django_db
def test_broker_error_answers_503_so_slack_retries(client, delay):
    delay.side_effect = RuntimeError("broker down")
    assert post(client, callback(REACTION)).status_code == 503
    assert SlackEvent.objects.count() == 1


@pytest.mark.django_db
def test_non_object_body_400(client, delay):
    assert post(client, [1, 2]).status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["command", "action", "options"])
def test_interactive_routes_mounted_and_signed(client, path):
    url = f"/api/majelan/slack/{path}/"
    headers = {"HTTP_X_SLACK_REQUEST_TIMESTAMP": str(int(time.time())), "HTTP_X_SLACK_SIGNATURE": "v0=" + "0" * 64}
    assert client.post(url, data=b"a=1", content_type="application/x-www-form-urlencoded", **headers).status_code == 401
