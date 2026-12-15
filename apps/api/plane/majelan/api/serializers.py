# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from lxml import html
from rest_framework import serializers

from plane.api.serializers import IssueSerializer
from plane.api.serializers.base import BaseSerializer
from plane.db.models import Issue, IssueType, WorkspaceMember
from plane.db.models.issue_type import ProjectIssueType
from plane.majelan.models import Initiative, InitiativeLabel, InitiativeLabelAssociation
from plane.majelan import epic_month
from plane.majelan.fork_settings import get_setting
from plane.majelan.progress import progress
from plane.majelan.visibility import visible_issues, visible_projects
from plane.utils.content_validator import validate_html_content
from plane.utils.html_processor import strip_tags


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
    target_month = serializers.SerializerMethodField()
    quarter = serializers.SerializerMethodField()

    def get_progress(self, obj):
        return progress(Issue.issue_objects.filter(parent=obj))

    def get_target_month(self, obj):
        # Lists pass every epic's month in the context (epic_month.months) to save a query per epic.
        months = self.context.get("target_months")
        return months.get(obj.id) if months is not None else get_setting(obj, epic_month.KEY)

    def get_quarter(self, obj):
        return epic_month.quarter(obj, self.get_target_month(obj))

    def validate_parent(self, parent):
        if parent is not None and parent.type is not None and parent.type.is_epic:
            raise serializers.ValidationError("An epic cannot be the parent of an epic")
        return parent


class EpicChildSerializer(IssueSerializer):
    # Annotated by the children endpoint.
    last_activity_at = serializers.DateTimeField(read_only=True)


class InitiativeSerializer(BaseSerializer):
    # Computed for the caller (context "user" and "slug"): private projects stay hidden.
    progress = serializers.SerializerMethodField()
    project_ids = serializers.SerializerMethodField()
    label_ids = serializers.SerializerMethodField()
    # plane-sdk reads description as str | None; the JSON column would answer {} and fail validation.
    description = serializers.SerializerMethodField()

    class Meta:
        model = Initiative
        fields = [
            "id",
            "name",
            "description",
            "description_html",
            "description_stripped",
            "logo_props",
            "start_date",
            "end_date",
            "state",
            "lead",
            "workspace",
            "created_at",
            "updated_at",
            "deleted_at",
            "archived_at",
            "external_source",
            "external_id",
            "progress",
            "project_ids",
            "label_ids",
        ]
        read_only_fields = [
            "id",
            "description_stripped",
            "workspace",
            "created_at",
            "updated_at",
            "deleted_at",
            "archived_at",
        ]

    def validate_lead(self, lead):
        if (
            lead is not None
            and not WorkspaceMember.objects.filter(
                workspace_id=self.context["workspace_id"], member=lead, is_active=True
            ).exists()
        ):
            raise serializers.ValidationError("lead must be an active member of the workspace")
        return lead

    def validate(self, data):
        # Sanitised as upstream's IssueSerializer does; description_stripped follows, as in Issue.save.
        if "description_html" in data:
            try:
                data["description_html"] = html.tostring(html.fromstring(data["description_html"]), encoding="unicode")
            except Exception:
                raise serializers.ValidationError("Invalid HTML passed")
            is_valid, _, sanitized_html = validate_html_content(data["description_html"])
            if not is_valid:
                raise serializers.ValidationError({"error": "html content is not valid"})
            if sanitized_html is not None:
                data["description_html"] = sanitized_html
            data["description_stripped"] = strip_tags(data["description_html"]) if data["description_html"] else None
        start_date = data.get("start_date", getattr(self.instance, "start_date", None))
        end_date = data.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({"end_date": "end_date cannot be before start_date"})
        return data

    def get_progress(self, obj):
        return progress(
            visible_issues(self.context["user"], self.context["slug"]).filter(
                majelan_initiative_work_items__initiative=obj,
                majelan_initiative_work_items__deleted_at__isnull=True,
            )
        )

    def get_project_ids(self, obj):
        projects = visible_projects(self.context["user"], self.context["slug"]).filter(
            majelan_initiative_projects__initiative=obj,
            majelan_initiative_projects__deleted_at__isnull=True,
        )
        return [str(project_id) for project_id in projects.values_list("id", flat=True)]

    def get_description(self, obj):
        return obj.description_stripped

    def get_label_ids(self, obj):
        associations = InitiativeLabelAssociation.objects.filter(initiative=obj, label__deleted_at__isnull=True)
        return [str(label_id) for label_id in associations.values_list("label_id", flat=True)]


class InitiativeLabelSerializer(BaseSerializer):
    class Meta:
        model = InitiativeLabel
        fields = [
            "id",
            "name",
            "description",
            "color",
            "sort_order",
            "workspace",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
            "deleted_at",
        ]
        read_only_fields = ["id", "workspace", "created_at", "updated_at", "created_by", "updated_by", "deleted_at"]

    def validate_name(self, name):
        # Checked here, not left to the partial unique constraint, to answer 400 instead of 500.
        workspace_id = self.instance.workspace_id if self.instance else self.context["workspace_id"]
        labels = InitiativeLabel.objects.filter(workspace_id=workspace_id, name=name)
        if self.instance:
            labels = labels.exclude(pk=self.instance.pk)
        if labels.exists():
            raise serializers.ValidationError("a label with this name already exists in the workspace")
        return name
