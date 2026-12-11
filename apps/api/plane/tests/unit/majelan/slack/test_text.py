# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.majelan.slack.text import footer, parse_mention, plain, title_from, to_html, user_ids


def test_parse_mention():
    ids = {"INFRA"}
    assert parse_mention("<@UB> INFRA Fix login", ids) == ("INFRA", "Fix login")
    assert parse_mention("<@UB> infra", ids) == ("INFRA", "")
    assert parse_mention("<@UB> INFRA\nFix login", ids) == ("INFRA", "Fix login")
    assert parse_mention("<@UB> fix login", ids) == (None, "fix login")


def test_plain():
    assert plain("<@U1> see <https://x.io|doc> &amp; *bold*", {"U1": "Ann"}) == "@Ann see doc & bold"
    assert plain("<#C1|dev> <!here> <@U9> <https://x.io>", {}) == "#dev @here @U9 https://x.io"


def test_plain_usergroup_and_word_internal_markers():
    assert plain("<!subteam^S123|@devs> ping", {}) == "@devs ping"
    assert plain("fix user_id bug :white_check_mark: a*b", {}) == "fix user_id bug :white_check_mark: a*b"
    assert plain("_it_ ~st~ *b*", {}) == "it st b"


def test_title_from():
    assert title_from("\n\n" + "a" * 300, {}) == "a" * 255


def test_to_html():
    out = to_html([("Ann", "<script>\nx")], {})
    assert "&lt;script&gt;<br>x" in out and "<strong>Ann</strong>" in out
    assert '<a href="https://x.io">doc</a>' in to_html([(None, "<https://x.io|doc>")], {})
    assert "<a" not in to_html([(None, "<javascript:alert(1)|x>")], {})


def test_footer():
    out = footer("gen<eral>", "A&B", "https://x.io/p?a=1&b=2")
    assert out == (
        "<p>From Slack: #gen&lt;eral&gt;, posted by A&amp;B. "
        '<a href="https://x.io/p?a=1&amp;b=2">https://x.io/p?a=1&amp;b=2</a></p>'
    )
    assert footer(None, None, "https://x.io").startswith("<p>From Slack. <a")


def test_user_ids():
    assert user_ids("<@U1> and <@U2|bob> <#C1>") == {"U1", "U2"}
