# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.majelan.slack.interactive import SlackActionEndpoint, SlackCommandEndpoint, SlackOptionsEndpoint

urlpatterns = [
    path("majelan/slack/command/", SlackCommandEndpoint.as_view(), name="majelan-slack-command"),
    path("majelan/slack/action/", SlackActionEndpoint.as_view(), name="majelan-slack-action"),
    path("majelan/slack/options/", SlackOptionsEndpoint.as_view(), name="majelan-slack-options"),
]
