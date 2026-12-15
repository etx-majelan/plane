# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import re

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Workspace
from plane.majelan.models import WorkspaceProjectLabel

LANGUAGES = ("en", "fr")
FORMS = ("one", "other")
MAX_LENGTH = 40
# The label is put into ICU message templates: no syntax characters, no markup.
WORD = re.compile(r"[^{}#'<>\n]+")


def clean(data):
    """Returns (label, error); an empty language object or empty strings reset that language."""
    if not isinstance(data, dict) or set(data) - set(LANGUAGES):
        return None, f"Expected an object with keys among {', '.join(LANGUAGES)}"
    label = {}
    for language, forms in data.items():
        if forms in (None, {}):
            continue
        if not isinstance(forms, dict) or set(forms) != set(FORMS):
            return None, f"{language} needs both one and other"
        if not all(isinstance(forms[form], str) for form in FORMS):
            return None, f"{language}.one and {language}.other must be strings"
        values = {form: forms[form].strip() for form in FORMS}
        if not any(values.values()):
            continue
        for form, value in values.items():
            if not value or len(value) > MAX_LENGTH or not WORD.fullmatch(value):
                return None, f"{language}.{form} must be 1 to {MAX_LENGTH} characters, without {{ }} # ' < >"
        label[language] = values
    return label, None


class WorkspaceProjectLabelEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        row = WorkspaceProjectLabel.objects.filter(workspace__slug=slug).first()
        return Response({"label": row.label if row else {}}, status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def put(self, request, slug):
        label, error = clean(request.data.get("label") if isinstance(request.data, dict) else None)
        if error:
            return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)
        workspace = Workspace.objects.get(slug=slug)
        WorkspaceProjectLabel.objects.update_or_create(workspace=workspace, defaults={"label": label})
        return Response({"label": label}, status=status.HTTP_200_OK)
