# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from plane.majelan.github import client
from plane.majelan.github.models import GithubDelivery
from plane.majelan.github.tasks import WATERMARK_KEY, purge_github_deliveries, replay_failed_deliveries

pytestmark = pytest.mark.django_db


def entry(id, guid, status_code, age=timedelta(minutes=30)):
    delivered_at = timezone.now() - age
    return {"id": id, "guid": guid, "status_code": status_code, "delivered_at": delivered_at.isoformat()}


def posted(gh):
    return [c.args[1] for c in gh.call_args_list if c.args[0] == "POST"]


def test_redelivers_503_without_row(paginate, gh):
    paginate.return_value = [entry(1, "g1", 503), entry(2, "g2", 0)]
    started = timezone.now()

    replay_failed_deliveries()

    assert posted(gh) == ["/app/hook/deliveries/1/attempts", "/app/hook/deliveries/2/attempts"]
    assert all(c.kwargs["app"] is True for c in gh.call_args_list)
    assert paginate.call_args.args == ("/app/hook/deliveries",)
    assert paginate.call_args.kwargs["app"] is True
    assert cache.get(WATERMARK_KEY) >= started


def test_skips_known_guid(paginate, gh):
    GithubDelivery.objects.create(guid="g1", event="push", payload={})
    paginate.return_value = [entry(1, "g1", 503)]

    replay_failed_deliveries()

    assert posted(gh) == []


@pytest.mark.parametrize("status_code", [400, 401])
def test_skips_client_errors(paginate, gh, status_code):
    paginate.return_value = [entry(1, "g1", status_code)]

    replay_failed_deliveries()

    assert posted(gh) == []


def test_stops_after_three_attempts(paginate, gh):
    paginate.return_value = [entry(3, "g1", 503), entry(2, "g1", 503), entry(1, "g1", 503)]

    replay_failed_deliveries()

    assert posted(gh) == []


def test_skips_guid_with_a_success(paginate, gh):
    paginate.return_value = [entry(2, "g1", 503), entry(1, "g1", 202)]

    replay_failed_deliveries()

    assert posted(gh) == []


def test_redelivers_latest_attempt(paginate, gh):
    paginate.return_value = [entry(2, "g1", 503), entry(1, "g1", 0)]

    replay_failed_deliveries()

    assert posted(gh) == ["/app/hook/deliveries/2/attempts"]


def test_stops_at_watermark(paginate, gh):
    cache.set(WATERMARK_KEY, timezone.now() - timedelta(hours=2), timeout=None)
    entries = [
        entry(3, "g3", 503),
        entry(2, "g2", 503, age=timedelta(hours=4)),
        entry(1, "g1", 503, age=timedelta(hours=5)),
    ]
    read = []

    def deliveries(*args, **kwargs):
        for e in entries:
            read.append(e["id"])
            yield e

    paginate.side_effect = deliveries

    replay_failed_deliveries()

    assert read == [3, 2]
    assert posted(gh) == ["/app/hook/deliveries/3/attempts"]


def test_stops_at_three_days_without_watermark(paginate, gh):
    paginate.return_value = [
        entry(2, "g2", 503, age=timedelta(days=2)),
        entry(1, "g1", 503, age=timedelta(days=3, minutes=1)),
    ]

    replay_failed_deliveries()

    assert posted(gh) == ["/app/hook/deliveries/2/attempts"]


def test_caps_redeliveries(paginate, gh):
    paginate.return_value = [entry(i, f"g{i}", 503) for i in range(501)]

    replay_failed_deliveries()

    assert len(posted(gh)) == 500
    assert cache.get(WATERMARK_KEY) is None


def test_continues_after_a_failed_redelivery(paginate, gh):
    paginate.return_value = [entry(2, "g2", 503), entry(1, "g1", 503)]
    gh.side_effect = [client.GithubError(422, "{}"), None]

    replay_failed_deliveries()

    assert posted(gh) == ["/app/hook/deliveries/2/attempts", "/app/hook/deliveries/1/attempts"]
    assert cache.get(WATERMARK_KEY) is not None


def test_off_does_nothing(paginate, gh, monkeypatch):
    monkeypatch.delenv("MX_GITHUB_APP_ID")

    replay_failed_deliveries()

    paginate.assert_not_called()
    assert cache.get(WATERMARK_KEY) is None


def test_purge_keeps_recent():
    old = GithubDelivery.objects.create(guid="old", event="push", payload={})
    recent = GithubDelivery.objects.create(guid="recent", event="push", payload={})
    GithubDelivery.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=31))

    purge_github_deliveries()

    assert list(GithubDelivery.all_objects.values_list("guid", flat=True)) == [recent.guid]


def test_stops_after_two_redeliveries_across_runs(paginate, gh):
    # Each run only lists the newest attempt: the older ones fall out of the watermark window.
    paginate.return_value = [entry(1, "g1", 500, age=timedelta(minutes=20))]

    for _ in range(3):
        replay_failed_deliveries()

    assert posted(gh) == ["/app/hook/deliveries/1/attempts"] * 2


def stored(guid, age=timedelta(minutes=20), **fields):
    delivery = GithubDelivery.objects.create(guid=guid, event="push", payload={})
    GithubDelivery.objects.filter(pk=delivery.pk).update(created_at=timezone.now() - age, **fields)
    return str(delivery.id)


def test_requeues_stored_deliveries_never_processed(paginate, gh, mocker):
    delay = mocker.patch("plane.majelan.github.tasks.process_github_delivery.delay")
    paginate.return_value = []
    stuck, errored = stored("stuck"), stored("errored", error="GithubError(502)")
    stored("fresh", age=timedelta(minutes=5))
    stored("done", processed_at=timezone.now())
    stored("expired", age=timedelta(days=3, minutes=1))

    replay_failed_deliveries()

    assert sorted(c.args[0] for c in delay.call_args_list) == sorted([stuck, errored])


def test_requeues_a_stored_delivery_twice_at_most(paginate, gh, mocker):
    delay = mocker.patch("plane.majelan.github.tasks.process_github_delivery.delay")
    paginate.return_value = []
    stored("stuck")

    for _ in range(3):
        replay_failed_deliveries()

    assert delay.call_count == 2
