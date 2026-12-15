# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The fork un-gates Time estimates (INFRA-121): the public API accepts ``type: time``."""

import pytest
from django.urls import include, path
from rest_framework import status

from plane.db.models import Estimate, Project, ProjectMember

# plane.api.urls does not include the estimate routes, so mount them for these tests only
urlpatterns = [path("api/v1/", include("plane.api.urls.estimate"))]
pytestmark = pytest.mark.urls(__name__)


@pytest.mark.contract
@pytest.mark.django_db
def test_create_time_estimate(api_key_client, workspace, create_user):
    project = Project.objects.create(name="P", identifier="P", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/estimates/"

    response = api_key_client.post(url, {"name": "Time", "type": "time"}, format="json")

    assert response.status_code == status.HTTP_201_CREATED, response.data
    assert Estimate.objects.get(project=project).type == "time"
