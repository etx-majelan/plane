# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import serializers

from plane.api.serializers import IssueSerializer
from plane.api.serializers.base import BaseSerializer
from plane.db.models import Issue, IssueType
from plane.db.models.issue_type import ProjectIssueType
from plane.majelan.progress import progress


class WorkItemTypeSerializer(BaseSerializer):
    project_ids = serializers.SerializerMethodField()

    class Meta:
        model = IssueType
        fields = [
            "id",
            "name",
            "description",
            "logo_props",
            "is_epic",
            "is_default",
            "is_active",
            "level",
            "external_source",
            "external_id",
            "workspace",
            "project_ids",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
            "deleted_at",
        ]
        # is_epic is read-only: a type becomes the epic type only through ensure_epic_type.
        read_only_fields = [
            "id",
            "is_epic",
            "workspace",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
            "deleted_at",
        ]

    def get_project_ids(self, obj):
        return [
            str(project_id)
            for project_id in ProjectIssueType.objects.filter(issue_type=obj).values_list("project_id", flat=True)
        ]


class EpicSerializer(IssueSerializer):
    progress = serializers.SerializerMethodField()

    def get_progress(self, obj):
        return progress(Issue.objects.filter(parent=obj))


class EpicChildSerializer(IssueSerializer):
    # Annotated by the children endpoint.
    last_activity_at = serializers.DateTimeField(read_only=True)
