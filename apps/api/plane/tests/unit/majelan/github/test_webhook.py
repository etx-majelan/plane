# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json

import pytest
from django.db import OperationalError
from django.utils import timezone

from plane.majelan.github.models import GithubDelivery
from plane.majelan.github.tasks import process_github_delivery
from plane.majelan.github.webhook import verify_signature

URL = "/api/majelan/github/webhook/"
PAYLOAD = {"action": "opened", "number": 1}


def sign(body, secret=b"s3cret"):
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def post(client, event="pull_request", guid="guid-1", payload=PAYLOAD, signature=None):
    body = json.dumps(payload).encode()
    headers = {"HTTP_X_GITHUB_EVENT": event, "HTTP_X_GITHUB_DELIVERY": guid}
    if signature is not False:
        headers["HTTP_X_HUB_SIGNATURE_256"] = signature or sign(body)
    return client.post(URL, data=body, content_type="application/json", **headers)


@pytest.fixture
def delay(mocker):
    return mocker.patch("plane.majelan.github.webhook.process_github_delivery.delay")


@pytest.fixture
def handler(mocker):
    handler = mocker.Mock()
    mocker.patch.dict("plane.majelan.github.handlers.HANDLERS", {"pull_request": handler})
    return handler


def test_verify_signature():
    assert verify_signature(b"s3cret", b"{}", sign(b"{}"))
    assert not verify_signature(b"s3cret", b"{}", sign(b"{}", b"other"))
    assert not verify_signature(b"s3cret", b"{}", None)
    # An empty secret would let anyone sign.
    assert not verify_signature(b"", b"{}", sign(b"{}", b""))


@pytest.mark.django_db
def test_off_is_404(client, monkeypatch, delay):
    monkeypatch.delenv("MX_GITHUB_APP_ID")
    assert post(client).status_code == 404
    assert not GithubDelivery.objects.exists()


@pytest.mark.django_db
def test_missing_or_bad_signature_is_401(client, delay, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert post(client, signature="sha256=" + "0" * 64).status_code == 401
        assert post(client, signature=False).status_code == 401
    assert not GithubDelivery.objects.exists()
    delay.assert_not_called()


@pytest.mark.django_db
def test_unsubscribed_event_is_202_and_stored_nowhere(client, delay):
    assert post(client, event="ping").status_code == 202
    assert not GithubDelivery.objects.exists()
    delay.assert_not_called()


@pytest.mark.django_db
def test_valid_delivery_stored_and_enqueued(client, delay, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client).status_code == 202
    delivery = GithubDelivery.objects.get()
    assert (delivery.guid, delivery.event, delivery.action, delivery.payload) == (
        "guid-1",
        "pull_request",
        "opened",
        PAYLOAD,
    )
    delay.assert_called_once_with(str(delivery.id))


@pytest.mark.django_db
def test_redelivery_same_guid_not_enqueued_twice(client, delay, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert post(client).status_code == 202
        assert post(client).status_code == 202
    assert GithubDelivery.objects.count() == 1
    delay.assert_called_once()


@pytest.mark.django_db
def test_database_down_is_503(client, delay, mocker):
    mocker.patch.object(GithubDelivery.objects, "get_or_create", side_effect=OperationalError("down"))
    assert post(client).status_code == 503
    delay.assert_not_called()


@pytest.mark.django_db
def test_not_throttled(client, delay):
    statuses = {post(client, guid=f"guid-{n}").status_code for n in range(40)}
    assert statuses == {202}


@pytest.fixture
def delivery(db):
    return GithubDelivery.objects.create(guid="guid-1", event="pull_request", action="opened", payload=PAYLOAD)


def test_process_marks_processed(delivery, handler):
    process_github_delivery(str(delivery.id))
    delivery.refresh_from_db()
    assert delivery.processed_at is not None
    assert handler.call_args.args[1] == PAYLOAD
    assert handler.call_args.args[0].org == "example-org"


def test_process_stores_error(delivery, handler):
    handler.side_effect = ValueError("x")
    process_github_delivery(str(delivery.id))
    delivery.refresh_from_db()
    assert "x" in delivery.error
    assert delivery.processed_at is None


def test_process_skips_processed_row(delivery, handler):
    GithubDelivery.objects.filter(id=delivery.id).update(processed_at=timezone.now())
    process_github_delivery(str(delivery.id))
    handler.assert_not_called()


def test_process_off_does_nothing(delivery, handler, monkeypatch):
    monkeypatch.delenv("MX_GITHUB_APP_ID")
    process_github_delivery(str(delivery.id))
    handler.assert_not_called()
    delivery.refresh_from_db()
    assert delivery.processed_at is None
