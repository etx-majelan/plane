# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Celery autodiscovery imports <app>.tasks only.
from plane.majelan.cycles import create_monthly_cycles  # noqa: F401
from plane.majelan.discovery import poll_draft, start_draft  # noqa: F401
from plane.majelan.github.tasks import *  # noqa: F401, F403
from plane.majelan.slack.tasks import *  # noqa: F401, F403
from plane.majelan.slack.create import *  # noqa: F401, F403
from plane.majelan.slack.link import link_from_modal  # noqa: F401
from plane.majelan.slack.sync import catch_up  # noqa: F401
from plane.majelan.slack.outbound import on_activities  # noqa: F401
from plane.majelan.slack.reply import reply_from_modal  # noqa: F401
from plane.majelan.slack.unfurl import add_me_to_assignees, edit_from_modal  # noqa: F401
from plane.majelan.workflow_rules import run_rules  # noqa: F401
