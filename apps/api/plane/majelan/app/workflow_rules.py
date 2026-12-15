# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Project
from plane.majelan.api.work_item_types import project_types
from plane.majelan.github.views import bad_request
from plane.majelan.workflow_rules import change_rules, clean_rule, get_rules, missing


def detail(project, rule) -> dict:
    return {**rule, "missing": missing(project, rule)}


class WorkflowRulesEndpoint(BaseAPIView):
    """The project's workflow rules in the order they run (INFRA-131), with the types a condition can name"""

    @allow_permission([ROLE.ADMIN])
    def get(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        types = [{"id": str(t.id), "name": t.name} for t in project_types(slug, project_id)]
        return Response({"rules": [detail(project, rule) for rule in get_rules(project)], "types": types})

    @allow_permission([ROLE.ADMIN])
    def post(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        rule, error = clean_rule(project, request.data)
        if error:
            return bad_request(error)
        change_rules(project, lambda rules: [*rules, rule])
        return Response(detail(project, rule), status=status.HTTP_201_CREATED)


class WorkflowRuleEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN])
    def put(self, request, slug, project_id, rule_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        if not any(rule["id"] == str(rule_id) for rule in get_rules(project)):
            return Response({"error": "Rule not found"}, status=status.HTTP_404_NOT_FOUND)
        new, error = clean_rule(project, request.data, str(rule_id))
        if error:
            return bad_request(error)
        change_rules(project, lambda rules: [new if rule["id"] == new["id"] else rule for rule in rules])
        return Response(detail(project, new))

    @allow_permission([ROLE.ADMIN])
    def delete(self, request, slug, project_id, rule_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        change_rules(project, lambda rules: [rule for rule in rules if rule["id"] != str(rule_id)])
        return Response(status=status.HTTP_204_NO_CONTENT)
