# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.apps import AppConfig


class MajelanConfig(AppConfig):
    name = "plane.majelan"
    label = "majelan"

    def ready(self):
        from . import members  # noqa: F401  connects the membership signals
