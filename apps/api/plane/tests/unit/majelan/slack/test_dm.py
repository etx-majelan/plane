# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.cache import cache
from slack_sdk.errors import SlackApiError

from plane.majelan import slack

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MX_SLACK_BOT_TOKEN", "xoxb-test")
    with patch("plane.majelan.slack.WebClient") as web_client:
        yield web_client.return_value


def make_comment(text="hello"):
    page = SimpleNamespace(id="p1", name="Plan <b>")
    thread = SimpleNamespace(id="t1", page=page, project_id="pr1", workspace=SimpleNamespace(slug="ws"), quote="a <q>")
    author = SimpleNamespace(display_name="Al & Co", email="al@x.io")
    return SimpleNamespace(thread=thread, created_by=author, comment_stripped=text)


def test_token_unset_no_client(monkeypatch):
    monkeypatch.delenv("MX_SLACK_BOT_TOKEN", raising=False)
    with patch("plane.majelan.slack.WebClient") as web_client:
        assert slack.slack_client() is None
        slack.send_mention_dms(make_comment(), ["u1"])
    web_client.assert_not_called()


def test_escape():
    assert slack.escape("<!channel> & <https://evil|x>") == "&lt;!channel&gt; &amp; &lt;https://evil|x&gt;"


def test_unknown_email_is_not_cached(client):
    client.users_lookupByEmail.side_effect = SlackApiError("nope", {"error": "users_not_found"})
    assert slack.slack_user_id("Ghost@x.io") is None
    assert slack.slack_user_id("ghost@x.io") is None
    assert client.users_lookupByEmail.call_count == 2
    assert cache.get("majelan:slack:user:ghost@x.io") is None


def test_found_email_is_cached(client):
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    assert slack.slack_user_id("al@x.io") == "U42"
    assert slack.slack_user_id("al@x.io") == "U42"
    assert client.users_lookupByEmail.call_count == 1


def test_message_escapes_and_links_the_thread(client, settings):
    settings.WEB_URL = "https://plane.example/"
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    comment = make_comment("<!channel> <https://evil|x>")
    with patch("plane.majelan.slack.User") as user_model:
        user_model.objects.filter.return_value.values_list.return_value = ["bob@x.io"]
        slack.send_mention_dms(comment, ["u1"])
    kwargs = client.chat_postMessage.call_args.kwargs
    assert kwargs["channel"] == "U42"
    blocks = kwargs["blocks"]
    text = " ".join(b["text"]["text"] for b in blocks if b["type"] == "section")
    assert "<!channel>" not in text and "<https://evil|x>" not in text
    assert "&lt;!channel&gt;" in text and "Al &amp; Co" in text and "Plan &lt;b&gt;" in text
    assert blocks[-1]["elements"][0]["url"] == (
        "https://plane.example/ws/projects/pr1/pages/p1/?paneTab=comments&thread=t1"
    )


def test_long_comment_is_trimmed(client):
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    with patch("plane.majelan.slack.User") as user_model:
        user_model.objects.filter.return_value.values_list.return_value = ["bob@x.io"]
        slack.send_mention_dms(make_comment("x" * 600), ["u1"])
    body = client.chat_postMessage.call_args.kwargs["blocks"][2]["text"]["text"]
    assert body == "x" * 500 + "…"


def test_api_error_does_not_raise(client):
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    client.chat_postMessage.side_effect = SlackApiError("boom", {"error": "ratelimited"})
    with patch("plane.majelan.slack.User") as user_model:
        user_model.objects.filter.return_value.values_list.return_value = ["bob@x.io", "eve@x.io"]
        slack.send_mention_dms(make_comment(), ["u1", "u2"])
    assert client.chat_postMessage.call_count == 2


def test_empty_body_has_no_empty_section_and_is_still_sent(client):
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    with patch("plane.majelan.slack.User") as user_model:
        user_model.objects.filter.return_value.values_list.return_value = ["bob@x.io"]
        slack.send_mention_dms(make_comment(""), ["u1"])
    kwargs = client.chat_postMessage.call_args.kwargs
    sections = [b["text"]["text"] for b in kwargs["blocks"] if b["type"] == "section"]
    assert len(sections) == 2 and all(sections) and kwargs["text"]


def test_whitespace_only_body_has_no_section(client):
    client.users_lookupByEmail.return_value = {"user": {"id": "U42"}}
    with patch("plane.majelan.slack.User") as user_model:
        user_model.objects.filter.return_value.values_list.return_value = ["bob@x.io"]
        slack.send_mention_dms(make_comment("  \n "), ["u1"])
    sections = [b for b in client.chat_postMessage.call_args.kwargs["blocks"] if b["type"] == "section"]
    assert len(sections) == 2
