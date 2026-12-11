# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import html
import re

# <...> tokens: user <@U1>, channel <#C1|name>, special <!here>, link <url|label>
_TOKEN = re.compile(r"<((?:[@#!]|https?:|mailto:)[^<>]*)>", re.I)
_MENTION = re.compile(r"<@([A-Z0-9]+)(?:\|[^<>]*)?>")
# markers at a word edge only, so user_id and :white_check_mark: stay intact
_EMPHASIS = re.compile(r"(?<!\w)[*_~]+(?=\w)|(?<=\w)[*_~]+(?!\w)")


def _split(token: str) -> tuple[str, str | None]:
    target, _, label = token.partition("|")
    return target, label or None


def _unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _render(token: str, names: dict[str, str]):
    """Return (kind, target, label); _TOKEN only lets http(s)/mailto through as links."""
    target, label = _split(token)
    if target.startswith("@"):
        return "text", target, "@" + names.get(target[1:], target[1:])
    if target.startswith("#"):
        return "text", target, "#" + (label or target[1:])
    if target.startswith("!"):
        return "text", target, "@" + (label or target[1:].split("^")[0]).lstrip("@")
    return "link", target, label or target


def parse_mention(text: str, identifiers: set[str]) -> tuple[str | None, str]:
    rest = _MENTION.sub("", text, count=1).strip()
    word, tail = (rest.split(None, 1) + ["", ""])[:2]
    if word.upper() in identifiers:
        return word.upper(), tail.strip()
    return None, rest


def plain(text: str, names: dict[str, str]) -> str:
    out = _TOKEN.sub(lambda m: "\0" + _render(m.group(1), names)[2] + "\1", text)
    # emphasis markers are stripped outside rendered tokens only
    parts = re.split("(\0[^\1]*\1)", out)
    out = "".join(p[1:-1] if p.startswith("\0") else _EMPHASIS.sub("", p) for p in parts)
    return _unescape(out)


def title_from(text: str, names: dict[str, str]) -> str:
    for line in plain(text, names).splitlines():
        if line.strip():
            return line.strip()[:255]
    return ""


def to_html(messages: list[tuple[str | None, str]], names: dict[str, str]) -> str:
    def render_message(author: str | None, text: str) -> str:
        pieces, pos = [], 0
        for m in _TOKEN.finditer(text):
            pieces.append(html.escape(_unescape(text[pos : m.start()])))
            kind, target, label = _render(m.group(1), names)
            label = html.escape(_unescape(label))
            pieces.append(f'<a href="{html.escape(_unescape(target))}">{label}</a>' if kind == "link" else label)
            pos = m.end()
        pieces.append(html.escape(_unescape(text[pos:])))
        body = "".join(pieces).replace("\r\n", "\n").replace("\n", "<br>")
        prefix = f"<strong>{html.escape(author)}</strong>: " if author else ""
        return f"<p>{prefix}{body}</p>"

    return "".join(render_message(a, t) for a, t in messages)


def footer(channel_name: str | None, author: str | None, permalink: str) -> str:
    """The closing paragraph of the description: where the text came from, with its permalink"""
    where = f"From Slack: #{html.escape(channel_name)}" if channel_name else "From Slack"
    by = f", posted by {html.escape(author)}" if author else ""
    url = html.escape(permalink)
    return f'<p>{where}{by}. <a href="{url}">{url}</a></p>'


def user_ids(text: str) -> set[str]:
    return set(_MENTION.findall(text))
