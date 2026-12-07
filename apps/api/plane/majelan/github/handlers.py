# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from collections.abc import Callable

from plane.majelan.github.config import GithubConfig

# GitHub event -> handler(config, payload)
HANDLERS: dict[str, Callable[[GithubConfig, dict], None]] = {}
