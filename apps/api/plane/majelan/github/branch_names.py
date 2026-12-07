# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import re
import unicodedata

# git check-ref-format: control characters, space, ~ ^ : ? * [ \, "..", "@{" and "//"
FORBIDDEN = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{|//")
SLUG_LENGTH = 50


def is_valid_branch_name(name: str) -> bool:
    return (
        0 < len(name.encode()) <= 255
        and not FORBIDDEN.search(name)
        and not name.startswith(("/", "."))
        and not name.endswith(("/", "."))
        and not any(part.startswith(".") or part.endswith(".lock") for part in name.split("/"))
    )


def branch_suffix(issue) -> str:
    """<IDENT>-<N>-<slug of the title>, the part of a branch name after its type"""
    key = f"{issue.project.identifier}-{issue.sequence_id}"
    ascii_title = unicodedata.normalize("NFKD", issue.name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")
    if len(slug) > SLUG_LENGTH:
        cut = slug[: SLUG_LENGTH + 1]
        slug = cut.rsplit("-", 1)[0] if "-" in cut else slug[:SLUG_LENGTH]
    return f"{key}-{slug}" if slug else key
