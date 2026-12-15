# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('majelan', '0008_slack_posted_messages'),
    ]

    operations = [
        migrations.AddField(
            model_name='gitpullrequest',
            name='failing_required_checks',
            field=models.JSONField(default=list),
        ),
    ]
